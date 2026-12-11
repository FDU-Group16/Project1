"""Shared M2 workflow operations. Pass an active SQLAlchemy Session.

The caller locks the application and commits the transaction. Network delivery
is performed after commit. Both approval levels use these same operations.
"""
from datetime import timedelta
from zoneinfo import ZoneInfo

from uuid import NAMESPACE_URL, uuid5
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from services.platform import utc_text
from services.m2.models import ApplicationEvent, ApprovalTask, CodeCounter, Outbox


def deadline_for(created_at, starts_at):
    return min(created_at + timedelta(hours=24), starts_at - timedelta(hours=2))


def next_code(conn, now):
    """Allocate a number in the local business day, atomically with creation."""
    day = now.astimezone(ZoneInfo("Asia/Shanghai")).date()
    statement = insert(CodeCounter).values(day=day, last_value=1)
    number = conn.scalar(statement.on_conflict_do_update(
        index_elements=[CodeCounter.day], set_={"last_value": CodeCounter.last_value + 1}
    ).returning(CodeCounter.last_value))
    return f"RA-{day:%Y%m%d}-{number:04d}"


def open_task(conn, application, level, now):
    """Create the next approval level using the application's trusted department."""
    task = ApprovalTask(application_id=application.application_id, level=level,
                        department_id=application.applicant_department_id if level == "DEPT" else None,
                        status="PENDING", version=1, created_at=now,
                        deadline_at=deadline_for(now, application.start_at))
    conn.add(task)
    conn.flush()
    return task


def close_open_tasks(conn, application_id, status, now):
    """Close only pending tasks; retain the history of handled levels."""
    if status not in {"CLOSED", "EXPIRED"}:
        raise ValueError("Expected CLOSED or EXPIRED")
    conn.execute(update(ApprovalTask).where(
        ApprovalTask.application_id == application_id, ApprovalTask.status == "PENDING"
    ).values(status=status, handled_at=now, version=ApprovalTask.version + 1))


def add_event(conn, application, event_type, actor_id, actor_name, detail, now):
    conn.add(ApplicationEvent(application_id=application.application_id, type=event_type,
                              actor_id=actor_id, actor_name=actor_name, detail=detail, created_at=now))


def enqueue(conn, application, kind, key, payload, now):
    """Duplicate identical intents coalesce; conflicting reuse rolls back the caller."""
    row = insert(Outbox).values(application_id=application.application_id, kind=kind,
                                idempotency_key=key, payload=payload, created_at=now,
                                next_attempt_at=now, attempts=0, status="PENDING")
    if conn.scalar(row.on_conflict_do_nothing(index_elements=[Outbox.idempotency_key]).returning(Outbox.id)):
        return
    old = conn.scalar(select(Outbox).where(Outbox.idempotency_key == key))
    if old.application_id != application.application_id or old.kind != kind or old.payload != payload:
        raise ValueError("Conflicting outbox idempotency key")


def enqueue_block(conn, application, status, now):
    revision = 1 if status == "ACTIVE" else 2
    payload = dict(roomId=application.room_id, revision=revision, status=status,
                   startsAt=utc_text(application.start_at), endsAt=utc_text(application.end_at))
    enqueue(conn, application, "M1_BLOCK", f"m2:{application.application_id}:block:{revision}", payload, now)
    application.m1_revision = revision


def enqueue_release(conn, application, now):
    """Schedule the immutable revision 2 release in the caller's transaction."""
    enqueue_block(conn, application, "RELEASED", now)
    application.m1_sync_state = "RELEASING"


def enqueue_notification(conn, application, recipient_id, category, title, body, now, *, link=None):
    key = "m2:" + str(uuid5(NAMESPACE_URL, f"{application.application_id}/{application.version}/{category}/{recipient_id}"))
    payload = dict(eventId=key, recipientId=recipient_id, category=category, title=title, body=body,
                   link=link or f"/m2/applications/{application.application_id}", sourceSystem="M2",
                   sourceRef=str(application.application_id))
    enqueue(conn, application, "NOTIFICATION", key, payload, now)


def enqueue_audit(conn, application, action, actor, result, detail, now):
    key = f"m2:{application.application_id}:{application.version}:{action}"
    payload = dict(eventId=key, occurredAt=utc_text(now), sourceSystem="M2", actor=actor,
                   action=action, target=dict(type="APPLICATION", id=str(application.application_id),
                                              code=application.code), result=result, detail=detail)
    enqueue(conn, application, "AUDIT", key, payload, now)
