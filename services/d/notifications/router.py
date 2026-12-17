"""D-03 通知接口（需求 D-03-01、D-03-02），归 M3-B 维护。

- POST /internal/v1/notifications：M1、M2、M3 用服务令牌提交通知
- /api/v1/notifications…：用户读取、标记本人的站内信
"""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from services.d.dependencies import Identity, current_identity
from services.platform import Database, Problem, require_service_caller, utcnow

from . import store
from .catalog import CALLERS, CATEGORIES

router = APIRouter()
db = Database("d")


class NotificationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    eventId: str = Field(min_length=1, max_length=128)
    recipientId: str = Field(min_length=1, max_length=128)
    category: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=60)
    body: str = Field(min_length=1, max_length=500)
    link: str | None = Field(default=None, max_length=300)
    channels: list[Literal["IN_APP", "EMAIL"]] | None = Field(default=None, min_length=1, max_length=2)
    sourceSystem: Literal["M1", "M2", "M3"]
    sourceRef: str | None = Field(default=None, max_length=128)

    @field_validator("eventId", "recipientId", "title", "body")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value

    @field_validator("link")
    @classmethod
    def site_relative(cls, value: str | None) -> str | None:
        # D-03-01-R5：只允许站内相对路径，避免通知里出现外站链接。
        if value is not None and (not value.startswith("/") or value.startswith("//") or "\\" in value):
            raise ValueError("link must be a site-relative path")
        return value

    @field_validator("channels")
    @classmethod
    def unique_channels(cls, value):
        if value is not None and len(set(value)) != len(value):
            raise ValueError("channels must not repeat")
        return value


def service_caller(request: Request) -> str:
    """先校验服务令牌，再解析请求体，未授权的调用方拿不到字段校验信息。"""
    return require_service_caller(request, "D", CALLERS)


@router.post("/internal/v1/notifications")
def receive_notification(body: NotificationIn, caller: str = Depends(service_caller)):
    if body.sourceSystem != caller:
        raise Problem(403, "SOURCE_SYSTEM_MISMATCH", "sourceSystem 与服务令牌对应的调用方不一致")
    if body.category not in CATEGORIES:
        raise Problem(422, "NOTIFICATION_CATEGORY_UNKNOWN", "通知类别不在 D-03-05 目录中")
    with db.connection() as conn:
        status, content = store.accept(conn, body.model_dump(), utcnow())
    return JSONResponse(status_code=status, content=content)


@router.get("/api/v1/notifications")
def list_notifications(unreadOnly: bool = False, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100),
                       identity: Identity = Depends(current_identity)):
    with db.connection() as conn:
        return store.list_inbox(conn, identity.id, unreadOnly, offset, limit)


@router.get("/api/v1/notifications/unread-count")
def notifications_unread_count(identity: Identity = Depends(current_identity)):
    with db.connection() as conn:
        return {"count": store.unread_count(conn, identity.id)}


@router.post("/api/v1/notifications/read-all")
def read_all_notifications(identity: Identity = Depends(current_identity)):
    with db.connection() as conn:
        return {"updated": store.mark_all_read(conn, identity.id, utcnow())}


@router.post("/api/v1/notifications/{notification_id}/read")
def read_notification(notification_id: str, identity: Identity = Depends(current_identity)):
    with db.connection() as conn:
        return store.mark_read(conn, identity.id, notification_id, utcnow())
