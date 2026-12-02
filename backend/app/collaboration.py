from datetime import datetime
import shutil

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import or_, select

from . import storage
from .access import active_grant, client_grant, missing, transferred
from .auth import Current, DB, audit, profile, require_role
from .chat_uploads import attachment_key, attachment_response, clean_objects, stage_files
from .db import new_id, now, timestamp, transaction
from .lists import created_in, list_rows
from .models import AccessGrant, Message, ProcessingResult, Report
from .records import read_processing, read_test_result, selected_ids
from .report_document import ReportDocument, build_document, validate_document_access
from .report_pdf import generate_pdf

router = APIRouter()


class MessageInput(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class ReportInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(default="", max_length=25000)
    processing_results: list[str] = Field(default_factory=list, max_length=100)
    test_results: list[str] = Field(default_factory=list, max_length=100)
    document: ReportDocument | None = None

    @field_validator("title")
    @classmethod
    def clean(cls, value):
        if not value.strip():
            raise ValueError("Заполните поле")
        return value.strip()

    @model_validator(mode="after")
    def has_content(self):
        if self.document is None and not self.content.strip():
            raise ValueError("Введите текст отчёта")
        if self.document is not None and not (
            self.document.introduction.strip() or self.document.conclusion.strip() or self.document.sections
        ):
            raise ValueError("Заполните отчёт")
        return self


def message_data(row):
    return {"id": row.id, "sender_id": row.sender_id, "content": row.content, "sent_at": timestamp(row.sent_at),
            "attachments": row.attachments or []}


def readable_chat(db, grant_id, user):
    grant = db.get(AccessGrant, grant_id)
    if not grant or user.id != grant.client_id:
        return active_grant(db, grant_id, user, "chat")
    return grant


@router.get("/grants/{grant_id}/messages")
def messages(grant_id: str, user: Current, db: DB, take: int = Query(100, ge=1, le=200), before: str | None = None):
    readable_chat(db, grant_id, user)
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


@router.post("/grants/{grant_id}/messages/attachments", status_code=201)
def send_message_with_attachments(grant_id: str, user: Current, files: list[UploadFile] = File(...),
                                  content: str = Form("", max_length=4000)):
    folder = None
    written = []
    try:
        with transaction() as db:
            grant = active_grant(db, grant_id, user, "chat", write=True)
            folder = storage.scratch()
            files_to_store = stage_files(files, folder)
            row = Message(id=new_id(), grant_id=grant.id, sender_id=user.id, content=content.strip(),
                          attachments=[metadata for metadata, _, _ in files_to_store])
            for metadata, source, preview in files_to_store:
                key = attachment_key(grant, row, metadata["id"])
                written.append(key)
                storage.put(source, key)
                if preview:
                    preview_key = key + ".preview.jpg"
                    written.append(preview_key)
                    storage.put(preview, preview_key)
            db.add(row)
            db.flush()
            return message_data(row)
    except Exception:
        clean_objects(written)
        raise
    finally:
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)


@router.get("/grants/{grant_id}/messages/{message_id}/attachments/{attachment_id}")
def read_message_attachment(grant_id: str, message_id: str, attachment_id: str, user: Current, db: DB,
                            preview: bool = False):
    grant = readable_chat(db, grant_id, user)
    row = db.get(Message, message_id)
    if not row or row.grant_id != grant.id:
        raise missing()
    attachment = next((file for file in row.attachments or [] if file["id"] == attachment_id), None)
    if not attachment or (preview and not attachment["preview"]):
        raise missing()
    return attachment_response(grant, row, attachment, preview)


def demo_result_ids(db, ids):
    return set(db.scalars(select(ProcessingResult.id).where(
        ProcessingResult.id.in_(ids), ProcessingResult.metrics["demo"].as_boolean().is_(True),
    ))) if ids else set()


def report_data(db, report, user, grant, demo_ids=None, *, detailed=True):
    link_author = user.role == "client" or (user.id == grant.psychologist_id and not grant.revoked_at)
    if demo_ids is None:
        demo_ids = demo_result_ids(db, report.processing_results)
    document = report.document if detailed else None
    data = {"id": report.id, "grant_id": report.grant_id, "title": report.title, "content": report.content,
            "created_at": timestamp(report.created_at), "published_at": timestamp(report.published_at),
            "demo": bool(demo_ids.intersection(report.processing_results) or (document and document.get("demo"))),
            "processing_results": report.processing_results if link_author else [],
            "test_results": report.test_results if link_author else []}
    if detailed:
        data.update(document=document, author=report.author)
    return data


