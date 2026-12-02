import logging
import shutil
import threading
import time
from datetime import timedelta

from sqlalchemy import or_, select, update

from . import methods, remote, storage
from .auth import audit
from .config import WORK_DIR
from .db import new_id, now, transaction
from .models import AccessGrant, Job, ProcessingResult, Step, Study, User

log = logging.getLogger(__name__)
LEASE = timedelta(seconds=90)


def queue_ids():
    with transaction() as db:
        return db.scalars(select(Job.id).where(or_(
            Job.status == "queued", (Job.status == "running") & (Job.lease_until < now()),
        )).order_by(Job.created_at).limit(100)).all()


def claim(job_id, token):
    with transaction() as db:
        current = now()
        updated = db.execute(update(Job).where(Job.id == job_id, or_(
            Job.status == "queued", (Job.status == "running") & (Job.lease_until < current),
        )).values(status="running", started_at=current, lease_until=current + LEASE, lease_token=token))
        if not updated.rowcount:
            return None
        db.execute(update(Step).where(Step.job_id == job_id, Step.status == "running")
                   .values(status="queued", started_at=None))
        job = db.get(Job, job_id)
        study = db.get(Study, job.study_id)
        steps = db.scalars(select(Step).where(Step.job_id == job_id).order_by(Step.position)).all()
        return job, study, steps


def heartbeat(job_id, token, stop):
    while not stop.wait(15):
        try:
            with transaction() as db:
                changed = db.execute(update(Job).where(Job.id == job_id, Job.lease_token == token)
                                     .values(lease_until=now() + LEASE))
                if not changed.rowcount:
                    return
        except Exception:
            log.exception("Worker heartbeat failed for job %s", job_id)


def locked_job(db, job_id, token):
    job = db.scalar(select(Job).where(Job.id == job_id, Job.lease_token == token).with_for_update())
    if not job:
        raise RuntimeError("Processing lease was lost")
    return job


def set_step(job_id, token, step_id, *, running=False, payload=None, error=None):
    with transaction() as db:
        locked_job(db, job_id, token)
        step = db.get(Step, step_id)
        if running:
            step.status = "running"
            step.started_at = now()
        else:
            step.completed_at = now()
            step.error = error
            step.status = "failed" if error else "completed"
            if payload is not None:
                metrics, files = payload
                db.add(ProcessingResult(step_id=step.id, metrics=metrics, files=files))


def available_grant(grant_id):
    with transaction() as db:
        grant = db.get(AccessGrant, grant_id)
        return (grant and grant.revoked_at is None and "mri" in grant.permissions
                and db.get(User, grant.client_id).active and db.get(User, grant.psychologist_id).active)


def prior_artifacts(job, method):
    names = methods.REUSABLE_FILES[method]
    with transaction() as db:
        query = select(ProcessingResult).join(Step).join(Job).where(
            Job.study_id == job.study_id, Job.grant_id == job.grant_id, Step.method == method,
        ).order_by((Job.id == job.id).desc(), ProcessingResult.created_at.desc()).limit(1)
        result = db.scalar(query)
        return {name: result.files[name] for name in names} if result and all(name in result.files for name in names) else None


def fetch_preparation(job, method, folder):
    if not (objects := prior_artifacts(job, method)):
        return None
    target = folder / f"prepared-{method}"
    if not target.exists():
        pending = target.with_suffix(".pending")
        pending.mkdir(exist_ok=True)
        for name, key in objects.items():
            storage.fetch(key, pending / name)
        pending.rename(target)
    return target if method == "freesurfer" else target / "brain.nii.gz"


def finish(job_id, token, error=None):
    with transaction() as db:
        job = locked_job(db, job_id, token)
        rows = db.scalars(select(Step).where(Step.job_id == job_id)).all()
        for step in rows:
            if step.status in {"queued", "running"}:
                step.status = "failed"
                step.error = error or "Обработка прервана"
                step.completed_at = now()
        job.status = "completed" if all(step.status == "completed" for step in rows) else "failed"
        job.completed_at = now()
        job.lease_until = None
        job.lease_token = None
        audit(db, None, "mri." + job.status, job.id)


def run_job(job_id):
    token = new_id()
    claimed = claim(job_id, token)
    if not claimed:
        return
    job, study, steps = claimed
    stop = threading.Event()
    thread = threading.Thread(target=heartbeat, args=(job_id, token, stop), daemon=True)
    thread.start()
    folder = None
    try:
        if not available_grant(job.grant_id):
            finish(job_id, token, "Доступ на обработку отозван")
            return
        folder = storage.scratch()
        source = folder / study.file_key.rsplit("/", 1)[-1]
        storage.fetch(study.file_key, source)
        planned = {step.method for step in steps}
        for step in steps:
            if step.status in {"completed", "failed"}:
                continue
            if not available_grant(job.grant_id):
                finish(job_id, token, "Доступ на обработку отозван")
                return
            set_step(job_id, token, step.id, running=True)
            out = folder / step.method
            out.mkdir()
            objects = {}
            try:
                dependency = methods.preparation(step.method, planned)
                # Older jobs submitted MRI Visual Scores directly to an external pipeline.
                if step.method == "visual" and dependency not in planned:
                    dependency = None
                prepared = fetch_preparation(job, dependency, folder) if dependency else None
                if dependency and not prepared:
                    name = methods.CATALOG[dependency][0]
                    set_step(job_id, token, step.id, error=f"Не получено подготовленное изображение: {name}")
                    continue
                if step.method in methods.REUSABLE_FILES and (previous := prior_artifacts(job, step.method)):
                    metrics, objects = {"reused": True}, previous
                    if step.method == "freesurfer":
                        metrics["registration_space"] = "MNI305"
                else:
                    if remote.REMOTE_URL and step.method != "demo":
                        metrics, produced = remote.execute(step.id, step.method, source, out, prepared)
                    else:
                        metrics, produced = methods.execute(step.method, source, out, prepared)
                    for name, file in produced.items():
                        key = f"clients/{study.client_id}/studies/{study.id}/jobs/{job_id}/{step.id}/{token}/{name}"
                        storage.put(file, key)
                        objects[name] = key
                set_step(job_id, token, step.id, payload=(metrics, objects))
            except Exception:
                log.exception("Method %s failed in job %s", step.method, job_id)
                for key in objects.values():
                    if f"/{token}/" in key:
                        try:
                            storage.delete(key)
                        except Exception:
                            log.exception("Result cleanup failed for job %s", job_id)
                set_step(job_id, token, step.id, error="Инструмент не завершил обработку. Повторите запуск или обратитесь к администратору.")
        finish(job_id, token)
    except Exception:
        log.exception("Job %s failed", job_id)
        finish(job_id, token, "Сбой вычислительной подсистемы или хранилища")
    finally:
        stop.set()
        thread.join()
        if folder:
            shutil.rmtree(folder, ignore_errors=True)


def local_worker():
    def report_health():
        while True:
            (WORK_DIR / "worker.heartbeat").touch()
            time.sleep(10)

    threading.Thread(target=report_health, daemon=True).start()
    while True:
        try:
            for job_id in queue_ids():
                run_job(job_id)
        except Exception:
            log.exception("Could not read or process the queue")
        time.sleep(2)

