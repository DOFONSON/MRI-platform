import csv
import gzip
import json
import math
import os
import shutil
import signal
import subprocess

import nibabel as nib
import numpy as np

from .config import METHOD_TIMEOUT, S3_ENDPOINT

CATALOG = {
    "synthseg": ("SynthSeg", "Анатомическая сегментация и объёмы структур"),
    "bet": ("FSL BET", "Выделение головного мозга из исходного тома"),
    "synthstrip": ("SynthStrip", "Выделение головного мозга и бинарная маска"),
    "fast": ("FSL FAST", "Объёмы серого и белого вещества и ликвора"),
    "neurofm": ("NeuroFM-S", "Оценка возраста мозга"),
    "freesurfer": ("FreeSurfer", "Регистрация в MNI305 и подготовка областей для визуальных оценок"),
    "visual": ("MRI Visual Scores", "Оценки GCA, MTA и ERICA"),
    "demo": ("Проверка конвейера", "Геометрия тома и копия для проверки просмотра"),
}
DEFAULT_COMMANDS = {"bet": ["bet"], "fast": ["fast"], "synthstrip": ["mri_synthstrip"]}
REGISTERED_FILES = ("norm_to_mni305_1mm.nii.gz", "norm_to_mni305_2mm.nii.gz",
                    "norm_to_mni305_1mm_left.nii.gz", "norm_to_mni305_1mm_right.nii.gz")
REUSABLE_FILES = {
    "bet": ("brain.nii.gz",),
    "synthstrip": ("brain.nii.gz", "brain-mask.nii.gz"),
    "freesurfer": REGISTERED_FILES,
}


def command(code):
    raw = os.getenv(f"MRI_{code.upper()}_COMMAND")
    args = json.loads(raw) if raw else DEFAULT_COMMANDS.get(code, [])
    if not isinstance(args, list) or any(not isinstance(arg, str) or not arg for arg in args):
        raise ValueError(f"MRI_{code.upper()}_COMMAND must be a JSON array of strings")
    return args


def enabled():
    # In Compose the binaries live in the worker image, separate from the API.
    configured = os.getenv("MRI_ENABLED_METHODS")
    if configured is not None:
        requested = {code.strip() for code in configured.split(",")}
        methods = requested & (CATALOG.keys() - {"demo"})
    else:
        methods = {code for code in CATALOG if (args := command(code)) and shutil.which(args[0])}
    if "bet" not in methods:
        methods.discard("fast")
    if not {"bet", "synthstrip"} & methods:
        methods.discard("neurofm")
    if "freesurfer" not in methods:
        methods.discard("visual")
    if not S3_ENDPOINT and os.getenv("MRI_DEMO_MODE") == "1":
        methods.add("demo")
    return methods


def preparation(code, available):
    if code == "fast":
        return "bet"
    if code == "neurofm":
        return "synthstrip" if "synthstrip" in available else "bet"
    if code == "visual":
        return "freesurfer"
    return None


def plan(requested, available=None):
    if available is None:
        available = enabled()
    selected = set(requested)
    for code in requested:
        if dependency := preparation(code, available):
            selected.add(dependency)
    return [code for code in CATALOG if code in selected]


def run(code, args, cwd):
    base = command(code)
    if not base:
        raise RuntimeError("Processing command is missing")
    env = {key: value for key, value in os.environ.items() if not key.startswith(
        ("AWS_", "S3_", "DATABASE_", "REDIS_", "POSTGRES_", "MINIO_")
    )}
    env["FSLOUTPUTTYPE"] = "NIFTI_GZ"
    timeout = int(os.environ.get("MRI_FREESURFER_TIMEOUT", METHOD_TIMEOUT)) if code == "freesurfer" else METHOD_TIMEOUT
    with (cwd / "tool.log").open("ab") as log, subprocess.Popen(
        [*base, *map(str, args)], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
        stdout=log, stderr=subprocess.STDOUT, start_new_session=os.name == "posix",
    ) as process:
        try:
            code_returned = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            process.wait()
            raise
        if code_returned:
            raise subprocess.CalledProcessError(code_returned, process.args)


def image_file(path):
    image = nib.load(str(path))
    if len(image.shape) != 3 or not np.isfinite(image.affine).all():
        raise ValueError("Invalid result volume")
    return path


