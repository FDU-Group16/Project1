"""Application admission, owner queries and actions using short transactions."""
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import case, func, select, text

from services.platform import Problem, utc_text, utcnow
from services.m2 import tasks
from services.m2.models import Application, ApplicationEvent, ApprovalTask, Outbox, SubmissionKey

PENDING = ("SUBMITTING", "PENDING_DEPT", "PENDING_VENUE")
FAILED = ("CONFLICT", "SUBMIT_FAILED", "WITHDRAWN", "REJECTED", "EXPIRED", "CANCELLED")
SHANGHAI = ZoneInfo("Asia/Shanghai")


class ApplicationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    roomId: str = Field(strict=True, min_length=1, max_length=128)
    title: str = Field(strict=True, min_length=1, max_length=50)
    activityType: Literal["LECTURE", "MEETING", "CLASS", "STUDENT_ACTIVITY", "OTHER"]
    attendeeCount: int = Field(strict=True, gt=0)
    description: str = Field(strict=True, default="", max_length=500)
    startsAt: datetime
    endsAt: datetime

    @field_validator("startsAt", "endsAt", mode="before")
    @classmethod
    def utc_hour(cls, value):
        if not isinstance(value, str) or not value.endswith("Z"):
            raise ValueError("RFC3339 UTC Z required")
        return value


class WithdrawInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version: int = Field(strict=True, gt=0)
    reason: str = Field(default="", max_length=200)


def require(user, permission):
    if permission not in user.permissions:
        raise Problem(403, "PERMISSION_DENIED", "当前身份没有此操作权限")


def can_retry(user):
    return bool({"approval:venue", "config:manage"}.intersection(user.permissions))


def eligible(room, user):
    return room.active and not room.retired and room.roomReservable and room.departmentId in (None, user.departmentId)


def is_open(room, start, end):
    local = start.astimezone(SHANGHAI)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return (local.weekday() in room.weekdays and start >= midnight + timedelta(hours=room.openHour)
            and end <= midnight + timedelta(hours=room.closeHour))


def validate(data, room, user, now):
    if not room.active or room.retired or not room.roomReservable:
        raise Problem(422, "ROOM_NOT_APPLICABLE", "该教室未开放整室申请")
    if not eligible(room, user):
        raise Problem(403, "ROOM_FORBIDDEN", "该教室不对您的院系开放")
    start, end = data.startsAt, data.endsAt
    if any(t.minute or t.second or t.microsecond for t in (start, end)) or not timedelta(hours=1) <= end-start <= timedelta(hours=12):
        raise Problem(422, "INVALID_TIME_SLOT", "请选择 1 至 12 小时的整点时段")
    if start < now + timedelta(hours=24):
        raise Problem(422, "LEAD_TIME_TOO_SHORT", "需至少提前 24 小时申请")
    if start > now + timedelta(days=30):
        raise Problem(422, "TOO_FAR_IN_ADVANCE", "最多提前 30 天申请")
    if not is_open(room, start, end):
        raise Problem(422, "OUTSIDE_OPENING_HOURS", "该时段超出教室开放时间")
    if data.attendeeCount > room.capacity:
        raise Problem(422, "VALIDATION_FAILED", "attendeeCount 超过教室容量")


def timeline_entry(event):
    label = event.type
    if label in {"APPROVAL_APPROVED", "APPROVAL_REJECTED", "APPLICATION_EXPIRED"}:
        level = {"DEPT": "院系审批", "VENUE": "场地审批"}.get(event.detail.get("level"), "审批")
        outcome = {"APPROVAL_APPROVED": "通过", "APPROVAL_REJECTED": "驳回",
                   "APPLICATION_EXPIRED": "超时撤销"}[event.type]
        label = level + outcome
    return dict(label=label, occurredAt=utc_text(event.created_at), actorName=event.actor_name,
                message=event.detail.get("reason") or event.detail.get("comment") or "")


def lock(conn, key):
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key})


def view(app, now, *, deadline=None, actions=()):
    status = "FINISHED" if app.status == "APPROVED" and now >= app.end_at else app.status
    return dict(id=str(app.application_id), number=app.code, roomId=app.room_id, roomName=app.room_name,
                startsAt=utc_text(app.start_at), endsAt=utc_text(app.end_at), attendeeCount=app.attendee_count,
                activityType=app.activity_type, title=app.title, description=app.description, status=status,
                version=app.version, deadline=utc_text(deadline) if deadline else None, m1Sync=app.m1_sync_state,
                createdAt=utc_text(app.created_at), updatedAt=utc_text(app.updated_at), allowedActions=list(actions))


