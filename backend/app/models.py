from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, new_id, now

document = JSON().with_variant(JSONB(), "postgresql")


class Record:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)


class User(Record, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Profile(Base):
    __tablename__ = "profiles"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    details: Mapped[dict] = mapped_column(document, default=dict)


class Organization(Record, Base):
    __tablename__ = "organizations"
    name: Mapped[str] = mapped_column(String(150), unique=True)


class Membership(Base):
    __tablename__ = "organization_memberships"
    psychologist_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    joined_at: Mapped[datetime] = mapped_column(default=now)


class SessionToken(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(index=True)


class AccessGrant(Record, Base):
    __tablename__ = "access_grants"
    client_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    psychologist_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    permissions: Mapped[list] = mapped_column(document)
    created_at: Mapped[datetime] = mapped_column(default=now)
    revoked_at: Mapped[datetime | None]
    __table_args__ = (
        Index("one_active_grant", "client_id", "psychologist_id", unique=True,
              postgresql_where=text("revoked_at IS NULL"), sqlite_where=text("revoked_at IS NULL")),
    )


class Message(Record, Base):
    __tablename__ = "messages"
    grant_id: Mapped[str] = mapped_column(ForeignKey("access_grants.id"), index=True)
    sender_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    content: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(default=now)
    attachments: Mapped[list[dict] | None] = mapped_column(document)


class Study(Record, Base):
    __tablename__ = "mri_studies"
    client_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    file_key: Mapped[str] = mapped_column(Text)
    info: Mapped[dict] = mapped_column(document)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Job(Record, Base):
    __tablename__ = "processing_jobs"
    study_id: Mapped[str] = mapped_column(ForeignKey("mri_studies.id"), index=True)
    grant_id: Mapped[str] = mapped_column(ForeignKey("access_grants.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    created_at: Mapped[datetime] = mapped_column(default=now)
    started_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]
    lease_until: Mapped[datetime | None] = mapped_column(index=True)
    lease_token: Mapped[str | None] = mapped_column(String(36))
    __table_args__ = (Index("one_active_job_per_grant", "study_id", "grant_id", unique=True,
                            postgresql_where=text("status IN ('queued','running')"),
                            sqlite_where=text("status IN ('queued','running')")),)


class Step(Record, Base):
    __tablename__ = "processing_job_methods"
    job_id: Mapped[str] = mapped_column(ForeignKey("processing_jobs.id"), index=True)
    method: Mapped[str] = mapped_column(String(40))
    position: Mapped[int]
    status: Mapped[str] = mapped_column(String(20), default="queued")
    started_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]
    error: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("job_id", "method"), UniqueConstraint("job_id", "position"))


class ProcessingResult(Record, Base):
    __tablename__ = "processing_results"
    step_id: Mapped[str] = mapped_column(ForeignKey("processing_job_methods.id"), unique=True)
    files: Mapped[dict] = mapped_column(document)
    metrics: Mapped[dict] = mapped_column(document)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Assignment(Record, Base):
    __tablename__ = "test_assignments"
    grant_id: Mapped[str] = mapped_column(ForeignKey("access_grants.id"), index=True)
    due_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=now)


class AssignmentTest(Record, Base):
    __tablename__ = "assignment_tests"
    assignment_id: Mapped[str] = mapped_column(ForeignKey("test_assignments.id"), index=True)
    code: Mapped[str] = mapped_column(String(40))
    version: Mapped[str] = mapped_column(String(12))
    position: Mapped[int]
    trials: Mapped[list] = mapped_column(document)
    __table_args__ = (UniqueConstraint("assignment_id", "position"),)


class TestResult(Record, Base):
    __tablename__ = "test_results"
    test_id: Mapped[str] = mapped_column(ForeignKey("assignment_tests.id"), unique=True)
    answers: Mapped[list] = mapped_column(document)
    metrics: Mapped[dict] = mapped_column(document)
    completed_at: Mapped[datetime] = mapped_column(default=now)


class Report(Record, Base):
    __tablename__ = "psychologist_reports"
    grant_id: Mapped[str] = mapped_column(ForeignKey("access_grants.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    processing_results: Mapped[list] = mapped_column(document, default=list)
    test_results: Mapped[list] = mapped_column(document, default=list)
    created_at: Mapped[datetime] = mapped_column(default=now)
    published_at: Mapped[datetime | None]
    author: Mapped[dict | None] = mapped_column(document)
    document: Mapped[dict | None] = mapped_column(document, deferred=True)


class Transfer(Record, Base):
    __tablename__ = "data_transfers"
    target_grant_id: Mapped[str] = mapped_column(ForeignKey("access_grants.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class TransferItem(Record, Base):
    __tablename__ = "transfer_items"
    transfer_id: Mapped[str] = mapped_column(ForeignKey("data_transfers.id"), index=True)
    study_id: Mapped[str | None] = mapped_column(ForeignKey("mri_studies.id"), index=True)
    processing_result_id: Mapped[str | None] = mapped_column(ForeignKey("processing_results.id"), index=True)
    test_result_id: Mapped[str | None] = mapped_column(ForeignKey("test_results.id"), index=True)
    report_id: Mapped[str | None] = mapped_column(ForeignKey("psychologist_reports.id"), index=True)
    __table_args__ = (CheckConstraint(
        "(CASE WHEN study_id IS NULL THEN 0 ELSE 1 END + "
        "CASE WHEN processing_result_id IS NULL THEN 0 ELSE 1 END + "
        "CASE WHEN test_result_id IS NULL THEN 0 ELSE 1 END + "
        "CASE WHEN report_id IS NULL THEN 0 ELSE 1 END) = 1", name="exactly_one_transfer_material"),)


class AuditEvent(Record, Base):
    __tablename__ = "audit_events"
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(60))
    target_id: Mapped[str | None] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(default=now, index=True)

