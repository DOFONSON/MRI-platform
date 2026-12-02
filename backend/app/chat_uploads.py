import logging
import unicodedata
from urllib.parse import quote

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from PIL import Image, ImageOps

from . import storage
from .db import new_id

MAX_FILES = 5
MAX_FILE_SIZE = 10 * 1024**2
MAX_CHAT_BODY = MAX_FILES * MAX_FILE_SIZE + 1024**2
log = logging.getLogger(__name__)


def attachment_key(grant, message, attachment_id):
    return f"clients/{grant.client_id}/chat/{grant.id}/{message.id}/{attachment_id}"


def save_preview(source, destination):
    try:
        with Image.open(source, formats=["JPEG", "PNG", "GIF", "WEBP"]) as image:
            if image.width * image.height > 24_000_000:
                return False
            image.thumbnail((1800, 1800))
            oriented = ImageOps.exif_transpose(image)
            rgba = oriented.convert("RGBA")
            preview = Image.new("RGB", rgba.size, "white")
            preview.paste(rgba, mask=rgba.getchannel("A"))
    except (OSError, ValueError, Image.DecompressionBombError):
        return False
    preview.save(destination, "JPEG", quality=86, optimize=True)
    return True


def stage_files(files, folder):
    if not 1 <= len(files) <= MAX_FILES:
        raise HTTPException(422, f"Можно прикрепить от 1 до {MAX_FILES} файлов")
    staged = []
    for upload in files:
        if upload.size is not None and upload.size > MAX_FILE_SIZE:
            raise HTTPException(413, "Каждый файл должен быть не больше 10 МиБ")
        filename = (upload.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        name = "".join(char for char in filename if not unicodedata.category(char).startswith("C")).strip()[:180] or "Файл"
        file_id = new_id()
        source = folder / file_id
        size = 0
        with source.open("wb") as target:
            while chunk := upload.file.read(1024**2):
                size += len(chunk)
                if size > MAX_FILE_SIZE:
                    raise HTTPException(413, "Каждый файл должен быть не больше 10 МиБ")
                target.write(chunk)
        if not size:
            raise HTTPException(422, "Пустой файл нельзя прикрепить")
        preview = folder / f"{file_id}.jpg"
        has_preview = save_preview(source, preview)
        staged.append(({"id": file_id, "name": name, "size_bytes": size, "preview": has_preview},
                       source, preview if has_preview else None))
    return staged


def clean_objects(keys):
    for key in reversed(keys):
        try:
            storage.delete(key)
        except Exception:
            log.exception("Failed to remove a chat attachment")


def attachment_response(grant, message, attachment, preview):
    key = attachment_key(grant, message, attachment["id"])
    if preview:
        key += ".preview.jpg"
        disposition, content_type = "inline", "image/jpeg"
    else:
        disposition, content_type = "attachment", "application/octet-stream"
    data, length = storage.stream_object(key)
    name = quote(attachment["name"], safe="")
    return StreamingResponse(data, media_type=content_type, headers={
        "Content-Length": str(length), "Content-Disposition": f"{disposition}; filename*=UTF-8''{name}",
    })
