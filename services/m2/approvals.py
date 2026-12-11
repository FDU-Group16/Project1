"""M2 approval workflow and timeout expiration logic (M2-B: M2-04, M2-05, M2-08, M2-10)."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from services.m2 import tasks
from services.m2.clients import Clients, User
from services.m2.db import create_m2_engine, create_session_factory, database_url_from_env
from services.m2.models import Application, ApprovalTask
from services.m2.uow import M2UnitOfWork
from services.platform import Problem, utc_text, utcnow

_FACTORIES: dict[str, sessionmaker[Session]] = {}


def get_session_factory() -> sessionmaker[Session]:
    url = database_url_from_env()
    key = url.render_as_string(hide_password=False)
    factory = _FACTORIES.get(key)
    if factory is None:
        engine = create_m2_engine(url)
        factory = create_session_factory(engine)
        _FACTORIES[key] = factory
    return factory


def create_clients() -> Clients:
    d_url = os.getenv("D_BASE_URL", "").strip()
    m1_url = os.getenv("M1_BASE_URL", "").strip()
    d_token = os.getenv("D_M2_TOKEN", "").strip()
    m1_token = os.getenv("M1_M2_TOKEN", "").strip()
    if not d_url or not d_token:
        raise Problem(503, "DEPENDENCY_UNAVAILABLE", "身份服务未配置")
    return Clients(d_url=d_url, m1_url=m1_url or d_url, d_token=d_token, m1_token=m1_token)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def serialize_task(task: ApprovalTask, application: Application) -> dict[str, Any]:
    return {
        "id": str(task.id),
        "applicationId": str(task.application_id),
        "level": task.level,
        "departmentId": task.department_id,
        "status": task.status,
        "version": task.version,
        "deadlineAt": utc_text(_utc(task.deadline_at)),
        "handledBy": task.handled_by,
        "handledByName": task.handled_by_name,
        "handledAt": utc_text(_utc(task.handled_at)) if task.handled_at else None,
        "comment": task.comment,
        "createdAt": utc_text(_utc(task.created_at)),
        "application": {
            "id": str(application.application_id),
            "code": application.code,
            "roomId": application.room_id,
            "roomName": application.room_name,
            "applicantId": application.applicant_id,
            "applicantDepartmentId": application.applicant_department_id,
            "activityType": application.activity_type,
            "title": application.title or application.purpose,
            "description": application.description,
            "attendeeCount": application.attendee_count,
            "startsAt": utc_text(_utc(application.start_at)),
            "endsAt": utc_text(_utc(application.end_at)),
            "status": application.status,
        },
    }


def _check_approver_permission(user: User, task: ApprovalTask, application: Application) -> None:
    if application.applicant_id == user.id:
        raise Problem(403, "SELF_APPROVAL_FORBIDDEN", "不能审批本人提交的申请")
    if task.level == "DEPT":
        if "approval:dept" not in user.permissions or user.departmentId != application.applicant_department_id:
            raise Problem(403, "PERMISSION_DENIED", "无权处理该院系的一级审批任务")
    elif task.level == "VENUE":
        if "approval:venue" not in user.permissions:
            raise Problem(403, "PERMISSION_DENIED", "无权处理场地二级审批任务")
    else:
        raise Problem(403, "PERMISSION_DENIED", "无权处理该审批任务")


def _eligibility_clause(user: User):
    clauses = []
    if "approval:dept" in user.permissions and user.departmentId:
        clauses.append((ApprovalTask.level == "DEPT") & (ApprovalTask.department_id == user.departmentId))
    if "approval:venue" in user.permissions:
        clauses.append(ApprovalTask.level == "VENUE")
    if not clauses:
        raise Problem(403, "PERMISSION_DENIED", "需要审批权限")
    return or_(*clauses)


def list_tasks(
    factory: sessionmaker[Session],
    user: User,
    *,
    status: str = "PENDING",
    offset: int = 0,
    limit: int = 20,
) -> dict[str, Any]:
    if offset < 0 or not (1 <= limit <= 100):
        raise Problem(422, "INVALID_REQUEST", "offset 必须 >= 0 且 limit 在 1..100 之间")
    if status not in {"PENDING", "APPROVED", "REJECTED", "EXPIRED", "CLOSED"}:
        raise Problem(422, "INVALID_REQUEST", "无效的任务状态")
    eligibility = _eligibility_clause(user)
    with M2UnitOfWork(factory) as uow:
        base_filter = (
            (ApprovalTask.status == status)
            & (Application.applicant_id != user.id)
            & eligibility
        )
        total = uow.session.scalar(
            select(func.count(ApprovalTask.id))
            .join(Application, ApprovalTask.application_id == Application.application_id)
            .where(base_filter)
        ) or 0
        rows = uow.session.execute(
            select(ApprovalTask, Application)
            .join(Application, ApprovalTask.application_id == Application.application_id)
            .where(base_filter)
            .order_by(ApprovalTask.deadline_at.asc(), ApprovalTask.created_at.asc(), ApprovalTask.id.asc())
            .offset(offset)
            .limit(limit)
        ).all()
        items = [serialize_task(task, app) for task, app in rows]
        return {"items": items, "total": int(total), "offset": offset, "limit": limit}


def get_task(factory: sessionmaker[Session], user: User, task_id: UUID) -> dict[str, Any]:
    with M2UnitOfWork(factory) as uow:
        row = uow.session.execute(
            select(ApprovalTask, Application)
            .join(Application, ApprovalTask.application_id == Application.application_id)
            .where(ApprovalTask.id == task_id)
        ).first()
        if row is None:
            raise Problem(404, "TASK_NOT_FOUND", "审批任务不存在")
        task, application = row
        if task.handled_by != user.id:
            _check_approver_permission(user, task, application)
        return serialize_task(task, application)


def list_records(
    factory: sessionmaker[Session],
    user: User,
    *,
    offset: int = 0,
    limit: int = 20,
) -> dict[str, Any]:
    if offset < 0 or not (1 <= limit <= 100):
        raise Problem(422, "INVALID_REQUEST", "offset 必须 >= 0 且 limit 在 1..100 之间")
    with M2UnitOfWork(factory) as uow:
        base_filter = (ApprovalTask.handled_by == user.id) & ApprovalTask.status.in_(("APPROVED", "REJECTED"))
        total = uow.session.scalar(
            select(func.count(ApprovalTask.id)).where(base_filter)
        ) or 0
        rows = uow.session.execute(
            select(ApprovalTask, Application)
            .join(Application, ApprovalTask.application_id == Application.application_id)
            .where(base_filter)
            .order_by(ApprovalTask.handled_at.desc(), ApprovalTask.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
        items = [serialize_task(task, app) for task, app in rows]
        return {"items": items, "total": int(total), "offset": offset, "limit": limit}


def decide_task(
    factory: sessionmaker[Session],
    clients: Clients | None,
    user: User,
    task_id: UUID,
    *,
    decision: str,
    version: int,
    note: str | None,
    now: datetime | None = None,
) -> dict[str, Any]:
    if decision not in {"approve", "reject"}:
        raise ValueError("decision must be approve or reject")
    current_time = _utc(now or utcnow())

    if decision == "approve":
        cleaned_note = note.strip() if isinstance(note, str) and note.strip() else None
        if cleaned_note is not None and len(cleaned_note) > 500:
            raise Problem(422, "INVALID_REQUEST", "审批意见不能超过 500 字")
    else:
        cleaned_note = note.strip() if isinstance(note, str) else ""
        if not (5 <= len(cleaned_note) <= 500):
            raise Problem(422, "INVALID_REQUEST", "驳回理由需为 5–500 字")

    # Pre-check existence, permissions and level outside the write lock; fetch VENUE pool via HTTP if needed.
    with M2UnitOfWork(factory) as pre_uow:
        pre_row = pre_uow.session.execute(
            select(ApprovalTask, Application)
            .join(Application, ApprovalTask.application_id == Application.application_id)
            .where(ApprovalTask.id == task_id)
        ).first()
        if pre_row is None:
            raise Problem(404, "TASK_NOT_FOUND", "审批任务不存在")
        pre_task, pre_app = pre_row
        _check_approver_permission(user, pre_task, pre_app)
        if pre_task.status == "EXPIRED" or (
            pre_task.status == "PENDING" and current_time >= _utc(pre_task.deadline_at)
        ):
            raise Problem(409, "TASK_EXPIRED", "审批任务已超时")
        if pre_task.status != "PENDING" or pre_task.version != version:
            raise Problem(409, "TASK_ALREADY_HANDLED", "该任务已被其他审批人处理")
        needs_venue_pool = decision == "approve" and pre_task.level == "DEPT"
        applicant_id = pre_app.applicant_id

    venue_recipients: list[str] = []
    if needs_venue_pool and clients is not None:
        venue_recipients = [uid for uid in clients.approvers("approval:venue") if uid != applicant_id]

    new_task_status = "APPROVED" if decision == "approve" else "REJECTED"
    actor_payload = {"type": "USER", "id": user.id, "displayName": user.displayName}

    with M2UnitOfWork(factory) as uow:
        conn = uow.session
        updated_id = conn.scalar(
            update(ApprovalTask)
            .where(
                ApprovalTask.id == task_id,
                ApprovalTask.status == "PENDING",
                ApprovalTask.version == version,
                ApprovalTask.deadline_at > current_time,
            )
            .values(
                status=new_task_status,
                version=ApprovalTask.version + 1,
                handled_by=user.id,
                handled_by_name=user.displayName,
                handled_at=current_time,
                comment=cleaned_note,
            )
            .returning(ApprovalTask.id)
        )
        if updated_id is None:
            current_task = conn.get(ApprovalTask, task_id)
            if current_task is None:
                raise Problem(404, "TASK_NOT_FOUND", "审批任务不存在")
            if current_task.status == "EXPIRED" or (
                current_task.status == "PENDING" and current_time >= _utc(current_task.deadline_at)
            ):
                raise Problem(409, "TASK_EXPIRED", "审批任务已超时")
            raise Problem(409, "TASK_ALREADY_HANDLED", "该任务已被其他审批人处理")

        task = conn.get(ApprovalTask, task_id)
        application = conn.scalar(
            select(Application)
            .where(Application.application_id == task.application_id)
            .with_for_update()
        )
        application.version = (application.version or 1) + 1
        application.updated_at = current_time
        code_label = application.code or str(application.application_id)

        if decision == "approve" and task.level == "DEPT":
            application.status = "PENDING_VENUE"
            tasks.open_task(conn, application, "VENUE", current_time)
            tasks.add_event(
                conn,
                application,
                "APPROVAL_APPROVED",
                user.id,
                user.displayName,
                {"level": "DEPT", "comment": cleaned_note},
                current_time,
            )
            tasks.enqueue_audit(
                conn,
                application,
                "m2.approval.approve",
                actor_payload,
                "SUCCESS",
                {"level": "DEPT", "comment": cleaned_note},
                current_time,
            )
            tasks.enqueue_notification(
                conn,
                application,
                application.applicant_id,
                "M2_TASK_ASSIGNED",
                "已通过院系审批",
                f"您的教室申请 {code_label} 已通过院系审批，正在等待场地审批。",
                current_time,
            )
            for recipient_id in venue_recipients:
                tasks.enqueue_notification(
                    conn,
                    application,
                    recipient_id,
                    "M2_TASK_ASSIGNED",
                    "有新的审批待办",
                    f"申请 {code_label} 已通过院系审批，请及时进行场地审批。",
                    current_time,
                )
        elif decision == "approve" and task.level == "VENUE":
            application.status = "APPROVED"
            tasks.add_event(
                conn,
                application,
                "APPROVAL_APPROVED",
                user.id,
                user.displayName,
                {"level": "VENUE", "comment": cleaned_note},
                current_time,
            )
            tasks.enqueue_audit(
                conn,
                application,
                "m2.approval.approve",
                actor_payload,
                "SUCCESS",
                {"level": "VENUE", "comment": cleaned_note},
                current_time,
            )
            tasks.enqueue_notification(
                conn,
                application,
                application.applicant_id,
                "M2_APPROVED",
                "申请已批准",
                f"您的教室申请 {code_label} 已通过场地审批。",
                current_time,
            )
        else:
            application.status = "REJECTED"
            tasks.close_open_tasks(conn, application.application_id, "CLOSED", current_time)
            tasks.enqueue_release(conn, application, current_time)
            tasks.add_event(
                conn,
                application,
                "APPROVAL_REJECTED",
                user.id,
                user.displayName,
                {"level": task.level, "reason": cleaned_note},
                current_time,
            )
            tasks.enqueue_audit(
                conn,
                application,
                "m2.approval.reject",
                actor_payload,
                "SUCCESS",
                {"level": task.level, "reason": cleaned_note},
                current_time,
            )
            tasks.enqueue_notification(
                conn,
                application,
                application.applicant_id,
                "M2_REJECTED",
                "申请被驳回",
                f"您的教室申请 {code_label} 已被驳回：{cleaned_note}",
                current_time,
            )

        result = serialize_task(task, application)
        uow.commit()
        return result


def expire_due_tasks(now: datetime | None = None, *, session_factory: sessionmaker[Session] | None = None) -> int:
    """Process pending tasks due at or before now. Safe for concurrent workers."""
    current_time = _utc(now or utcnow())
    factory = session_factory or get_session_factory()
    expired_count = 0

    with M2UnitOfWork(factory) as uow:
        conn = uow.session
        due_tasks = conn.scalars(
            select(ApprovalTask)
            .where(
                ApprovalTask.status == "PENDING",
                ApprovalTask.deadline_at <= current_time,
            )
            .order_by(ApprovalTask.deadline_at.asc(), ApprovalTask.id.asc())
            .with_for_update(skip_locked=True)
        ).all()

        for task in due_tasks:
            updated_id = conn.scalar(
                update(ApprovalTask)
                .where(
                    ApprovalTask.id == task.id,
                    ApprovalTask.status == "PENDING",
                    ApprovalTask.version == task.version,
                    ApprovalTask.deadline_at <= current_time,
                )
                .values(
                    status="EXPIRED",
                    version=ApprovalTask.version + 1,
                    handled_at=current_time,
                )
                .returning(ApprovalTask.id)
            )
            if updated_id is None:
                continue

            application = conn.scalar(
                select(Application)
                .where(Application.application_id == task.application_id)
                .with_for_update()
            )
            if application is None:
                continue
            application.status = "EXPIRED"
            application.version = (application.version or 1) + 1
            application.updated_at = current_time
            code_label = application.code or str(application.application_id)

            tasks.enqueue_release(conn, application, current_time)
            tasks.add_event(
                conn,
                application,
                "APPLICATION_EXPIRED",
                "system:m2-worker",
                "系统超时撤销",
                {"level": task.level},
                current_time,
            )
            tasks.enqueue_notification(
                conn,
                application,
                application.applicant_id,
                "M2_EXPIRED",
                "申请因超时已撤销",
                f"您的教室申请 {code_label} 因审批超时已自动撤销。",
                current_time,
            )
            tasks.enqueue_audit(
                conn,
                application,
                "m2.application.expire",
                {"type": "SYSTEM", "id": "system:m2-worker", "displayName": "系统超时撤销"},
                "SUCCESS",
                {"level": task.level},
                current_time,
            )
            expired_count += 1

        uow.commit()

    return expired_count
