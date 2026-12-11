"""D-04 审计路由，归 M2-B 维护。"""

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from services.d.audit.service import get_event, query_events, record_with_status, validate_event
from services.d.dependencies import Identity, current_identity
from services.d.master_data import db
from services.platform import Problem, require_service_caller

router = APIRouter()


def _require_audit_read(identity: Identity) -> None:
    if "audit:read" not in identity.permissions:
        raise Problem(403, "PERMISSION_DENIED", "需要 audit:read 权限")


@router.post("/internal/v1/audit-events")
async def post_audit_event(request: Request):
    caller = require_service_caller(request, "D", ("M1", "M2", "M3"))
    try:
        payload = await request.json()
    except Exception as exc:
        raise Problem(422, "INVALID_REQUEST", "Request body must be valid JSON") from exc
    validated = validate_event(payload, expected_source=caller)
    with db.connection() as conn:
        ack, created = record_with_status(conn, validated, expected_source=caller)
    return JSONResponse(status_code=202 if created else 200, content=ack)


@router.get("/api/v1/audit-events")
def list_audit_events(
    sourceSystem: str | None = Query(default=None),
    action: str | None = Query(default=None),
    actorId: str | None = Query(default=None),
    targetType: str | None = Query(default=None),
    targetId: str | None = Query(default=None),
    result: str | None = Query(default=None),
    from_at: str | None = Query(default=None, alias="from"),
    to_at: str | None = Query(default=None, alias="to"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    identity: Identity = Depends(current_identity),
):
    _require_audit_read(identity)
    with db.connection() as conn:
        return query_events(
            conn,
            source_system=sourceSystem,
            action=action,
            actor_id=actorId,
            target_type=targetType,
            target_id=targetId,
            result=result,
            from_at=from_at,
            to_at=to_at,
            offset=offset,
            limit=limit,
        )


@router.get("/api/v1/audit-events/{event_id}")
def read_audit_event(
    event_id: str,
    identity: Identity = Depends(current_identity),
):
    _require_audit_read(identity)
    with db.connection() as conn:
        item = get_event(conn, event_id)
    if item is None:
        raise Problem(404, "AUDIT_EVENT_NOT_FOUND", "审计事件不存在")
    return item
