"""D-04 append-only operation audit service and shared validation (M2-B)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from typing import Any, Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from services.platform import Problem, utc_text

MAX_DETAIL_BYTES = 4096
MAX_QUERY_RANGE_DAYS = 90
VALID_SOURCE_SYSTEMS = {"D", "M1", "M2", "M3"}
VALID_ACTOR_TYPES = {"USER", "SYSTEM", "SERVICE"}
VALID_RESULTS = {"SUCCESS", "FAILURE"}


def _non_empty(value: str, field_name: str, max_len: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    trimmed = value.strip()
    if not trimmed or len(trimmed) > max_len:
        raise ValueError(f"{field_name} length must be 1..{max_len}")
    return trimmed


def _optional_text(value: str | None, field_name: str, max_len: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    trimmed = value.strip()
    if not trimmed:
        return None
    if len(trimmed) > max_len:
        raise ValueError(f"{field_name} length must be <= {max_len}")
    return trimmed


def parse_utc_datetime(value: datetime | str, field_name: str) -> datetime:
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            raise Problem(422, "INVALID_REQUEST", f"Invalid field: {field_name}")
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(raw)
        except ValueError as exc:
            raise Problem(422, "INVALID_REQUEST", f"Invalid datetime: {field_name}") from exc
    elif isinstance(value, datetime):
        parsed = value
    else:
        raise Problem(422, "INVALID_REQUEST", f"Invalid datetime: {field_name}")
    if parsed.tzinfo is None:
        raise Problem(422, "INVALID_REQUEST", f"Timezone-aware datetime required: {field_name}")
    return parsed.astimezone(timezone.utc)


class AuditActorIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["USER", "SYSTEM", "SERVICE"]
    id: str = Field(min_length=1, max_length=128)
    displayName: str | None = Field(default=None, max_length=128)

    @field_validator("id")
    @classmethod
    def check_id(cls, value: str) -> str:
        return _non_empty(value, "actor.id", 128)

    @field_validator("displayName")
    @classmethod
    def check_display_name(cls, value: str | None) -> str | None:
        return _optional_text(value, "actor.displayName", 128)


class AuditTargetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str = Field(min_length=1, max_length=64)
    id: str = Field(min_length=1, max_length=128)
    code: str | None = Field(default=None, max_length=64)

    @field_validator("type")
    @classmethod
    def check_type(cls, value: str) -> str:
        return _non_empty(value, "target.type", 64)

    @field_validator("id")
    @classmethod
    def check_id(cls, value: str) -> str:
        return _non_empty(value, "target.id", 128)

    @field_validator("code")
    @classmethod
    def check_code(cls, value: str | None) -> str | None:
        return _optional_text(value, "target.code", 64)


class AuditEventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    eventId: str = Field(min_length=1, max_length=128)
    occurredAt: datetime
    sourceSystem: Literal["D", "M1", "M2", "M3"]
    actor: AuditActorIn
    action: str = Field(min_length=1, max_length=128)
    target: AuditTargetIn
    result: Literal["SUCCESS", "FAILURE"]
    detail: dict[str, Any] = Field(default_factory=dict)
    traceId: str | None = Field(default=None, max_length=128)

    @field_validator("eventId")
    @classmethod
    def check_event_id(cls, value: str) -> str:
        return _non_empty(value, "eventId", 128)

    @field_validator("occurredAt")
    @classmethod
    def check_occurred_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("occurredAt must include timezone")
        return value.astimezone(timezone.utc)

    @field_validator("action")
    @classmethod
    def check_action(cls, value: str) -> str:
        return _non_empty(value, "action", 128)

    @field_validator("traceId")
    @classmethod
    def check_trace_id(cls, value: str | None) -> str | None:
        return _optional_text(value, "traceId", 128)


def validate_event(
    event: AuditEventCreate | dict[str, Any],
    *,
    expected_source: str | None = None,
) -> AuditEventCreate:
    if isinstance(event, AuditEventCreate):
        parsed = event
    elif isinstance(event, dict):
        try:
            parsed = AuditEventCreate.model_validate(event)
        except ValidationError as exc:
            fields = ", ".join(".".join(str(p) for p in err["loc"]) for err in exc.errors())
            raise Problem(422, "INVALID_REQUEST", f"Invalid fields: {fields}") from exc
    else:
        raise Problem(422, "INVALID_REQUEST", "Audit event must be an object")

    if expected_source is not None and parsed.sourceSystem != expected_source:
        raise Problem(
            403,
            "SOURCE_SYSTEM_MISMATCH",
            f"服务调用方 {expected_source} 不能写入来源为 {parsed.sourceSystem} 的审计事件",
        )

    try:
        serialized = json.dumps(parsed.detail, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise Problem(422, "INVALID_REQUEST", "Audit detail must be JSON-serializable") from exc
    if len(serialized) > MAX_DETAIL_BYTES:
        raise Problem(422, "AUDIT_DETAIL_TOO_LARGE", "审计详情超过 4 KB 上限")
    return parsed


def _canonical_tuple(parsed: AuditEventCreate) -> tuple[Any, ...]:
    return (
        parsed.occurredAt.astimezone(timezone.utc),
        parsed.sourceSystem,
        parsed.actor.type,
        parsed.actor.id,
        parsed.actor.displayName,
        parsed.action,
        parsed.target.type,
        parsed.target.id,
        parsed.target.code,
        parsed.result,
        parsed.detail,
        parsed.traceId,
    )


def _row_canonical_tuple(row: dict[str, Any]) -> tuple[Any, ...]:
    occurred = row["occurred_at"]
    if isinstance(occurred, datetime):
        occurred = occurred.astimezone(timezone.utc)
    return (
        occurred,
        row["source_system"],
        row["actor_type"],
        row["actor_id"],
        row["actor_display_name"],
        row["action"],
        row["target_type"],
        row["target_id"],
        row["target_code"],
        row["result"],
        row["detail"] if row["detail"] is not None else {},
        row["trace_id"],
    )


def serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "eventId": row["event_id"],
        "occurredAt": utc_text(row["occurred_at"]),
        "sourceSystem": row["source_system"],
        "actor": {
            "type": row["actor_type"],
            "id": row["actor_id"],
            "displayName": row["actor_display_name"],
        },
        "action": row["action"],
        "target": {
            "type": row["target_type"],
            "id": row["target_id"],
            "code": row["target_code"],
        },
        "result": row["result"],
        "detail": row["detail"] if row["detail"] is not None else {},
        "traceId": row["trace_id"],
        "receivedAt": utc_text(row["received_at"]),
    }


def record_with_status(
    conn,
    event: AuditEventCreate | dict[str, Any],
    *,
    expected_source: str | None = None,
) -> tuple[dict[str, str], bool]:
    """Insert an audit event in the caller's transaction.

    Returns (ack_payload, created). Raises Problem(409, "AUDIT_EVENT_CONFLICT", ...)
    if the same eventId already exists with different content.
    """
    parsed = validate_event(event, expected_source=expected_source)
    inserted = conn.execute(
        """
        INSERT INTO audit_events (
            event_id, occurred_at, source_system,
            actor_type, actor_id, actor_display_name,
            action, target_type, target_id, target_code,
            result, detail, trace_id
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (event_id) DO NOTHING
        RETURNING event_id
        """,
        (
            parsed.eventId,
            parsed.occurredAt,
            parsed.sourceSystem,
            parsed.actor.type,
            parsed.actor.id,
            parsed.actor.displayName,
            parsed.action,
            parsed.target.type,
            parsed.target.id,
            parsed.target.code,
            parsed.result,
            Jsonb(parsed.detail),
            parsed.traceId,
        ),
    ).fetchone()
    if inserted is not None:
        return {"eventId": parsed.eventId, "status": "accepted"}, True

    existing = conn.execute(
        """
        SELECT event_id, occurred_at, source_system,
               actor_type, actor_id, actor_display_name,
               action, target_type, target_id, target_code,
               result, detail, trace_id
        FROM audit_events
        WHERE event_id = %s
        """,
        (parsed.eventId,),
    ).fetchone()
    if existing is None or _row_canonical_tuple(existing) != _canonical_tuple(parsed):
        raise Problem(409, "AUDIT_EVENT_CONFLICT", "同一 eventId 已存在且内容不一致")
    return {"eventId": parsed.eventId, "status": "accepted"}, False


def record(conn, event: AuditEventCreate | dict[str, Any]) -> dict[str, str]:
    """In-process helper for D subdomains (D-01/D-02) to record audit in the same DB transaction."""
    ack, _ = record_with_status(conn, event)
    return ack


def query_events(
    conn,
    *,
    source_system: str | None = None,
    action: str | None = None,
    actor_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    result: str | None = None,
    from_at: str | None = None,
    to_at: str | None = None,
    offset: int = 0,
    limit: int = 20,
) -> dict[str, Any]:
    if offset < 0 or not (1 <= limit <= 100):
        raise Problem(422, "INVALID_REQUEST", "offset 必须 >= 0 且 limit 在 1..100 之间")

    conditions: list[str] = []
    params: list[Any] = []

    if source_system:
        if source_system not in VALID_SOURCE_SYSTEMS:
            raise Problem(422, "INVALID_REQUEST", "Invalid sourceSystem")
        conditions.append("source_system = %s")
        params.append(source_system)
    if action:
        conditions.append("action = %s")
        params.append(action.strip())
    if actor_id:
        conditions.append("actor_id = %s")
        params.append(actor_id.strip())
    if target_type:
        conditions.append("target_type = %s")
        params.append(target_type.strip())
    if target_id:
        conditions.append("target_id = %s")
        params.append(target_id.strip())
    if result:
        if result not in VALID_RESULTS:
            raise Problem(422, "INVALID_REQUEST", "Invalid result")
        conditions.append("result = %s")
        params.append(result)

    parsed_from = parse_utc_datetime(from_at, "from") if from_at else None
    parsed_to = parse_utc_datetime(to_at, "to") if to_at else None
    if parsed_from and parsed_to:
        if parsed_from > parsed_to:
            raise Problem(422, "INVALID_TIME_RANGE", "开始时间不能晚于结束时间")
        if parsed_to - parsed_from > timedelta(days=MAX_QUERY_RANGE_DAYS):
            raise Problem(422, "TIME_RANGE_TOO_LARGE", "单次查询时间范围不能超过 90 天")
    if parsed_from:
        conditions.append("occurred_at >= %s")
        params.append(parsed_from)
    if parsed_to:
        conditions.append("occurred_at <= %s")
        params.append(parsed_to)

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    total_row = conn.execute(f"SELECT count(*) AS total FROM audit_events {where_clause}", params).fetchone()
    total = int(total_row["total"]) if total_row else 0
    rows = conn.execute(
        f"""
        SELECT event_id, occurred_at, source_system,
               actor_type, actor_id, actor_display_name,
               action, target_type, target_id, target_code,
               result, detail, trace_id, received_at
        FROM audit_events
        {where_clause}
        ORDER BY occurred_at DESC, received_at DESC, event_id DESC
        OFFSET %s LIMIT %s
        """,
        [*params, offset, limit],
    ).fetchall()
    return {
        "items": [serialize_row(row) for row in rows],
        "total": total,
        "offset": offset,
        "limit": limit,
    }


def get_event(conn, event_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT event_id, occurred_at, source_system,
               actor_type, actor_id, actor_display_name,
               action, target_type, target_id, target_code,
               result, detail, trace_id, received_at
        FROM audit_events
        WHERE event_id = %s
        """,
        (event_id,),
    ).fetchone()
    return serialize_row(row) if row else None
