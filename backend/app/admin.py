import shutil
import time

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import delete, func, select, text

from .auth import Current, DB, audit, public, require_role
from .config import REDIS_URL, S3_BUCKET, S3_ENDPOINT, WORK_DIR
from .db import now, timestamp
from .models import AuditEvent, Job, SessionToken, Step, User

router = APIRouter(prefix="/admin")


def component_health():
    from .db import engine
    statuses = {"database": "ok", "storage": "ok", "broker": "local", "worker": "error"}
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        statuses["database"] = "error"
    try:
        if S3_ENDPOINT:
            from .storage import s3
            s3().head_bucket(Bucket=S3_BUCKET)
        else:
            shutil.disk_usage(WORK_DIR)
    except Exception:
        statuses["storage"] = "error"
    if REDIS_URL:
        try:
            from redis import Redis
            redis = Redis.from_url(REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
            redis.ping()
            statuses["broker"] = "ok"
            if redis.exists("mri:worker:alive"):
                statuses["worker"] = "ok"
        except Exception:
            statuses["broker"] = "error"
    else:
        heartbeat = WORK_DIR / "worker.heartbeat"
        if heartbeat.is_file() and time.time() - heartbeat.stat().st_mtime < 30:
            statuses["worker"] = "ok"
    return statuses


class StateInput(BaseModel):
    active: bool


@router.get("/status")
def status(user: Current, db: DB):
    require_role(user, "admin")
    counts = dict(db.execute(select(Job.status, func.count()).group_by(Job.status)).all())
    failures = db.execute(select(Step, Job).join(Job).where(Step.status == "failed")
                          .order_by(Step.completed_at.desc()).limit(30)).all()
    disk = shutil.disk_usage(WORK_DIR)
    stalled = db.scalar(select(func.count()).select_from(Job).where(Job.status == "running", Job.lease_until < now()))
    return {"components": component_health(), "queue": counts, "stalled": stalled,
            "workspace_disk": {"total": disk.total, "free": disk.free},
            "failures": [{"job_id": job.id, "method": step.method, "at": timestamp(step.completed_at)} for step, job in failures]}


@router.get("/users")
def users(user: Current, db: DB, q: str = Query("", max_length=120), offset: int = Query(0, ge=0)):
    require_role(user, "admin")
    query = select(User).order_by(User.created_at.desc(), User.id)
    if q.strip():
        query = query.where(User.email.contains(q.strip().lower(), autoescape=True))
    return [public(row, email=True) for row in db.scalars(query.offset(offset).limit(50))]


@router.patch("/users/{target_id}")
def set_state(target_id: str, body: StateInput, user: Current, db: DB):
    require_role(user, "admin")
    target = db.get(User, target_id)
    if not target:
        raise HTTPException(404, "Аккаунт не найден")
    if target.role == "admin":
        raise HTTPException(403, "Управление администраторами доступно через сервер")
    target.active = body.active
    if not body.active:
        db.execute(delete(SessionToken).where(SessionToken.user_id == target.id))
    audit(db, user, "account.enabled" if body.active else "account.disabled", target.id)
    return public(target, email=True)


@router.get("/events")
def events(user: Current, db: DB):
    require_role(user, "admin")
    rows = db.scalars(select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(200))
    return [{"id": row.id, "action": row.action, "created_at": timestamp(row.created_at)} for row in rows]