def submit_response(app, now, *, count=None):
    if app.status == "CONFLICT":
        amount = f" {count} 个" if count is not None else ""
        code = "ROOM_HAS_PERSONAL_RESERVATIONS"
        return 409, dict(type="about:blank", title=code, status=409, code=code,
                         detail=f"该时段已有{amount}个人座位预约，无法整室申请，请选择 7 天以后或其他时段")
    if app.status == "SUBMIT_FAILED":
        return 502, dict(type="about:blank", title="UPSTREAM_REJECTED", status=502,
                         code="UPSTREAM_REJECTED", detail="预占请求失败，请联系管理员")
    if app.status == "SUBMITTING":
        return 202, view(app, now)
    return 201, view(app, now, deadline=tasks.deadline_for(app.updated_at, app.start_at), actions=("withdraw",))


class Applications:
    def __init__(self, factory, clients, clock=utcnow):
        self.factory, self.clients, self.clock = factory, clients, clock

    def replay(self, conn, user, key, digest):
        entry = conn.get(SubmissionKey, (user.id, key), with_for_update=True)
        if entry is None:
            return None
        if entry.digest != digest:
            raise Problem(409, "IDEMPOTENCY_KEY_REUSED", "请求键已用于其他申请内容")
        if entry.response_status is not None:
            return entry.response_status, entry.response_body
        entry.response_status, entry.response_body = submit_response(conn.get(Application, entry.application_id), self.clock())
        return entry.response_status, entry.response_body

    def submit(self, user, data, key):
        require(user, "application:create")
        digest = sha256(data.model_dump_json().encode()).hexdigest()
        with self.factory.begin() as conn:
            replay = self.replay(conn, user, key, digest)
            if replay:
                return replay
        room = self.clients.room(data.roomId)
        validate(data, room, user, self.clock())
        if not user.departmentId:
            raise Problem(422, "NO_APPROVER_AVAILABLE", "当前没有可处理该申请的审批人，请联系管理员")
        pools = {level: [uid for uid in self.clients.approvers(permission, dept) if uid != user.id]
                 for level, permission, dept in (("dept", "approval:dept", user.departmentId),
                                                  ("venue", "approval:venue", None))}
        if not all(pools.values()):
            raise Problem(422, "NO_APPROVER_AVAILABLE", "当前没有可处理该申请的审批人，请联系管理员")
        with self.factory.begin() as conn:
            lock(conn, "user:" + user.id)
            replay = self.replay(conn, user, key, digest)
            if replay:
                return replay
            lock(conn, "room:" + room.id)
            now = self.clock()
            validate(data, room, user, now)
            pending = conn.scalar(select(func.count()).select_from(Application).where(
                Application.applicant_id == user.id, Application.status.in_(PENDING)))
            if pending >= 5:
                raise Problem(409, "TOO_MANY_PENDING", "您已有 5 个审批中的申请")
            overlap = conn.scalar(select(Application.application_id).where(
                Application.room_id == room.id, Application.status.in_((*PENDING, "APPROVED")),
                Application.start_at < data.endsAt, Application.end_at > data.startsAt).limit(1))
            if overlap:
                raise Problem(409, "ROOM_ALREADY_REQUESTED", "该时段已有其他整室申请")
            app = Application(application_id=uuid4(), applicant_id=user.id, applicant_department_id=user.departmentId,
                              room_id=room.id, room_name=room.name, start_at=data.startsAt, end_at=data.endsAt,
                              attendee_count=data.attendeeCount, title=data.title, purpose=data.title,
                              description=data.description, activity_type=data.activityType, code=tasks.next_code(conn, now),
                              status="SUBMITTING", version=1, updated_at=now, created_at=now,
                              workflow_snapshot=pools | {"applicantName": user.displayName})
            conn.add(app)
            conn.flush()
            conn.add(SubmissionKey(application_id=app.application_id, user_id=user.id, key=key, digest=digest))
            tasks.add_event(conn, app, "提交申请", user.id, user.displayName, {}, now)
            tasks.enqueue_block(conn, app, "ACTIVE", now)
        from services.m2.delivery import dispatch_one
        dispatch_one(self, app_id=app.application_id, active=True)
        with self.factory.begin() as conn:
            entry = conn.get(SubmissionKey, (user.id, key), with_for_update=True)
            if entry.response_status is None:
                entry.response_status, entry.response_body = submit_response(conn.get(Application, app.application_id), self.clock())
            return entry.response_status, entry.response_body

    def mine(self, user, status, offset, limit):
        now = self.clock()
        filters = [Application.applicant_id == user.id, Application.status.is_not(None)]
        if status == "PENDING":
            filters.append(Application.status.in_(PENDING))
        elif status == "FAILED":
            filters.append(Application.status.in_(FAILED))
        elif status in ("APPROVED", "FINISHED"):
            filters.extend((Application.status == "APPROVED", Application.end_at > now if status == "APPROVED" else Application.end_at <= now))
        elif status:
            if status not in (*PENDING, *FAILED):
                raise Problem(422, "VALIDATION_FAILED", "未知申请状态")
            filters.append(Application.status == status)
        with self.factory.begin() as conn:
            # Both count and page refer to the same committed state.
            conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
            total = conn.scalar(select(func.count()).select_from(Application).where(*filters))
            rows = conn.scalars(select(Application).where(*filters).order_by(
                Application.created_at.desc(), Application.application_id.desc()).offset(offset).limit(limit))
            return dict(items=[view(a, now) for a in rows], total=total, offset=offset, limit=limit)

    def detail(self, user, uid):
        with self.factory.begin() as conn:
            conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
            app = conn.get(Application, uid)
            if not app or not app.status or app.applicant_id != user.id:
                raise Problem(404, "NOT_FOUND", "申请不存在")
            actions = ["withdraw"] if app.status in PENDING[1:] else []
            if app.m1_sync_state == "RELEASE_FAILED" and can_retry(user):
                actions.append("retry-sync")
            deadline = conn.scalar(select(ApprovalTask.deadline_at).where(
                ApprovalTask.application_id == uid, ApprovalTask.status == "PENDING"))
            result = view(app, self.clock(), deadline=deadline, actions=actions)
            events = conn.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id == uid)
                                  .order_by(ApplicationEvent.created_at, case(
                                      {"提交申请": 0, "教室已预占": 1, "教室预占失败": 1, "撤回申请": 3,
                                       "座位已释放": 4, "座位释放失败": 4}, value=ApplicationEvent.type, else_=2),
                                      ApplicationEvent.id))
            result["timeline"] = [timeline_entry(event) for event in events]
            return result

    def withdraw(self, user, uid, data):
        with self.factory.begin() as conn:
            # Approval decisions and expiry also lock the pending task before its application.
            pending_task = conn.scalar(select(ApprovalTask.id).where(
                ApprovalTask.application_id == uid, ApprovalTask.status == "PENDING"
            ).with_for_update())
            app = conn.get(Application, uid, with_for_update=True)
            if not app or not app.status:
                raise Problem(404, "NOT_FOUND", "申请不存在")
            if app.applicant_id != user.id:
                raise Problem(403, "PERMISSION_DENIED", "仅申请人可撤回")
            if pending_task is None or app.version != data.version or app.status not in PENDING[1:]:
                raise Problem(409, "NOT_WITHDRAWABLE", "当前申请状态已变化，无法撤回")
            now = self.clock()
            app.version += 1
            app.status, app.updated_at = "WITHDRAWN", now
            tasks.close_open_tasks(conn, uid, "CLOSED", now)
            tasks.enqueue_release(conn, app, now)
            actor = dict(type="USER", id=user.id, displayName=user.displayName)
            detail = {"reason": data.reason}
            tasks.add_event(conn, app, "撤回申请", user.id, user.displayName, detail, now)
            tasks.enqueue_audit(conn, app, "m2.application.withdraw", actor, "SUCCESS", detail, now)
            return view(app, now)

    def retry(self, user, uid):
        if not can_retry(user):
            raise Problem(403, "PERMISSION_DENIED", "需要场地审批或配置管理权限")
        with self.factory.begin() as conn:
            app = conn.get(Application, uid, with_for_update=True)
            if not app or not app.status:
                raise Problem(404, "NOT_FOUND", "申请不存在")
            if app.m1_sync_state != "RELEASE_FAILED":
                raise Problem(409, "NOT_RETRYABLE", "当前无失败的释放请求")
            row = conn.scalars(select(Outbox).where(Outbox.application_id == uid, Outbox.kind == "M1_BLOCK",
                Outbox.status == "FAILED", Outbox.payload["revision"].as_integer() == 2).with_for_update()).one()
            now = self.clock()
            row.status, row.attempts, row.next_attempt_at = "PENDING", 0, now
            app.version += 1
            app.updated_at, app.m1_sync_state = now, "RELEASING"
            tasks.enqueue_audit(conn, app, "m2.sync.retry", dict(type="USER", id=user.id, displayName=user.displayName),
                                "SUCCESS", {"revision": 2}, now)
            return {"id": str(uid), "m1Sync": app.m1_sync_state}
