"""Applicant HTTP entry points, mounted at /api/m2/v1."""
from datetime import datetime
from uuid import UUID
from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse
from services.platform import Problem
from services.m2.application_service import ApplicationInput, WithdrawInput, eligible, is_open, require

router = APIRouter()


def service(request: Request):
    instance = getattr(request.app.state, "applications", None)
    if instance is None:
        raise Problem(503, "DEPENDENCY_UNAVAILABLE", "M2 服务尚未配置")
    return instance


def identity(authorization: str | None = Header(default=None), apps=Depends(service)):
    return apps.clients.identity(authorization)


@router.get("/rooms")
def rooms(minCapacity: int = Query(1, ge=1), building: str | None = None, facility: str | None = None,
          startsAt: str | None = None, endsAt: str | None = None,
          authorization: str | None = Header(default=None), user=Depends(identity), apps=Depends(service)):
    require(user, "application:create")
    slot = None
    if startsAt is not None or endsAt is not None:
        try:
            if not all(value and value.endswith("Z") for value in (startsAt, endsAt)):
                raise ValueError()
            start, end = datetime.fromisoformat(startsAt), datetime.fromisoformat(endsAt)
            if end <= start or any(t.minute or t.second or t.microsecond for t in (start, end)):
                raise ValueError()
            slot = (start, end)
        except ValueError:
            raise Problem(422, "INVALID_TIME_SLOT", "请选择有效的开始和结束整点") from None
    return {"items":[r.model_dump() for r in apps.clients.rooms(authorization) if eligible(r, user)
                     and (slot is None or is_open(r, *slot)) and r.capacity >= minCapacity and (not building or r.building == building)
                     and (not facility or facility in r.facilities)]}


@router.post("/applications")
def submit(data: ApplicationInput, key: str = Header(alias="Idempotency-Key", min_length=1, max_length=200),
           user=Depends(identity), apps=Depends(service)):
    if not key.strip():
        raise Problem(422, "VALIDATION_FAILED", "请提供有效的 Idempotency-Key")
    status, body = apps.submit(user, data, key)
    return JSONResponse(body, status_code=status, media_type="application/problem+json" if status >= 400 else "application/json")


@router.get("/applications")
def my_applications(status: str = "", offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100),
                    user=Depends(identity), apps=Depends(service)):
    return apps.mine(user, status, offset, limit)


@router.get("/applications/{id}")
def detail(id: UUID, user=Depends(identity), apps=Depends(service)):
    return apps.detail(user, id)


@router.post("/applications/{id}/withdraw")
def withdraw(id: UUID, data: WithdrawInput, user=Depends(identity), apps=Depends(service)):
    return apps.withdraw(user, id, data)


@router.post("/applications/{id}/retry-sync", status_code=202)
def retry_sync(id: UUID, user=Depends(identity), apps=Depends(service)):
    return apps.retry(user, id)