def validate_report_links(db, user, grant, body):
    for result_id in set(body.processing_results):
        _, _, _, study = read_processing(db, user, result_id)
        if study.client_id != grant.client_id:
            raise missing()
    for result_id in set(body.test_results):
        _, _, source = read_test_result(db, user, result_id)
        if source.client_id != grant.client_id:
            raise missing()


def report_values(db, user, grant, body):
    if body.document is None:
        validate_report_links(db, user, grant, body)
        return {**body.model_dump(exclude={"document"}), "content": body.content.strip()}
    document, processing, tests = build_document(db, user, grant, body.document)
    content = "\n\n".join(filter(None, (document["introduction"], document["conclusion"])))
    return dict(title=body.title, content=content, processing_results=processing, test_results=tests, document=document)


@router.get("/reports")
def reports(user: Current, db: DB, grant_id: str | None = None,
            created_from: datetime | None = None, created_before: datetime | None = None,
            take: int | None = Query(None, ge=1, le=50), before: str | None = Query(None, max_length=80)):
    require_role(user, "client", "psychologist")
    query = select(Report, AccessGrant).join(AccessGrant)
    if user.role == "client":
        query = query.where(AccessGrant.client_id == user.id, Report.published_at.is_not(None))
    else:
        grant = active_grant(db, grant_id, user, "reports")
        query = query.where(AccessGrant.client_id == grant.client_id, or_(
            AccessGrant.id == grant.id,
            Report.published_at.is_not(None) & Report.id.in_(selected_ids(grant, "report")),
        ))
    query = created_in(query, Report.created_at, created_from, created_before)
    rows, cursor = list_rows(db, query, Report, take, before)
    demo_ids = demo_result_ids(db, {item for report, _ in rows for item in report.processing_results})
    items = [report_data(db, report, user, grant, demo_ids, detailed=False) for report, grant in rows]
    return items if take is None else {"items": items, "next_cursor": cursor}


def accessible_report(db, user, report_id):
    report = db.get(Report, report_id)
    if not report:
        raise missing()
    source = db.get(AccessGrant, report.grant_id)
    if user.id == source.client_id:
        if not report.published_at:
            raise missing()
    else:
        grant = client_grant(db, source.client_id, user, "reports")
        if not grant or (grant.id != source.id and (not report.published_at or not transferred(db, grant, "report", report.id))):
            raise missing()
    return report, source


@router.get("/reports/{report_id}")
def read_report(report_id: str, user: Current, db: DB):
    report, source = accessible_report(db, user, report_id)
    return report_data(db, report, user, source)


@router.get("/reports/{report_id}/pdf")
def download_report(report_id: str, user: Current, db: DB):
    report, source = accessible_report(db, user, report_id)
    data = report_data(db, report, user, source)
    return Response(generate_pdf(data), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="report-{report.id}.pdf"'})


@router.post("/grants/{grant_id}/reports", status_code=201)
def create_report(grant_id: str, body: ReportInput, user: Current, db: DB):
    require_role(user, "psychologist")
    grant = active_grant(db, grant_id, user, "reports", write=True)
    report = Report(grant_id=grant.id, **report_values(db, user, grant, body))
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
    if report.document is not None and body.document is None:
        raise HTTPException(422, "Передайте структуру отчёта")
    for key, value in report_values(db, user, grant, body).items():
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
        if report.document is not None:
            validate_document_access(db, user, grant, report.document)
        else:
            validate_report_links(db, user, grant, report)
        specialist = profile(db, user)
        details = specialist["details"]
        report.author = {
            "full_name": " ".join(filter(None, (details.get("surname"), specialist["name"], details.get("patronymic")))),
            "specialization": details.get("specialization", ""),
            "organizations": sorted(specialist["organizations"]),
        }
        report.published_at = now()
        audit(db, user, "report.published", report.id)
    return report_data(db, report, user, grant)

