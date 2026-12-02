import os
import time
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from .config import METHOD_TIMEOUT
from .methods import REGISTERED_FILES, expected_output, image_file

REMOTE_URL = os.getenv("MRI_REMOTE_URL", "").rstrip("/")
REMOTE_FILES = {
    "synthseg": {"segmentation.nii.gz", "volumes.csv"},
    "bet": {"brain.nii.gz"},
    "synthstrip": {"brain.nii.gz", "brain-mask.nii.gz"},
    "fast": {f"tissue_pve_{i}.nii.gz" for i in range(3)},
    "freesurfer": set(REGISTERED_FILES),
    "neurofm": set(),
    "visual": set(),
}
MAX_RESULT_BYTES = 640 * 1024**2
POLL_INTERVAL = 3


def client():
    import httpx

    url = urlsplit(REMOTE_URL)
    if url.username or url.password or url.query or url.fragment or (
        url.scheme != "https" and (url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1", "localhost"})
    ):
        raise ValueError("MRI_REMOTE_URL requires HTTPS or an HTTP loopback tunnel")
    token_file = os.environ["MRI_REMOTE_TOKEN_FILE"]
    token = Path(token_file).expanduser().read_text(encoding="ascii").strip()
    if len(token) < 32:
        raise ValueError("MRI remote token is too short")
    return httpx.Client(base_url=REMOTE_URL, headers={"Authorization": f"Bearer {token}"},
                        timeout=httpx.Timeout(60, connect=10), trust_env=False)


def execute(step_id, code, source, out, prepared=None):
    try:
        from httpx import TransportError
    except ModuleNotFoundError as exc:
        if exc.name != "httpx":
            raise
        raise RuntimeError("Для удалённой обработки установите зависимости из requirements.txt (включая httpx)") from exc

    route = f"/v1/jobs/{step_id}"
    with client() as http:
        response = http.get(route)
        if response.status_code == 404:
            upload = out / "request.zip"
            with ZipFile(upload, "w") as archive:
                if prepared and prepared.is_dir():
                    for name in REGISTERED_FILES:
                        archive.write(prepared / name, name)
                elif prepared:
                    archive.write(prepared, "brain.nii.gz")
                else:
                    archive.write(source, source.name)
            try:
                with upload.open("rb") as reader:
                    chunks = iter(lambda: reader.read(1024**2), b"")
                    response = http.put(route, params={"method": code}, content=chunks,
                                        headers={"Content-Type": "application/zip", "Content-Length": str(upload.stat().st_size)})
            finally:
                upload.unlink(missing_ok=True)
        response.raise_for_status()
        timeout = int(os.getenv("MRI_REMOTE_TIMEOUT", max(METHOD_TIMEOUT, 21600) + 3600))
        deadline = time.monotonic() + timeout
        while True:
            state = response.json()
            if state["method"] != code:
                raise ValueError("Remote job method mismatch")
            if state["status"] in {"completed", "failed"}:
                break
            if time.monotonic() >= deadline:
                raise TimeoutError("MRI remote job timeout")
            time.sleep(POLL_INTERVAL)
            try:
                update = http.get(route)
                if update.status_code >= 500:
                    continue
                update.raise_for_status()
                response = update
            except TransportError:
                continue
        if state["status"] == "failed":
            raise RuntimeError("Remote MRI step failed; check worker log")
        if set(state["files"]) != REMOTE_FILES[code] or not isinstance(state["metrics"], dict):
            raise ValueError("Invalid remote MRI artifacts")
        files = {}
        for name in state["files"]:
            path = out / name
            total = 0
            limit = 1024**2 if name == "volumes.csv" else MAX_RESULT_BYTES
            with http.stream("GET", f"{route}/files/{name}") as result, path.open("wb") as writer:
                result.raise_for_status()
                for chunk in result.iter_bytes(1024**2):
                    total += len(chunk)
                    if total > limit:
                        raise ValueError("Remote MRI artifact exceeds size limit")
                    writer.write(chunk)
            expected_output(path, out, limit)
            files[name] = image_file(path) if name.endswith(".nii.gz") else path
        return state["metrics"], files

