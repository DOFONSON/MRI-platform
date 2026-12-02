"""Load a completed Colab run as the platform's demo study."""

import json
import os
import shutil
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

from .methods import CATALOG


TITLE = "Демо-исследование · МРТ головного мозга (T1, Colab)"
ORIGIN = "colab"
CASE = "ON23897_T1"
DEFAULT_ARCHIVE = Path(__file__).resolve().parents[1] / "demo-data" / "ON23897_T1.zip"


class DemoDataError(ValueError):
    pass


def enabled():
    return os.getenv("MRI_DEMO_MODE") == "1"


def load(root):
    path = Path(os.getenv("MRI_DEMO_ARCHIVE", str(DEFAULT_ARCHIVE)))
    try:
        with ZipFile(path) as archive:
            summary = json.loads(archive.read("summary.json"))
            steps = summary["steps"]
            if summary["completed"] is not True or set(steps) != CATALOG.keys() - {"demo"}:
                raise ValueError("Incomplete Colab summary")

            def copy(member, target):
                with archive.open(member) as reader, target.open("wb") as writer:
                    shutil.copyfileobj(reader, writer)
                return target

            source = copy("scan.nii.gz", root / "scan.nii.gz")
            results = {}
            for method, step in steps.items():
                if step["status"] != "completed" or not isinstance(step["metrics"], dict):
                    raise ValueError(f"Invalid Colab result for {method}")
                folder = root / method
                folder.mkdir()
                files = {}
                for member in step["files"]:
                    name = PurePosixPath(member).name
                    if member != f"{method}/{name}" or not name.endswith((".nii.gz", ".nii", ".csv")) or "\\" in name:
                        raise ValueError(f"Invalid Colab artifact for {method}")
                    files[name] = copy(member, folder / name)
                results[method] = (step["metrics"], files)
            return source, results
    except (OSError, BadZipFile, KeyError, TypeError, ValueError) as error:
        raise DemoDataError(f"Cannot load Colab demo archive: {path}") from error
