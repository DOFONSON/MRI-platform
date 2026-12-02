"""Authenticated loopback MRI service. The SSH tunnel provides transport encryption."""

import json
import logging
import os
import secrets
import shutil
import struct
import threading
import time
import zlib
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4
from zipfile import BadZipFile, ZipFile

import anyio
import nibabel as nib
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.requests import ClientDisconnect

from . import methods
from .config import MAX_UPLOAD, WORK_DIR
from .storage import validate_image

log = logging.getLogger("uvicorn.error")
spool = WORK_DIR / "jobs"
spool.mkdir(parents=True, exist_ok=True)
lock = threading.RLock()
max_pending = int(os.getenv("MRI_QUEUE_MAX", "16"))
max_transfer = 4 * 256 * 1024**2
retention = int(os.getenv("MRI_RETENTION_HOURS", "48")) * 3600


def write_state(folder, state):
    with lock:
        temporary = folder / "state.tmp"
        temporary.write_text(json.dumps(state, allow_nan=False), encoding="utf-8")
        temporary.replace(folder / "state.json")


def read_state(folder):
    with lock:
        return json.loads((folder / "state.json").read_text(encoding="utf-8"))


def process(folder, state):
    output = folder / "output"
    output.mkdir()
    inputs = folder / "input"
    code = state["method"]
    source = next(iter(inputs.glob("scan.nii*")), inputs / "brain.nii.gz")
    prepared = inputs if code == "visual" else inputs / "brain.nii.gz" if code in {"fast", "neurofm"} else None
    try:
        metrics, artifacts = methods.execute(code, source, output, prepared)
        write_state(folder, {**state, "status": "completed", "metrics": metrics,
                             "files": sorted(artifacts), "finished": time.time()})
    except Exception:
        log.exception("MRI step %s (%s) failed", folder.name, code)
        write_state(folder, {**state, "status": "failed", "files": [], "finished": time.time()})
    finally:
        shutil.rmtree(inputs, ignore_errors=True)


def scheduler(stop):
    while not stop.is_set():
        try:
            for folder in sorted(spool.iterdir(), key=lambda path: path.stat().st_mtime):
                if stop.is_set():
                    break
                if not (folder / "state.json").is_file():
                    if folder.name.startswith(".upload-") and time.time() - folder.stat().st_mtime > retention:
                        shutil.rmtree(folder)
                    continue
                state = read_state(folder)
                if state["status"] == "queued":
                    write_state(folder, {**state, "status": "running"})
                    process(folder, state)
                elif state.get("finished", time.time()) + retention < time.time():
                    shutil.rmtree(folder)
        except Exception:
            log.exception("MRI queue iteration failed")
        stop.wait(1)


@asynccontextmanager
async def lifespan(app):
    token_path = Path(os.environ["MRI_REMOTE_TOKEN_FILE"]).expanduser()
    app.state.token = token_path.read_text(encoding="ascii").strip()
    if len(app.state.token) < 32:
        raise RuntimeError("MRI remote token is too short")
    for folder in spool.iterdir():
        if not (folder / "state.json").is_file():
            continue
        state = read_state(folder)
        if state["status"] == "running":
            shutil.rmtree(folder / "output", ignore_errors=True)
            if (folder / "input").exists():
                write_state(folder, {**state, "status": "queued"})
            else:
                write_state(folder, {**state, "status": "failed", "files": [], "finished": time.time()})
    stop = threading.Event()
    worker = threading.Thread(target=scheduler, args=(stop,), daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()


def authorize(request: Request, authorization: Annotated[str | None, Header()] = None):
    expected = ("Bearer " + request.app.state.token).encode("ascii")
    if authorization is None or not secrets.compare_digest(authorization.encode("utf-8"), expected):
        raise HTTPException(401, "Unauthorized")


app = FastAPI(lifespan=lifespan, dependencies=[Depends(authorize)], docs_url=None, openapi_url=None, redoc_url=None)


def unpack(archive_path, target, method):
    with ZipFile(archive_path) as archive:
        entries = archive.infolist()
        names = {entry.filename for entry in entries}
        if method == "visual":
            allowed = names == set(methods.REGISTERED_FILES)
        elif method in {"neurofm", "fast"}:
            allowed = names == {"brain.nii.gz"}
        else:
            allowed = names in ({"scan.nii"}, {"scan.nii.gz"})
        if not allowed or len(entries) != len(names):
            raise ValueError("Invalid MRI bundle members")
        if sum(entry.file_size for entry in entries) > max_transfer:
            raise ValueError("MRI bundle too large")
        target.mkdir()
        for entry in entries:
            if entry.file_size > MAX_UPLOAD:
                raise ValueError("MRI volume too large")
            path = target / entry.filename
            with archive.open(entry) as incoming, path.open("xb") as writer:
                shutil.copyfileobj(incoming, writer)
            validate_image(path)


@app.get("/v1/health")
def health():
    return {"status": "ok", "methods": sorted(methods.enabled() - {"demo"})}


@app.get("/v1/jobs/{job_id}")
def status(job_id: UUID):
    folder = spool / str(job_id)
    if not (folder / "state.json").is_file():
        raise HTTPException(404, "Job not found")
    return read_state(folder)


@app.put("/v1/jobs/{job_id}", status_code=202)
async def submit(job_id: UUID, method: str, request: Request):
    if method == "demo" or method not in methods.enabled():
        raise HTTPException(422, "MRI method not installed")
    folder = spool / str(job_id)
    if folder.exists():
        return status(job_id)
    temporary = spool / f".upload-{uuid4()}"
    temporary.mkdir()
    payload = temporary / "request.zip"
    total = 0
    try:
        async with await anyio.open_file(payload, "wb") as writer:
            async for chunk in request.stream():
                total += len(chunk)
                if total > max_transfer:
                    raise HTTPException(413, "MRI bundle too large")
                await writer.write(chunk)
        try:
            await anyio.to_thread.run_sync(unpack, payload, temporary / "input", method)
        except (BadZipFile, OSError, ValueError, EOFError, struct.error, zlib.error,
                nib.filebasedimages.ImageFileError, nib.spatialimages.HeaderDataError) as exc:
            raise HTTPException(422, "Invalid MRI bundle") from exc
        payload.unlink()
        state = {"method": method, "status": "queued"}
        write_state(temporary, state)
        with lock:
            if folder.exists():
                return status(job_id)
            queued = sum(read_state(path)["status"] in {"queued", "running"}
                         for path in spool.iterdir()
                         if not path.name.startswith(".") and (path / "state.json").is_file())
            if queued >= max_pending:
                raise HTTPException(429, "MRI queue is full")
            temporary.rename(folder)
        return state
    except ClientDisconnect as exc:
        raise HTTPException(400, "Upload interrupted") from exc
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


@app.get("/v1/jobs/{job_id}/files/{name}")
def artifact(job_id: UUID, name: str):
    state = status(job_id)
    if state["status"] != "completed" or name not in state["files"]:
        raise HTTPException(404, "Artifact not found")
    return FileResponse(spool / str(job_id) / "output" / name, media_type="application/octet-stream")

