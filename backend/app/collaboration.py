from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select

from .access import active_grant, missing, transferred
from .auth import Current, DB, audit, require_role
from .db import now, timestamp
from .models import AccessGrant, Message, ProcessingResult, Report
from .records import read_processing, read_test_result, selected_ids

router = APIRouter()


class MessageInput(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class ReportInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=25000)
    processing_results: list[str] = Field(default_factory=list, max_length=100)
    test_results: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("title", "content")
    @classmethod
    def clean(cls, value):
        if not value.strip():
            raise ValueError("Заполните поле")
        return value.strip()


def message_data(row):
    return {"id": row.id, "sender_id": row.sender_id, "content": row.content, "sent_at": timestamp(row.sent_at)}


@router.get("/grants/{grant_id}/messages")
def messages(grant_id: str, user: Current, db: DB, take: int = Query(100, ge=1, le=200), before: str | None = None):
    grant = db.get(AccessGrant, grant_id)
    if not grant or user.id != grant.client_id:
        active_grant(db, grant_id, user, "chat")
    query = select(Message).where(Message.grant_id == grant_id)
    if before:
        previous = db.get(Message, before)
        if not previous or previous.grant_id != grant_id:
            raise missing()
        query = query.where(or_(Message.sent_at < previous.sent_at,
            (Message.sent_at == previous.sent_at) & (Message.id < previous.id)))
    return [message_data(row) for row in reversed(db.scalars(query.order_by(Message.sent_at.desc(), Message.id.desc()).limit(take)).all())]


@router.post("/grants/{grant_id}/messages", status_code=201)
def send_message(grant_id: str, body: MessageInput, user: Current, db: DB):
    active_grant(db, grant_id, user, "chat", write=True)
    if not body.content.strip():
        raise HTTPException(422, "Введите сообщение")
    row = Message(grant_id=grant_id, sender_id=user.id, content=body.content.strip())
    db.add(row)
    db.flush()
    return message_data(row)


def demo_result_ids(db, ids):
    return set(db.scalars(select(ProcessingResult.id).where(
        ProcessingResult.id.in_(ids), ProcessingResult.metrics["demo"].as_boolean().is_(True),
    ))) if ids else set()


def report_data(db, report, user, grant, demo_ids=None):
    link_author = user.role == "client" or (user.id == grant.psychologist_id and not grant.revoked_at)
    if demo_ids is None:
        demo_ids = demo_result_ids(db, report.processing_results)
    return {"id": report.id, "grant_id": report.grant_id, "title": report.title, "content": report.content,
            "created_at": timestamp(report.created_at), "published_at": timestamp(report.published_at),
            "demo": bool(demo_ids.intersection(report.processing_results)),
            "processing_results": report.processing_results if link_author else [],
            "test_results": report.test_results if link_author else []}


def validate_report_links(db, user, grant, body):
    for result_id in set(body.processing_results):
        _, _, _, study = read_processing(db, user, result_id)
        if study.client_id != grant.client_id:
            raise missing()
    for result_id in set(body.test_results):
        _, _, source = read_test_result(db, user, result_id)
        if source.client_id != grant.client_id:
            raise missing()


@router.get("/reports")
def reports(user: Current, db: DB, grant_id: str | None = None):
    require_role(user, "client", "psychologist")
    query = select(Report, AccessGrant).join(AccessGrant).order_by(Report.created_at.desc())
    if user.role == "client":
        query = query.where(AccessGrant.client_id == user.id, Report.published_at.is_not(None))
    else:
        grant = active_grant(db, grant_id, user, "reports")
        query = query.where(AccessGrant.client_id == grant.client_id, or_(
            AccessGrant.id == grant.id,
            Report.published_at.is_not(None) & Report.id.in_(selected_ids(grant, "report")),
        ))
    rows = db.execute(query).all()
    demo_ids = demo_result_ids(db, {item for report, _ in rows for item in report.processing_results})
    return [report_data(db, report, user, grant, demo_ids) for report, grant in rows]


@router.get("/reports/{report_id}")
def read_report(report_id: str, user: Current, db: DB):
    report = db.get(Report, report_id)
    if not report:
        raise missing()
    source = db.get(AccessGrant, report.grant_id)
    if user.id == source.client_id:
        if not report.published_at:
            raise missing()
    else:
        from .access import client_grant
        grant = client_grant(db, source.client_id, user, "reports")
        if not grant or (grant.id != source.id and (not report.published_at or not transferred(db, grant, "report", report.id))):
            raise missing()
    return report_data(db, report, user, source)


@router.post("/grants/{grant_id}/reports", status_code=201)
def create_report(grant_id: str, body: ReportInput, user: Current, db: DB):
    require_role(user, "psychologist")
    grant = active_grant(db, grant_id, user, "reports", write=True)
    validate_report_links(db, user, grant, body)
    report = Report(grant_id=grant.id, **body.model_dump())
    db.add(report)
    db.flush()
    audit(db, user, "report.created", report.id)
    return report_data(db, report, user, grant)


@router.patch("/reports/{report_id}")
def edit_report(report_id: str, body: ReportInput, user: Current, db: DB):
    require_role(user, "psychologist")
    report = db.scalar(select(Report).where(Report.id == report_id).with_for_update())
    if not report:
        raise missing()
    grant = active_grant(db, report.grant_id, user, "reports", write=True)
    if report.published_at:
        raise HTTPException(409, "Опубликованный отчёт защищён от редактирования")
    validate_report_links(db, user, grant, body)
    for key, value in body.model_dump().items():
        setattr(report, key, value)
    return report_data(db, report, user, grant)


@router.post("/reports/{report_id}/publish")
def publish_report(report_id: str, user: Current, db: DB):
    require_role(user, "psychologist")
    report = db.scalar(select(Report).where(Report.id == report_id).with_for_update())
    if not report:
        raise missing()
    grant = active_grant(db, report.grant_id, user, "reports", write=True)
    if not report.published_at:
        validate_report_links(db, user, grant, report)
        report.published_at = now()
        audit(db, user, "report.published", report.id)
    return report_data(db, report, user, grant)

