"""Select a single T1 scan and package the result without exporting runtime credentials."""

from pathlib import Path
from shutil import copyfile, copyfileobj
from zipfile import ZIP_STORED, ZipFile

MAX_SCAN = 256 * 1024**2


def nifti(name):
    return name.lower().endswith((".nii", ".nii.gz"))


def copy_member(archive, entry, target, limit):
    if entry.is_dir() or not 0 < entry.file_size <= limit:
        raise ValueError(f"Invalid member size for {entry.filename}")
    with archive.open(entry) as reader, target.open("wb") as writer:
        copyfileobj(reader, writer, 1024**2)


def stage_input(source, root, member="", license_path=None):
    source, root = Path(source), Path(root)
    root.mkdir(parents=True, exist_ok=True)
    extracted_license = root / "license.txt"
    has_license = False
    if source.suffix.lower() == ".zip":
        with ZipFile(source) as archive:
            matches = [entry for entry in archive.infolist() if not entry.is_dir() and nifti(entry.filename)]
            if member:
                matches = [entry for entry in matches if entry.filename == member]
            else:
                input_members = [entry for entry in matches if "/data/input/" in "/" + entry.filename]
                matches = input_members or matches
            if len(matches) != 1:
                sample = ", ".join(entry.filename for entry in matches[:8])
                raise ValueError(f"Expected one T1 NIfTI. Specify INPUT_MEMBER from ZIP. Found {len(matches)}: {sample}")
            entry = matches[0]
            scan = root / ("scan.nii.gz" if entry.filename.lower().endswith(".gz") else "scan.nii")
            copy_member(archive, entry, scan, MAX_SCAN)
            if not license_path:
                licenses = [entry for entry in archive.infolist() if ("/" + entry.filename).endswith("/private/freesurfer/license.txt")]
                if len(licenses) == 1:
                    copy_member(archive, licenses[0], extracted_license, 65536)
                    has_license = True
    elif nifti(source.name):
        if member:
            raise ValueError("INPUT_MEMBER only applies to ZIP input")
        if not 0 < source.stat().st_size <= MAX_SCAN:
            raise ValueError("Input file exceeds the platform limit")
        scan = root / ("scan.nii.gz" if source.name.lower().endswith(".gz") else "scan.nii")
        copyfile(source, scan)
    else:
        raise ValueError("Input must be a ZIP, .nii or .nii.gz")
    if license_path:
        if Path(license_path).resolve() != extracted_license.resolve():
            copyfile(Path(license_path), extracted_license)
        has_license = True
    if not has_license or not extracted_license.is_file() or not extracted_license.stat().st_size:
        raise ValueError("Set LICENSE_PATH to your FreeSurfer license.txt")
    extracted_license.chmod(0o600)
    return scan, extracted_license


def export_run(run_dir, destination, scan=None):
    run_dir, destination = Path(run_dir), Path(destination)
    if not (run_dir / "summary.json").is_file():
        raise FileNotFoundError("No checkpoint summary yet. Start the processing cell first.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".partial")
    # NIfTI outputs are already gzip-compressed. ZIP_STORED avoids recompression on Drive.
    stages = {"synthseg", "bet", "synthstrip", "fast", "neurofm", "freesurfer", "visual"}
    with ZipFile(temporary, "w", ZIP_STORED) as archive:
        for name in ("summary.json", "run.log", "bootstrap.log"):
            if (path := run_dir / name).is_file():
                archive.write(path, name)
        for stage in sorted(stages):
            for file in sorted((run_dir / stage).glob("*")):
                if file.is_file() and (nifti(file.name) or file.name in {"tool.log", "volumes.csv"}):
                    archive.write(file, f"results/{stage}/{file.name}")
        if scan:
            archive.write(scan, f"input/{Path(scan).name}")
    temporary.replace(destination)
    return destination


def export_cases(cases, destination, bootstrap_logs=()):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".partial")
    methods = {"synthseg", "bet", "synthstrip", "fast", "neurofm", "freesurfer", "visual"}
    manifest = []
    with ZipFile(temporary, "w", ZIP_STORED) as archive:
        for case_id, contrast, run_dir, scan in cases:
            if not case_id or not all(char.isascii() and (char.isalnum() or char in "_-") for char in case_id):
                raise ValueError("Invalid case id")
            run_dir = Path(run_dir)
            summary = run_dir / "summary.json"
            manifest.append({"case": case_id, "contrast": contrast, "has_summary": summary.is_file()})
            for filename in ("summary.json", "run.log"):
                if (path := run_dir / filename).is_file():
                    archive.write(path, f"{case_id}/{filename}")
            for method in sorted(methods):
                for file in sorted((run_dir / method).iterdir()) if (run_dir / method).is_dir() else ():
                    if file.is_file() and (nifti(file.name) or file.name in {"tool.log", "volumes.csv"}):
                        archive.write(file, f"{case_id}/results/{method}/{file.name}")
            if scan:
                archive.write(scan, f"{case_id}/input/{Path(scan).name}")
        for log in map(Path, bootstrap_logs):
            if log.is_file() and log.name in {"bootstrap-full.log", "bootstrap-flair.log"}:
                archive.write(log, f"logs/{log.name}")
        import json
        archive.writestr("cases.json", json.dumps(manifest, indent=2))
    temporary.replace(destination)
    return destination

