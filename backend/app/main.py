import asyncio
import logging
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import func, or_, select, text

from . import access, admin, auth, cognitive, collaboration, mri
from .chat_uploads import MAX_CHAT_BODY
from .config import MAX_UPLOAD, SECURE_COOKIES
from .report_document import MAX_REPORT_BODY
from .db import engine, transaction
from .models import AccessGrant, AuditEvent, Job, Message, Report, Step, Study

log = logging.getLogger(__name__)
app = FastAPI(title="НейроКонтур API", version="1.0.0", docs_url=None if SECURE_COOKIES else "/api/docs",
              redoc_url=None, openapi_url=None if SECURE_COOKIES else "/api/openapi.json")


@app.middleware("http")
async def protect(request: Request, next_handler):
    if request.method in {"POST", "PATCH", "PUT", "DELETE"} and request.headers.get("X-MRI-Request") != "1":
        return JSONResponse({"detail": "Требуется заголовок X-MRI-Request"}, status_code=403)
    size = request.headers.get("Content-Length")
    if size and size.isdecimal():
        limit = MAX_UPLOAD if request.url.path == "/api/mri/studies" else 1024**2
        if (request.method == "POST" and request.url.path.startswith("/api/grants/") and request.url.path.endswith("/reports")
                or request.method == "PATCH" and request.url.path.startswith("/api/reports/")):
            limit = MAX_REPORT_BODY
        if (request.method == "POST" and request.url.path.startswith("/api/grants/")
                and request.url.path.endswith("/messages/attachments")):
            limit = MAX_CHAT_BODY
        if int(size) > limit:
            return JSONResponse({"detail": "Превышен допустимый размер запроса"}, status_code=413)
    response = await next_handler(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_request, exc):
    return JSONResponse({"detail": "Проверьте заполнение полей",
                         "fields": [".".join(map(str, error["loc"][1:])) for error in exc.errors()]}, status_code=422)


for module in (auth, access, cognitive, collaboration, mri, admin):
    app.include_router(module.router, prefix="/api")


@app.get("/api/health")
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1 FROM users LIMIT 1"))
        return {"status": "ok"}
    except Exception:
        log.exception("Readiness check failed")
        return JSONResponse({"status": "error"}, status_code=503)


def event_version(token):
    with transaction() as db:
        user = auth.by_session(db, token)
        if not user or user.role == "admin":
            return None
        membership = or_(AccessGrant.client_id == user.id, AccessGrant.psychologist_id == user.id)
        live = select(AccessGrant.id).where(membership, AccessGrant.revoked_at.is_(None))
        chat = select(AccessGrant.id).where(membership, AccessGrant.revoked_at.is_(None))
        if user.role == "psychologist":
            grants = db.scalars(select(AccessGrant).where(membership, AccessGrant.revoked_at.is_(None))).all()
            chat = select(AccessGrant.id).where(AccessGrant.id.in_([g.id for g in grants if "chat" in g.permissions]))
            live = select(AccessGrant.id).where(AccessGrant.id.in_([g.id for g in grants if "mri" in g.permissions]))
        job_query = select(Job.id).where(Job.grant_id.in_(live))
        if user.role == "client":
            job_query = select(Job.id).join(Study).where(Study.client_id == user.id)
        event_keys = select(AccessGrant.id).where(membership)
        event = db.scalar(select(func.max(AuditEvent.created_at)).where(
            or_(AuditEvent.actor_id == user.id, AuditEvent.target_id.in_(event_keys))))
        message = db.scalar(select(func.max(Message.sent_at)).where(Message.grant_id.in_(chat)))
        step = db.scalar(select(func.max(func.coalesce(Step.completed_at, Step.started_at))).where(Step.job_id.in_(job_query)))
        report = db.scalar(select(func.max(Report.published_at)).join(AccessGrant).where(AccessGrant.client_id == user.id))
        return event, message, step, report


@app.websocket("/api/events/live")
async def events(websocket: WebSocket):
    origin = urlsplit(websocket.headers.get("origin", ""))
    if origin.scheme not in {"http", "https"} or origin.netloc != websocket.headers.get("host"):
        await websocket.close(code=1008)
        return
    token = websocket.cookies.get(auth.COOKIE)
    if not token:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    version = ()
    try:
        while True:
            new = await asyncio.to_thread(event_version, token)
            if new is None:
                await websocket.close(code=1008)
                return
            if new != version:
                await websocket.send_json({"type": "refresh"})
                version = new
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=3)
                await asyncio.sleep(1)
            except TimeoutError:
                pass
    except WebSocketDisconnect:
        return

