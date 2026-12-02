import logging
import shutil
import struct
import zlib
from pathlib import PurePosixPath
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

import anyio
import nibabel as nib
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from . import demo_mri, methods, storage
from .access import active_grant, missing
from .auth import Current, DB, audit, require_role
from .config import MAX_UPLOAD
from .db import new_id, now, timestamp, transaction
from .lists import list_rows
from .models import Job, ProcessingResult, Step, Study, User
from .records import processing_data, processing_query, read_processing, read_study, selected_ids, study_filter

router = APIRouter()
log = logging.getLogger(__name__)


class PlanInput(BaseModel):
    methods: list[str] = Field(min_length=1, max_length=len(methods.CATALOG))


def study_data(study):
    return {"id": study.id, "name": study.name, "info": study.info, "created_at": timestamp(study.created_at),
            "extension": ".nii.gz" if study.file_key.endswith(".gz") else ".nii"}


def job_data(db, job):
    steps = db.execute(select(Step, ProcessingResult).outerjoin(ProcessingResult).where(
        Step.job_id == job.id,
    ).order_by(Step.position))
    return {"id": job.id, "study_id": job.study_id, "status": job.status, "created_at": timestamp(job.created_at),
            "started_at": timestamp(job.started_at), "completed_at": timestamp(job.completed_at),
            "steps": [{"id": step.id, "method": step.method, "status": step.status, "error": step.error,
                       "started_at": timestamp(step.started_at), "completed_at": timestamp(step.completed_at),
                       "result_id": result.id if result else None} for step, result in steps]}


@router.get("/mri/methods")
def method_catalog(user: Current):
    require_role(user, "client", "psychologist")
    enabled = methods.enabled()
    return [{"code": code, "name": name, "description": description, "enabled": code in enabled,
             "demo_study": code == "demo" and demo_mri.enabled(),
             "dependencies": [dependency] if (dependency := methods.preparation(code, enabled)) else []}
            for code, (name, description) in methods.CATALOG.items() if code != "demo" or demo_mri.enabled()]


@router.post("/mri/demo/{grant_id}", status_code=201)
def create_demo_study(grant_id: str, user: Current):
    require_role(user, "psychologist")
    if not demo_mri.enabled():
        raise missing()
    study_id = str(uuid5(NAMESPACE_URL, f"mri-demo:{demo_mri.ORIGIN}:{demo_mri.CASE}:{grant_id}"))
    folder = None
    keys = []
    try:
        with transaction() as db:
            grant = active_grant(db, grant_id, user, "mri", write=True)
            if existing := db.get(Study, study_id):
                return study_data(existing)
            folder = storage.scratch()
            try:
                source, results = demo_mri.load(folder)
                info = storage.validate_image(source)
            except (OSError, EOFError, ValueError, nib.filebasedimages.ImageFileError):
                log.exception("Could not load the Colab demo")
                raise HTTPException(503, "Файлы демо-МРТ из Colab отсутствуют или повреждены") from None
            root = f"clients/{grant.client_id}/studies/{study_id}/demo-{new_id()}"

            def store(path, key):
                keys.append(key)
                storage.put(path, key)
                return key

            at = now()
            study = Study(id=study_id, client_id=grant.client_id, name=demo_mri.TITLE,
                          file_key=store(source, f"{root}/original/scan.nii.gz"),
                          info={**info, "demo": True, "demo_source": demo_mri.ORIGIN}, created_at=at)
            db.add(study)
            db.flush()
            job = Job(study_id=study.id, grant_id=grant.id, status="completed",
                      created_at=at, started_at=at, completed_at=at)
            db.add(job)
            db.flush()
            for position, (method, (metrics, files)) in enumerate(results.items()):
                step = Step(job_id=job.id, method=method, position=position, status="completed",
                            started_at=at, completed_at=at)
                db.add(step)
                db.flush()
                objects = {name: store(path, f"{root}/demo/{method}/{name}") for name, path in files.items()}
                db.add(ProcessingResult(step_id=step.id, files=objects,
                                        metrics={**metrics, "demo": True, "demo_source": demo_mri.ORIGIN}))
            audit(db, user, "mri.demo_created", study.id)
            return study_data(study)
    except Exception:
        for key in keys:
            try:
                storage.delete(key)
            except Exception:
                log.exception("Object cleanup failed for demo study %s", study_id)
        raise
    finally:
        if folder:
            shutil.rmtree(folder, ignore_errors=True)


@router.get("/mri/studies")
def studies(user: Current, db: DB, grant_id: str | None = None,
            take: int | None = Query(None, ge=1, le=50), before: str | None = Query(None, max_length=80)):
    require_role(user, "client", "psychologist")
    query = select(Study)
    if user.role == "client":
        query = query.where(Study.client_id == user.id)
    else:
        grant = active_grant(db, grant_id, user, "mri")
        query = query.where(Study.client_id == grant.client_id, study_filter(grant))
    rows, cursor = list_rows(db, query, Study, take, before)
    items = [study_data(study) for study, in rows]
    return items if take is None else {"items": items, "next_cursor": cursor}


