"""Deliver persisted payloads after commit and atomically resolve the matching lease."""
from datetime import timedelta
from uuid import uuid4
from sqlalchemy import select

from services.m2 import tasks
from services.m2.application_service import submit_response
from services.m2.models import Application, Outbox, SubmissionKey

BACKOFF = (1, 5, 30, 120, 600)
SYSTEM = {"type": "SYSTEM", "id": "system:m2-worker"}


def notify(conn, app, users, category, title, now, *, link=None):
    for user in set(users):
        tasks.enqueue_notification(conn, app, user, category, title, f"{app.code}：{title}", now, link=link)


def finish_block(conn, app, row, result, now):
    active = row.payload["revision"] == 1
    if active and app.status != "SUBMITTING":
        return
    app.updated_at = now
    app.version += 1
    snapshot = app.workflow_snapshot
    if active:
        actor = {"type": "USER", "id": app.applicant_id, "displayName": snapshot["applicantName"]}
        if result.success:
            app.status, app.m1_sync_state = "PENDING_DEPT", "HELD"
            task = tasks.open_task(conn, app, "DEPT", now)
            label, action = "教室已预占", "m2.application.submit"
            notify(conn, app, [app.applicant_id], "M2_SUBMITTED", "申请已提交", now)
            for recipient in snapshot["dept"]:
                tasks.enqueue_notification(conn, app, recipient, "M2_TASK_ASSIGNED", "有新的审批待办",
                                           f"{app.code} 等待院系审批", now, link=f"/m2/tasks/{task.id}")
        elif result.conflict:
            app.status = "CONFLICT"
            label, action = "该时段已有个人预约", "m2.application.conflict"
        else:
            app.status = "SUBMIT_FAILED"
            label, action = "教室预占失败", "m2.application.submit"
            if result.retry:
                tasks.enqueue_release(conn, app, now)
            notify(conn, app, [app.applicant_id, *snapshot["venue"]], "M2_SYNC_FAILED", label, now)
        key = conn.scalars(select(SubmissionKey).where(SubmissionKey.application_id == app.application_id).with_for_update()).one()
        if key.response_status is None:
            key.response_status, key.response_body = submit_response(app, now, count=result.count)
    else:
        actor = SYSTEM
        app.m1_sync_state = "RELEASED" if result.success else "RELEASE_FAILED"
        label, action = ("座位已释放" if result.success else "座位释放失败"), "m2.sync.release"
        if not result.success:
            notify(conn, app, snapshot["venue"], "M2_SYNC_FAILED", label, now,
                   link=f"/m2/applications/{app.application_id}/retry-sync")
    detail = {"revision":row.payload["revision"]}
    if result.code:
        detail["errorCode"] = result.code
    tasks.add_event(conn, app, label, actor["id"], actor.get("displayName", actor["id"]), detail, now)
    tasks.enqueue_audit(conn, app, action, actor, "SUCCESS" if result.success else "FAILURE", detail, now)


def dispatch_one(service, *, active, app_id=None):
    now = service.clock()
    with service.factory.begin() as conn:
        is_active = (Outbox.kind == "M1_BLOCK") & (Outbox.payload["revision"].as_integer() == 1)
        filter_kind = is_active if active else ((Outbox.kind != "M1_BLOCK") | (Outbox.payload["revision"].as_integer() == 2))
        query = select(Outbox).where(Outbox.status == "PENDING", Outbox.next_attempt_at <= now, filter_kind)
        if app_id is not None:
            query = query.where(Outbox.application_id == app_id)
        row = conn.scalar(query.order_by(Outbox.next_attempt_at, Outbox.created_at, Outbox.id)
                          .limit(1).with_for_update(skip_locked=True))
        if row is None:
            return False
        token = uuid4()
        row.lease_token = token
        row.next_attempt_at = now + timedelta(seconds=30)
        row.attempts += 1
    result = service.clients.deliver(row.kind, row.application_id, row.payload)
    now = service.clock()
    with service.factory.begin() as conn:
        app = conn.get(Application, row.application_id, with_for_update=True)
        current = conn.get(Outbox, row.id, with_for_update=True)
        if current.status != "PENDING" or current.lease_token != token:
            return True
        current.lease_token = None
        current.last_error = result.code or None
        if active:
            app.submit_attempts = current.attempts
        if result.retry and current.attempts <= len(BACKOFF):
            current.next_attempt_at = now + timedelta(seconds=BACKOFF[current.attempts - 1])
        else:
            current.status = "DONE" if result.success else "FAILED"
            if current.kind == "M1_BLOCK":
                finish_block(conn, app, current, result, now)
    return True


def drain(service, *, active, limit=100):
    for _ in range(limit):
        if not dispatch_one(service, active=active):
            break
