"""M2 application, approval and delivery tables."""

from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Date, Index, Integer, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy import text
from sqlalchemy.orm import Mapped, mapped_column

from services.m2.db import Base


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        CheckConstraint("end_at > start_at", name="time_order"),
        CheckConstraint("attendee_count > 0", name="positive_attendees"),
        CheckConstraint("char_length(purpose) BETWEEN 1 AND 500", name="purpose_length"),
        CheckConstraint("char_length(applicant_id) > 0", name="applicant_id_nonempty"),
        CheckConstraint("char_length(applicant_department_id) > 0", name="department_id_nonempty"),
        CheckConstraint("char_length(room_id) > 0", name="room_id_nonempty"),
        CheckConstraint("status IN ('SUBMITTING','PENDING_DEPT','PENDING_VENUE','APPROVED','REJECTED','WITHDRAWN','EXPIRED','CANCELLED','CONFLICT','SUBMIT_FAILED')", name="status"),
        CheckConstraint("m1_sync_state IN ('HELD','RELEASING','RELEASED','RELEASE_FAILED')", name="sync_state"),
        CheckConstraint("m1_revision IN (1,2) AND submit_attempts >= 0 AND version > 0", name="workflow_numbers"),
        Index("ix_applications_room_slot", "room_id", "start_at", "end_at", "status"),
        Index("ix_applications_owner_created_id", "applicant_id", "created_at", "application_id"),
    )

    # Legacy core-only rows have no workflow status or public number.
    code: Mapped[str | None] = mapped_column(Text, unique=True)
    activity_type: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    room_name: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int | None] = mapped_column(Integer)
    m1_sync_state: Mapped[str | None] = mapped_column(Text)
    m1_revision: Mapped[int | None] = mapped_column(Integer)
    submit_attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    workflow_snapshot: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))

    application_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    applicant_id: Mapped[str] = mapped_column(Text)
    applicant_department_id: Mapped[str] = mapped_column(Text)
    room_id: Mapped[str] = mapped_column(Text)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    purpose: Mapped[str] = mapped_column(Text)
    attendee_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ApplicationCreationKey(Base):
    """Durable core-create identity; not a submitted-workflow/HTTP receipt."""

    __tablename__ = "application_creation_keys"
    __table_args__ = (
        CheckConstraint("char_length(user_id) > 0", name="user_nonempty"),
        CheckConstraint("action = 'core-create-v1'", name="core_action"),
        CheckConstraint("target = '/applications/core'", name="core_target"),
        CheckConstraint("char_length(key) > 0", name="key_nonempty"),
        CheckConstraint("request_digest ~ '^m2[.]application-create[.]v1:sha256:[0-9a-f]{64}$'",
                        name="digest_format"),
    )

    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    action: Mapped[str] = mapped_column(Text, primary_key=True)
    target: Mapped[str] = mapped_column(Text, primary_key=True)
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    request_digest: Mapped[str] = mapped_column(Text)
    application_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("m2.applications.application_id"), unique=True)


class ApprovalTask(Base):
    __tablename__ = "approval_tasks"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    application_id: Mapped[UUID] = mapped_column(ForeignKey("m2.applications.application_id"))
    level: Mapped[str] = mapped_column(Text)
    department_id: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    handled_by: Mapped[str | None] = mapped_column(Text)
    handled_by_name: Mapped[str | None] = mapped_column(Text)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("level IN ('DEPT','VENUE')", name="level"),
        CheckConstraint("status IN ('PENDING','APPROVED','REJECTED','EXPIRED','CLOSED')", name="status"),
        Index("uq_approval_tasks_level", "application_id", "level", unique=True),
        Index("uq_approval_tasks_pending", "application_id", unique=True, postgresql_where=text("status = 'PENDING'")),
        Index("ix_approval_tasks_due", "status", "deadline_at"),
    )


class ApplicationEvent(Base):
    __tablename__ = "application_events"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    application_id: Mapped[UUID] = mapped_column(ForeignKey("m2.applications.application_id"), index=True)
    type: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[str] = mapped_column(Text)
    actor_name: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Outbox(Base):
    __tablename__ = "outbox"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    application_id: Mapped[UUID] = mapped_column(ForeignKey("m2.applications.application_id"))
    kind: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB)
    idempotency_key: Mapped[str] = mapped_column(Text, unique=True)
    status: Mapped[str] = mapped_column(Text, default="PENDING")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    lease_token: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("kind IN ('M1_BLOCK','NOTIFICATION','AUDIT')", name="kind"),
        CheckConstraint("status IN ('PENDING','DONE','FAILED')", name="status"),
        CheckConstraint("attempts >= 0", name="attempts"),
        Index("ix_outbox_due", "status", "next_attempt_at"),
    )


class CodeCounter(Base):
    __tablename__ = "code_counters"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    last_value: Mapped[int] = mapped_column(Integer)
    __table_args__ = (CheckConstraint("last_value BETWEEN 1 AND 9999", name="daily_limit"),)


class SubmissionKey(Base):
    """Public HTTP receipt. Historical core-only keys have a different payload."""
    __tablename__ = "submission_keys"
    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    digest: Mapped[str] = mapped_column(Text)
    application_id: Mapped[UUID] = mapped_column(ForeignKey("m2.applications.application_id"), unique=True)
    response_status: Mapped[int | None] = mapped_column(Integer)
    response_body: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
