"""Prepare the private demo bundle from a Colab result and the original platform archive."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
CASE = "ON23897_T1"
INPUT_MEMBER = "MRI_PLATFORM_ON23897/data/input/ON23897_T1w.nii.gz"
DEFAULT_OUTPUT = ROOT / "backend/demo-data/ON23897_T1.zip"


def prepare(results_path, original_path, output):
    if output.resolve() in {results_path.resolve(), original_path.resolve()}:
        raise ValueError("Choose a different path for the demo bundle")
    with ZipFile(results_path) as results, ZipFile(original_path) as original:
        summary_bytes = results.read(f"{CASE}/summary.json")
        summary = json.loads(summary_bytes)
        with original.open(INPUT_MEMBER) as scan:
            if hashlib.file_digest(scan, "sha256").hexdigest() != summary["identity"]["input_sha256"]:
                raise ValueError("Original scan does not match the Colab result")
        output.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=output.parent, suffix=".partial", delete=False) as handle:
            pending = Path(handle.name)
        try:
            with ZipFile(pending, "w", ZIP_STORED) as archive:
                archive.writestr("summary.json", summary_bytes)
                with original.open(INPUT_MEMBER) as scan, archive.open("scan.nii.gz", "w") as target:
                    shutil.copyfileobj(scan, target)
                for step in summary["steps"].values():
                    for member in step["files"]:
                        with results.open(f"{CASE}/{member}") as source, archive.open(member, "w") as target:
                            shutil.copyfileobj(source, target)
            pending.replace(output)
        finally:
            pending.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "MRI_FINAL_RESULTS.zip")
    parser.add_argument("--original", type=Path, default=ROOT.parent / "MRI_PLATFORM_ON23897_FINAL.zip")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    prepare(args.results, args.original, args.output)
    print(f"{args.output} ({args.output.stat().st_size:,} bytes)")