def expected_output(path, directory, limit=640 * 1024**2):
    if path.is_symlink() or not path.is_file() or path.resolve().parent != directory.resolve():
        raise ValueError("Missing or invalid result artifact")
    if not 0 < path.stat().st_size <= limit:
        raise ValueError("Invalid result artifact size")
    return path


def execute(code, source, out, prepared=None):
    if code == "demo":
        image = nib.load(str(source))
        copy = out / "volume.nii.gz"
        if source.name.endswith(".gz"):
            shutil.copyfile(source, copy)
        else:
            with source.open("rb") as original, gzip.open(copy, "wb") as compressed:
                shutil.copyfileobj(original, compressed)
        return {"demo": True, "shape": list(image.shape), "voxel_mm": list(map(float, image.header.get_zooms()))}, {"volume.nii.gz": copy}
    if code == "synthseg":
        mask, table = out / "segmentation.nii.gz", out / "volumes.csv"
        run(code, ["--i", source, "--o", mask, "--vol", table], out)
        expected_output(table, out, 1024**2)
        with table.open(newline="", encoding="utf-8-sig") as file:
            row = next(csv.DictReader(file))
        volumes = {name: float(value) for name, value in row.items() if name and name.strip().casefold() != "subject"}
        if not volumes or any(not math.isfinite(value) or value < 0 for value in volumes.values()):
            raise ValueError("Invalid SynthSeg volume table")
        metrics = {"volumes_mm3": volumes}
        intracranial = volumes.get("total intracranial", 0)
        if intracranial > 0:
            metrics["volumes_icv_percent"] = {name: round(100 * value / intracranial, 4)
                                               for name, value in volumes.items() if name != "total intracranial"}
        return metrics, {mask.name: image_file(expected_output(mask, out)), table.name: table}
    if code == "bet":
        output = out / "brain.nii.gz"
        run(code, [source, output, "-R"], out)
        return {}, {output.name: image_file(expected_output(output, out))}
    if code == "synthstrip":
        brain, mask = (out / name for name in REUSABLE_FILES[code])
        run(code, ["-i", source, "-o", brain, "-m", mask], out)
        return {}, {path.name: image_file(expected_output(path, out)) for path in (brain, mask)}
    if code == "freesurfer":
        run(code, [source, out], out)
        return {"registration_space": "MNI305"}, {
            name: image_file(expected_output(out / name, out)) for name in REGISTERED_FILES
        }
    if code == "fast":
        if not prepared or not prepared.is_file():
            raise ValueError("FAST requires a brain image")
        run(code, ["-t", "1", "-n", "3", "-o", out / "tissue", prepared], out)
        files, volumes = {}, {}
        for index, tissue in enumerate(("csf", "gray", "white")):
            path = expected_output(out / f"tissue_pve_{index}.nii.gz", out)
            image = nib.load(str(image_file(path)))
            data = image.get_fdata(dtype=np.float32)
            if not np.isfinite(data).all() or np.any(data < 0) or np.any(data > 1):
                raise ValueError("Invalid partial volume estimates")
            voxel = abs(float(np.linalg.det(image.affine[:3, :3])))
            volumes[tissue] = round(float(data.sum(dtype=np.float64)) * voxel, 3)
            files[path.name] = path
        return {"volumes_mm3": volumes}, files
    metrics_path = out / "metrics.json"
    run(code, [prepared or source, metrics_path], out)
    expected_output(metrics_path, out, 1024**2)
    data = json.loads(metrics_path.read_text(encoding="utf-8"))
    keys = ("brain_age_years",) if code == "neurofm" else ("gca", "mta_left", "mta_right", "erica_left", "erica_right")
    metrics = {key: float(data[key]) for key in keys}
    if code == "neurofm":
        for key in ("brain_volume_ml", "ventricle_volume_ml"):
            if key in data:
                metrics[key] = float(data[key])
    if any(not math.isfinite(value) or value < 0 for value in metrics.values()):
        raise ValueError("Invalid model metrics")
    if code == "visual":
        limits = {"gca": 3, "mta_left": 4, "mta_right": 4, "erica_left": 3, "erica_right": 3}
        if any(not value.is_integer() or value > limits[key] for key, value in metrics.items()):
            raise ValueError("Visual score outside the model scale")
    return metrics, {}

