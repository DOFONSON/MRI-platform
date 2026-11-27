import gzip
import math
import shutil
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp

import nibabel as nib
import numpy as np

from .config import S3_BUCKET, S3_ENDPOINT, WORK_DIR

MAX_UNPACKED = 640 * 1024**2


@lru_cache
def s3():
    import boto3
    from botocore.config import Config

    return boto3.client("s3", endpoint_url=S3_ENDPOINT,
                        config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 3}))


def local_path(key):
    digest = sha256(key.encode()).hexdigest()
    return WORK_DIR / "objects" / digest[:2] / digest[2:]


def put(path, key):
    if S3_ENDPOINT:
        s3().upload_file(str(path), S3_BUCKET, key)
    else:
        target = local_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".pending")
        shutil.copyfile(path, temporary)
        temporary.replace(target)


def delete(key):
    if S3_ENDPOINT:
        s3().delete_object(Bucket=S3_BUCKET, Key=key)
    else:
        local_path(key).unlink(missing_ok=True)


def fetch(key, destination):
    if S3_ENDPOINT:
        s3().download_file(S3_BUCKET, key, str(destination))
    else:
        shutil.copyfile(local_path(key), destination)


def stream_object(key):
    if S3_ENDPOINT:
        response = s3().get_object(Bucket=S3_BUCKET, Key=key)
        stream = response["Body"]
        length = response["ContentLength"]
    else:
        path = local_path(key)
        stream = path.open("rb")
        length = path.stat().st_size

    def chunks():
        with stream:
            while data := stream.read(1024**2):
                yield data

    return chunks(), length


def scratch():
    return Path(mkdtemp(prefix="mri-", dir=WORK_DIR))


def validate_image(path):
    opener = gzip.open if path.name.endswith(".gz") else open
    length = 0
    with opener(path, "rb") as file:
        while data := file.read(1024**2):
            length += len(data)
            if length > MAX_UNPACKED:
                raise ValueError("Uncompressed input exceeds the size limit")
    image = nib.load(str(path))
    if not isinstance(image, (nib.Nifti1Image, nib.Nifti2Image)):
        raise ValueError("Поддерживаются только однофайловые изображения NIfTI")
    shape = image.shape
    if len(shape) != 3 or min(shape) < 2 or max(shape) > 1024:
        raise ValueError("Нужен трёхмерный том с размером каждой оси от 2 до 1024")
    dtype = image.get_data_dtype()
    if dtype.kind not in "iuf" or not np.isfinite(image.affine).all():
        raise ValueError("Изображение содержит неподдерживаемые значения")
    determinant = abs(float(np.linalg.det(image.affine[:3, :3])))
    if not math.isfinite(determinant) or determinant <= 0:
        raise ValueError("Некорректная геометрия изображения")
    offset = image.dataobj.offset
    expected = math.prod(shape) * dtype.itemsize + offset
    if offset < 352 or expected > MAX_UNPACKED:
        raise ValueError("Размер тома превышает допустимый предел")
    if length < expected:
        raise ValueError("Файл NIfTI загружен не полностью")
    return {"shape": list(shape), "voxel_mm": [round(float(x), 5) for x in image.header.get_zooms()[:3]],
            "size_bytes": path.stat().st_size, "format": "NIfTI-2" if isinstance(image, nib.Nifti2Image) else "NIfTI-1"}

