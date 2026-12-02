import argparse
import hashlib
import json
import logging
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from . import methods
from .storage import validate_image


def input_digest(source):
    digest = hashlib.sha256()
    with source.open("rb") as file:
        for chunk in iter(lambda: file.read(1024**2), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_summary(path, summary):
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    pending.replace(path)


def checkpoint_step(temporary, output, code, files):
    # Keep the computational scratch on the runtime disk. Publish a stage only after copying its files.
    with TemporaryDirectory(prefix=f".{code}-", dir=output) as pending_name:
        pending = Path(pending_name) / code
        pending.mkdir()
        for name, path in files.items():
            shutil.copy2(path, pending / name)
        if (log := temporary / "tool.log").is_file():
            shutil.copy2(log, pending / "tool.log")
        final = output / code
        if final.exists():
            shutil.rmtree(final)
        pending.replace(final)


def run(source, output, *, resume=False, scratch=None, signature=None, contrast="t1w"):
    validate_image(source)
    available = methods.enabled() - {"demo"}
    if contrast == "flair":
        available &= {"synthseg", "synthstrip"}
    plan = methods.plan(available, available)
    if resume and "synthseg" in plan:
        plan.remove("synthseg")
        plan.append("synthseg")
    output.mkdir(parents=True, exist_ok=resume)
    manifest_path = output / "summary.json"
    identity = {"input_sha256": input_digest(source), "plan": plan, "signature": signature}
    if contrast != "t1w":
        identity["contrast"] = contrast
    summary = {"identity": identity, "steps": {}, "completed": False}
    if resume and manifest_path.is_file():
        summary = json.loads(manifest_path.read_text(encoding="utf-8"))
        if summary.get("identity") != identity:
            raise ValueError("Resume directory belongs to a different scan, plan or package")
    results = summary["steps"]
    if contrast == "flair":
        for code in ("bet", "fast", "neurofm", "freesurfer", "visual"):
            results[code] = {"status": "skipped", "reason": "This pipeline uses T1w for this stage"}
    for code in plan:
        previous = results.get(code, {})
        if previous.get("status") == "completed" and all((output / name).is_file() for name in previous["files"]):
            print(f"{code}: completed (checkpoint)", flush=True)
            continue
        dependency = methods.preparation(code, available)
        prepared = None
        if dependency:
            if results[dependency]["status"] != "completed":
                results[code] = {"status": "skipped", "dependency": dependency}
                write_summary(manifest_path, summary)
                print(f"{code}: skipped ({dependency})", flush=True)
                continue
            prepared = output / dependency
            if dependency != "freesurfer":
                prepared /= "brain.nii.gz"

        summary["completed"] = False
        results[code] = {"status": "running"}
        write_summary(manifest_path, summary)
        print(f"{code}: running", flush=True)
        with TemporaryDirectory(prefix=f"mri-{code}-", dir=scratch) as temporary:
            stage = Path(temporary)
            try:
                metrics, files = methods.execute(code, source, stage, prepared)
                checkpoint_step(stage, output, code, files)
                results[code] = {"status": "completed", "metrics": metrics,
                                 "files": [f"{code}/{name}" for name in sorted(files)]}
            except Exception as exc:
                logging.exception("MRI step failed: %s", code)
                checkpoint_step(stage, output, code, {})
                results[code] = {"status": "failed", "error": str(exc),
                                 **({"log": f"{code}/tool.log"} if (stage / "tool.log").is_file() else {})}
        write_summary(manifest_path, summary)
        print(f"{code}: {results[code]['status']}", flush=True)
    summary["completed"] = bool(plan) and all(results[code]["status"] == "completed" for code in plan)
    write_summary(manifest_path, summary)
    return 0 if summary["completed"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--signature")
    parser.add_argument("--contrast", choices=("t1w", "flair"), default="t1w")
    args = parser.parse_args()
    if args.scratch:
        args.scratch.mkdir(parents=True, exist_ok=True)
    raise SystemExit(run(args.input.resolve(), args.output.resolve(), resume=args.resume,
                         scratch=args.scratch.resolve() if args.scratch else None, signature=args.signature,
                         contrast=args.contrast))