def save_study(client_id, filename, study_id, path):
    try:
        info = storage.validate_image(path)
    except (OSError, ValueError, EOFError, struct.error, zlib.error,
            nib.filebasedimages.ImageFileError, nib.spatialimages.HeaderDataError) as exc:
        raise HTTPException(422, "Загрузите корректный трёхмерный файл NIfTI") from exc
    key = f"clients/{client_id}/studies/{study_id}/original/{path.name}"
    try:
        storage.put(path, key)
        with transaction() as db:
            study = Study(id=study_id, client_id=client_id, name=filename, file_key=key, info=info)
            db.add(study)
            audit(db, db.get(User, client_id), "mri.uploaded", study_id)
            db.flush()
            result = study_data(study)
        return result
    except Exception:
        try:
            storage.delete(key)
        except Exception:
            log.exception("Object cleanup failed for upload %s", study_id)
        raise


@router.post("/mri/studies", status_code=201)
async def upload(request: Request, user: Current, filename: str = Query(min_length=5, max_length=255)):
    require_role(user, "client")
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/octet-stream":
        raise HTTPException(415, "Ожидается двоичный файл NIfTI")
    name = PurePosixPath(filename.replace("\\", "/")).name.strip()
    if any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise HTTPException(422, "Некорректное имя файла")
    extension = ".nii.gz" if name.lower().endswith(".nii.gz") else ".nii" if name.lower().endswith(".nii") else None
    if not extension:
        raise HTTPException(415, "Поддерживаются форматы .nii и .nii.gz")
    folder = storage.scratch()
    path = folder / ("scan" + extension)
    try:
        size = 0
        async with await anyio.open_file(path, "wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "Файл превышает допустимый размер")
                await out.write(chunk)
        return await anyio.to_thread.run_sync(save_study, user.id, name, new_id(), path)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def response_for_file(key, name):
    data, length = storage.stream_object(key)
    return StreamingResponse(data, media_type="application/octet-stream", headers={
        "Content-Length": str(length), "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}",
    })


@router.get("/mri/studies/{study_id}/file")
def original_file(study_id: str, user: Current, db: DB):
    study, _ = read_study(db, user, study_id)
    return response_for_file(study.file_key, study.name)


@router.get("/mri/studies/{study_id}/jobs")
def study_jobs(study_id: str, user: Current, db: DB):
    study, grant = read_study(db, user, study_id)
    query = select(Job).where(Job.study_id == study.id).order_by(Job.created_at.desc())
    if grant:
        query = query.where(Job.grant_id == grant.id)
    return [job_data(db, job) for job in db.scalars(query).all()]


@router.post("/mri/studies/{study_id}/jobs", status_code=202)
def start_job(study_id: str, body: PlanInput, user: Current, db: DB):
    require_role(user, "psychologist")
    study, grant = read_study(db, user, study_id, write=True)
    if study.info.get("demo"):
        raise HTTPException(422, "Для демонстрационного исследования уже сформированы результаты")
    db.refresh(grant, with_for_update=True)
    if grant.revoked_at or "mri" not in grant.permissions:
        raise missing()
    selected = set(body.methods)
    enabled = methods.enabled()
    if not selected <= enabled:
        raise HTTPException(422, "Один или несколько методов сейчас недоступны")
    current = db.scalar(select(Job.id).where(Job.study_id == study.id, Job.grant_id == grant.id,
                                            Job.status.in_(("queued", "running"))).limit(1))
    if current:
        raise HTTPException(409, "У исследования уже есть активная задача")
    job = Job(study_id=study.id, grant_id=grant.id)
    db.add(job)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "У исследования уже есть активная задача") from exc
    for index, code in enumerate(methods.plan(body.methods, enabled)):
        db.add(Step(job_id=job.id, method=code, position=index))
    audit(db, user, "mri.queued", job.id)
    db.flush()
    return job_data(db, job)


@router.get("/mri/results")
def results(user: Current, db: DB, grant_id: str | None = None, study_id: str | None = None):
    require_role(user, "client", "psychologist")
    query = processing_query().order_by(ProcessingResult.created_at.desc())
    if study_id is not None:
        query = query.where(Study.id == study_id)
    if user.role == "client":
        query = query.where(Study.client_id == user.id)
    else:
        grant = active_grant(db, grant_id, user, "mri")
        query = query.where(Study.client_id == grant.client_id,
            or_(Job.grant_id == grant.id, ProcessingResult.id.in_(selected_ids(grant, "processing_result"))))
    return [processing_data(result, step, job, study) for result, step, job, study in db.execute(query)]


@router.get("/mri/results/{result_id}/files/{filename}")
def result_file(result_id: str, filename: str, user: Current, db: DB):
    result, _, _, _ = read_processing(db, user, result_id)
    key = result.files.get(filename)
    if not key:
        raise missing()
    return response_for_file(key, filename)

