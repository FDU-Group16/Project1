"""Approval routes owned by M2-B (/api/m2/v1/approval-*)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel, ConfigDict, Field

from services.m2 import approvals
from services.m2.clients import Clients, User
from services.platform import Problem

router = APIRouter()


class ApproveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    comment: str | None = Field(default=None, max_length=500)


class RejectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    reason: str = Field(min_length=5, max_length=500)


def _with_identity(authorization: str | None) -> tuple[Clients, User]:
    clients = approvals.create_clients()
    try:
        user = clients.identity(authorization)
    except Exception:
        clients.close()
        raise
    return clients, user


def _parse_task_id(raw_id: str) -> UUID:
    try:
        return UUID(raw_id)
    except ValueError as exc:
        raise Problem(404, "TASK_NOT_FOUND", "审批任务不存在") from exc


@router.get("/approval-tasks")
def get_approval_tasks(
    status: str = Query(default="PENDING"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    authorization: str | None = Header(default=None),
):
    clients, user = _with_identity(authorization)
    try:
        return approvals.list_tasks(
            approvals.get_session_factory(),
            user,
            status=status,
            offset=offset,
            limit=limit,
        )
    finally:
        clients.close()


@router.get("/approval-tasks/{task_id}")
def get_approval_task(
    task_id: str,
    authorization: str | None = Header(default=None),
):
    clients, user = _with_identity(authorization)
    try:
        return approvals.get_task(approvals.get_session_factory(), user, _parse_task_id(task_id))
    finally:
        clients.close()


@router.post("/approval-tasks/{task_id}/approve")
def approve_task(
    task_id: str,
    body: ApproveBody,
    authorization: str | None = Header(default=None),
):
    clients, user = _with_identity(authorization)
    try:
        return approvals.decide_task(
            approvals.get_session_factory(),
            clients,
            user,
            _parse_task_id(task_id),
            decision="approve",
            version=body.version,
            note=body.comment,
        )
    finally:
        clients.close()


@router.post("/approval-tasks/{task_id}/reject")
def reject_task(
    task_id: str,
    body: RejectBody,
    authorization: str | None = Header(default=None),
):
    clients, user = _with_identity(authorization)
    try:
        return approvals.decide_task(
            approvals.get_session_factory(),
            clients,
            user,
            _parse_task_id(task_id),
            decision="reject",
            version=body.version,
            note=body.reason,
        )
    finally:
        clients.close()


@router.get("/approval-records")
def get_approval_records(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    authorization: str | None = Header(default=None),
):
    clients, user = _with_identity(authorization)
    try:
        return approvals.list_records(
            approvals.get_session_factory(),
            user,
            offset=offset,
            limit=limit,
        )
    finally:
        clients.close()
