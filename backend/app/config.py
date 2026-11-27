import os
from pathlib import Path

WORK_DIR = Path(os.getenv("MRI_WORK_DIR", ".runtime")).resolve()
DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{(WORK_DIR / 'platform.sqlite3').as_posix()}"
S3_ENDPOINT = os.getenv("S3_ENDPOINT")
S3_BUCKET = os.getenv("S3_BUCKET", "mri-private")
REDIS_URL = os.getenv("REDIS_URL")
SECURE_COOKIES = os.getenv("SECURE_COOKIES", "0") == "1"
MAX_UPLOAD = int(os.getenv("MAX_UPLOAD_MB", "256")) * 1024**2
SESSION_TTL = 12 * 3600
METHOD_TIMEOUT = int(os.getenv("METHOD_TIMEOUT", "10800"))

