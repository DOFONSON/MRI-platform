"""Assemble the private runtime archive from an explicit list of project assets."""

import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path
from tempfile import mkstemp
from zipfile import ZIP_DEFLATED, ZipFile

COMPUTE = Path(__file__).resolve().parent
PLATFORM = COMPUTE.parent
ROOT = "MRI_COMPUTE_WORKER/"
SOURCE = "MRI_PLATFORM_ON23897/"
VISUAL = "models/mri_visual_scores/repository/"
NEURO = "models/neurofm/neurofm_bundle/neurofm_transfer/"
STRIP = "models/neurofm/neurofm_bundle/neurofm_tools/synthstrip/"
REFERENCE_SCAN = "data/input/ON23897_T1w.nii.gz"
COMPACT_LIMIT = 490_000_000


def assets(original):
    whitelist = {
        **{f"{VISUAL}models/{name}_model.pth": f"vendor/visual/weights/{name}_model.pth" for name in ("gca", "mta", "erica")},
        f"{VISUAL}src/model.py": "vendor/visual/src/model.py",
        f"{VISUAL}LICENSE": "vendor/visual/LICENSE",
        f"{NEURO}model/neurofm-s.h5": "vendor/neurofm/neurofm-s.h5",
        **{f"{STRIP}{name}": f"vendor/synthstrip/{name}" for name in ("mri_synthstrip", "synthstrip.1.man")},
        **{f"system_dependencies/freesurfer_average/mni305.cor.subfov{mm}.mgz":
           f"vendor/templates/mni305.cor.subfov{mm}.mgz" for mm in (1, 2)},
    }
    prefix = f"{NEURO}package/neurofm/"
    for full_name in original.namelist():
        if full_name.startswith(SOURCE + prefix) and full_name.endswith(".py"):
            relative = full_name.removeprefix(SOURCE + prefix)
            if "/" not in relative:
                whitelist[prefix + relative] = f"vendor/neurofm/package/neurofm/{relative}"
    return whitelist


def build(input_path, output, replace=False, colab=False, flair=None, license_file=None, reference_t1=False):
    if (output.exists() and not replace) or output.resolve() == input_path.resolve():
        raise FileExistsError(output)
    synthseg = PLATFORM.parent / "mri-processing/source/SynthSeg"
    files = {
        "README_RU.md": COMPUTE / "README_RU.md",
        "requirements.txt": COMPUTE / "requirements.txt",
        "scripts/bootstrap.sh": COMPUTE / "scripts/bootstrap.sh",
        "scripts/serve.sh": COMPUTE / "scripts/serve.sh",
        **{f"app/{name}.py": COMPUTE / f"app/{name}.py" for name in ("service", "check", "batch")},
        **{f"app/{name}.py": PLATFORM / f"backend/app/{name}.py"
           for name in ("__init__", "config", "storage", "methods", "neurofm_cli", "freesurfer_cli", "visual_cli")},
        **{f"vendor/synthseg/{name}": synthseg / name
           for name in ("LICENSE.txt", "requirements_python3.8.txt", "models/synthseg_2.0.h5",
                        "scripts/commands/SynthSeg_predict.py")},
    }
    for directory, extension in (("SynthSeg", ".py"), ("ext", ".py"), ("data/labels_classes_priors", ".npy")):
        for path in (synthseg / directory).rglob("*" + extension):
            files[f"vendor/synthseg/{path.relative_to(synthseg).as_posix()}"] = path
    if colab:
        files.update({
            "COLAB_README_RU.md": COMPUTE / "COLAB_README_RU.md",
            "MRI_ON23897_COLAB.ipynb": COMPUTE / "MRI_ON23897_COLAB.ipynb",
            "scripts/colab_io.py": COMPUTE / "scripts/colab_io.py",
        })
    if flair:
        if not flair.is_file() or not 0 < flair.stat().st_size <= 256 * 1024**2:
            raise ValueError("Expected a supported FLAIR NIfTI file")
        if not flair.name.lower().endswith((".nii", ".nii.gz")):
            raise ValueError("Expected a .nii or .nii.gz FLAIR")
        if license_file is None or not license_file.is_file() or not 0 < license_file.stat().st_size <= 65536:
            raise ValueError("Expected a FreeSurfer license.txt")
        cases = [{"id": "ON02811_FLAIR", "contrast": "flair", "path": f"data/{flair.name}"}]
        if reference_t1:
            cases.append({"id": "ON23897_T1", "contrast": "t1w", "path": "data/ON23897_T1w.nii.gz"})
        files.update({
            "README_RU.md": COMPUTE / "COLAB_PRIVATE_README_RU.md",
            "MRI_COLAB_PRIVATE.ipynb": COMPUTE / "MRI_COLAB_PRIVATE.ipynb",
            "scripts/colab_io.py": COMPUTE / "scripts/colab_io.py",
            cases[0]["path"]: flair,
            "private/license.txt": license_file,
        })

    fd, temporary = mkstemp(prefix=output.stem + "-", suffix=".partial", dir=output.parent)
    os.close(fd)
    partial = Path(temporary)
    try:
        with ZipFile(input_path) as original, ZipFile(partial, "w", ZIP_DEFLATED, compresslevel=1) as archive:
            if flair:
                archive.writestr(ROOT + "cases.json", json.dumps(cases, indent=2))
            else:
                archive.writestr(ROOT + "private/PLACE_LICENSE_HERE.txt", "Add your FreeSurfer license.txt in this directory.\n")
            archive.writestr(ROOT + "vendor/NOTICE.txt", "Private runtime assets from the provided project archive.\n"
                             "Follow the licenses of FreeSurfer, FSL, SynthSeg, SynthStrip, NeuroFM and MRI Visual Scores.\n"
                             "NeuroFM source: https://github.com/rockNroll87q/NeuroFM\n"
                             "SynthStrip source: https://surfer.nmr.mgh.harvard.edu/docs/synthstrip/\n")
            for name, path in sorted(files.items()):
                archive.write(path, ROOT + name)
            original_files = assets(original)
            if flair and reference_t1:
                original_files[REFERENCE_SCAN] = cases[1]["path"]
            for source, name in sorted(original_files.items()):
                with original.open(SOURCE + source) as reader, archive.open(ROOT + name, "w") as writer:
                    shutil.copyfileobj(reader, writer, length=1024 * 1024)
        if flair and partial.stat().st_size > COMPACT_LIMIT:
            raise ValueError("Private Colab archive exceeds the size budget")
        if replace:
            partial.replace(output)
        else:
            partial.rename(output)
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    with output.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    output.with_suffix(".zip.sha256").write_text(f"{digest}  {output.name}\n", encoding="ascii")
    print(f"{output}: {output.stat().st_size:,} bytes")
    print(digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--colab", action="store_true")
    parser.add_argument("--flair", type=Path)
    parser.add_argument("--license-file", type=Path)
    parser.add_argument("--reference-t1", action="store_true")
    args = parser.parse_args()
    if not args.flair and (args.license_file or args.reference_t1):
        parser.error("--license-file and --reference-t1 require --flair")
    build(args.source, args.output, args.replace, args.colab,
          args.flair, args.license_file, args.reference_t1)

