"""Room and seat master data. Each write is atomic inside D's schema."""

from uuid import uuid4

from fastapi import APIRouter, Depends, Query, Request
from psycopg import sql
from psycopg.errors import UniqueViolation

from services.d.audit import record
from services.d.dependencies import Identity, current_identity, require_admin
from services.d.models import Facility, RoomCreate, RoomPatch, RoomType, SeatCreate, SeatPatch
from services.platform import Database, Problem, require_service_caller, utcnow

router = APIRouter()
db = Database("d")

ROOM_COLUMNS = {
    "id": "id", "code": "code", "name": "name", "building": "building", "floor": "floor",
    "roomType": "room_type", "capacity": "capacity", "departmentId": "department_id",
    "openHour": "open_hour", "closeHour": "close_hour", "weekdays": "weekdays",
    "seatReservable": "seat_reservable", "roomReservable": "room_reservable",
    "facilities": "facilities", "active": "active", "retired": "retired",
}


def room_json(row: dict) -> dict:
    return {field: row[column] for field, column in ROOM_COLUMNS.items()}


def seat_json(row: dict) -> dict:
    return {"id": row["id"], "roomId": row["room_id"], "number": row["number"],
            "socketType": row["socket_type"], "hasSocket": row["socket_type"] != "NONE",
            "active": row["active"], "retired": row["retired"]}


def audit_change(conn, identity: Identity, resource: str, old: dict, new: dict):
    changed = {field: new[field] for field in new if new[field] != old.get(field)}
    if not changed:
        return
    action = "update"
    if not old:
        action = "create"
    elif changed.get("retired"):
        action = "retire"
    elif "active" in changed:
        action = "activate" if new["active"] else "deactivate"
    record(conn, {
        "eventId": str(uuid4()),
        "occurredAt": utcnow(),
        "sourceSystem": "D",
        "actor": {"type": "USER", "id": identity.id},
        "action": f"d.{resource}.{action}",
        "target": {"type": resource, "id": new["id"]},
        "result": "SUCCESS",
        "detail": {
            "old": {field: old.get(field) for field in changed},
            "new": changed,
        },
    })


def check_department(conn, department_id: str | None):
    if department_id is None:
        return
    if conn.execute("SELECT to_regclass('departments') AS name").fetchone()["name"] is None:
        raise Problem(503, "DEPENDENCY_UNAVAILABLE", "院系目录暂不可用")
    department = conn.execute(
        "SELECT code FROM departments WHERE code = upper(%s)", (department_id,)
    ).fetchone()
    if department is None:
        raise Problem(422, "INVALID_REQUEST", "院系不存在")


def get_room(conn, room_id: str, *, lock=False) -> dict:
    row = conn.execute("SELECT * FROM rooms WHERE id=%s" + (" FOR UPDATE" if lock else ""), (room_id,)).fetchone()
    if row is None:
        raise Problem(404, "ROOM_NOT_FOUND", "房间不存在")
    return row


def room_access_error(room: dict, identity: Identity) -> Problem | None:
    if identity.can_read_all:
        return None
    if not room["active"] or room["retired"]:
        return Problem(404, "ROOM_NOT_FOUND", "房间不存在")
    if "repair:report" in identity.permissions:
        return None
    can_book = (
        ("seat:reserve" in identity.permissions and room["seat_reservable"])
        or ("application:create" in identity.permissions and room["room_reservable"])
    )
    if not can_book:
        return Problem(404, "ROOM_NOT_FOUND", "房间不存在")
    department = room["department_id"]
    if department is not None and department.upper() != (identity.department_id or "").upper():
        return Problem(403, "ROOM_FORBIDDEN", "该自习室仅对本院系开放")
    return None


def check_room_access(room: dict, identity: Identity):
    error = room_access_error(room, identity)
    if error:
        raise error


def ensure_not_retired(row: dict, kind: str):
    if row["retired"]:
        code, detail = ("ROOM_RETIRED", "已注销的房间不可修改") if kind == "room" else (
            "RESOURCE_RETIRED", "已注销的座位不可修改")
        raise Problem(409, code, detail)


def locked_seat(conn, seat_id: str) -> tuple[dict, dict]:
    initial = conn.execute("SELECT room_id FROM seats WHERE id=%s", (seat_id,)).fetchone()
    if initial is None:
        raise Problem(404, "SEAT_NOT_FOUND", "座位不存在")
    # Seat writes follow the same parent-first lock order as room retirement.
    room = get_room(conn, initial["room_id"], lock=True)
    seat = conn.execute("SELECT * FROM seats WHERE id=%s FOR UPDATE", (seat_id,)).fetchone()
    return room, seat


@router.get("/api/v1/rooms")
def list_rooms(
    identity: Identity = Depends(current_identity),
    building: str | None = Query(default=None, min_length=1, max_length=30),
    roomType: RoomType | None = None,
    seatReservable: bool | None = None,
    roomReservable: bool | None = None,
    minCapacity: int | None = Query(default=None, ge=1, le=500),
    facility: Facility | None = None,
):
    comparisons = [
        ("building = %s", building),
        ("room_type = %s", roomType),
        ("seat_reservable = %s", seatReservable),
        ("room_reservable = %s", roomReservable),
        ("capacity >= %s", minCapacity),
        ("%s = ANY(facilities)", facility),
    ]
    constraints = [(condition, value) for condition, value in comparisons if value is not None]
    query = "SELECT * FROM rooms"
    if constraints:
        query += " WHERE " + " AND ".join(condition for condition, _ in constraints)
    with db.connection() as conn:
        rows = conn.execute(query + " ORDER BY building,code", [value for _, value in constraints]).fetchall()
        return {"items": [room_json(row) for row in rows if room_access_error(row, identity) is None]}


@router.post("/api/v1/rooms", status_code=201)
def create_room(body: RoomCreate, identity: Identity = Depends(current_identity)):
    require_admin(identity)
    fields = {"id": str(uuid4()), **body.model_dump()}
    columns = [sql.Identifier(ROOM_COLUMNS[field]) for field in fields]
    query = sql.SQL("INSERT INTO rooms ({}) VALUES ({}) RETURNING *").format(
        sql.SQL(", ").join(columns), sql.SQL(", ").join(sql.Placeholder() for _ in fields)
    )
    try:
        with db.connection() as conn:
            check_department(conn, body.departmentId)
            created = room_json(conn.execute(query, list(fields.values())).fetchone())
            audit_change(conn, identity, "room", {}, created)
            return created
    except UniqueViolation as exc:
        if exc.diag.constraint_name != "rooms_code_unique":
            raise
        raise Problem(409, "ROOM_CODE_TAKEN", "房间编码已存在") from exc


@router.get("/api/v1/rooms/{room_id}")
def read_room(room_id: str, identity: Identity = Depends(current_identity)):
    with db.connection() as conn:
        row = get_room(conn, room_id)
        check_room_access(row, identity)
        return room_json(row)


@router.patch("/api/v1/rooms/{room_id}")
def update_room(room_id: str, body: RoomPatch, identity: Identity = Depends(current_identity)):
    require_admin(identity)
    changes = body.model_dump(exclude_unset=True)
    with db.connection() as conn:
        row = get_room(conn, room_id, lock=True)
        ensure_not_retired(row, "room")
        if changes.get("openHour", row["open_hour"]) >= changes.get("closeHour", row["close_hour"]):
            raise Problem(422, "INVALID_OPENING_HOURS", "开放开始小时必须早于结束小时")
        if "departmentId" in changes and changes["departmentId"] != row["department_id"]:
            check_department(conn, changes["departmentId"])
        assignments = [sql.SQL("{} = %s").format(sql.Identifier(ROOM_COLUMNS[key])) for key in changes]
        query = sql.SQL("UPDATE rooms SET {} WHERE id=%s RETURNING *").format(sql.SQL(", ").join(assignments))
        updated = room_json(conn.execute(query, [*changes.values(), room_id]).fetchone())
        audit_change(conn, identity, "room", room_json(row), updated)
        return updated


@router.delete("/api/v1/rooms/{room_id}")
def retire_room(room_id: str, identity: Identity = Depends(current_identity)):
    require_admin(identity)
    with db.connection() as conn:
        row = get_room(conn, room_id, lock=True)
        if row["retired"]:
            return room_json(row)
        updated = room_json(conn.execute(
            "UPDATE rooms SET active=false,retired=true WHERE id=%s RETURNING *", (room_id,)
        ).fetchone())
        audit_change(conn, identity, "room", room_json(row), updated)
        previous_seats = {seat["id"]: seat_json(seat) for seat in conn.execute(
            "SELECT * FROM seats WHERE room_id=%s AND NOT retired", (room_id,)
        )}
        for seat in conn.execute(
            "UPDATE seats SET active=false,retired=true WHERE room_id=%s AND NOT retired RETURNING *", (room_id,)
        ):
            audit_change(conn, identity, "seat", previous_seats[seat["id"]], seat_json(seat))
        return updated


@router.get("/api/v1/rooms/{room_id}/seats")
def list_seats(room_id: str, identity: Identity = Depends(current_identity)):
    with db.connection() as conn:
        room = get_room(conn, room_id)
        check_room_access(room, identity)
        query = "SELECT * FROM seats WHERE room_id=%s"
        if not identity.can_read_all:
            department = room["department_id"]
            own_scope = department is None or department.upper() == (identity.department_id or "").upper()
            if "seat:reserve" not in identity.permissions or not room["seat_reservable"] or not own_scope:
                return {"items": []}
            query += " AND active AND NOT retired"
        rows = conn.execute(query + " ORDER BY number,id", (room_id,)).fetchall()
        return {"items": [seat_json(row) for row in rows]}


@router.post("/api/v1/rooms/{room_id}/seats", status_code=201)
def create_seat(room_id: str, body: SeatCreate, identity: Identity = Depends(current_identity)):
    require_admin(identity)
    try:
        with db.connection() as conn:
            room = get_room(conn, room_id, lock=True)
            ensure_not_retired(room, "room")
            row = conn.execute("""INSERT INTO seats(id,room_id,number,socket_type,active)
                VALUES (%s,%s,%s,%s,%s) RETURNING *""",
                (str(uuid4()), room_id, body.number, body.socketType, body.active)).fetchone()
            created = seat_json(row)
            audit_change(conn, identity, "seat", {}, created)
            return created
    except UniqueViolation as exc:
        raise Problem(409, "SEAT_NUMBER_TAKEN", "座位编号已存在") from exc


@router.patch("/api/v1/seats/{seat_id}")
def update_seat(seat_id: str, body: SeatPatch, identity: Identity = Depends(current_identity)):
    require_admin(identity)
    try:
        with db.connection() as conn:
            room, row = locked_seat(conn, seat_id)
            ensure_not_retired(room, "room")
            ensure_not_retired(row, "seat")
            previous = seat_json(row)
            fields = {**previous, **body.model_dump(exclude_unset=True)}
            row = conn.execute("UPDATE seats SET number=%s,socket_type=%s,active=%s WHERE id=%s RETURNING *",
                (fields["number"], fields["socketType"], fields["active"], seat_id)).fetchone()
            updated = seat_json(row)
            audit_change(conn, identity, "seat", previous, updated)
            return updated
    except UniqueViolation as exc:
        raise Problem(409, "SEAT_NUMBER_TAKEN", "座位编号已存在") from exc


@router.delete("/api/v1/seats/{seat_id}")
def retire_seat(seat_id: str, identity: Identity = Depends(current_identity)):
    require_admin(identity)
    with db.connection() as conn:
        _, row = locked_seat(conn, seat_id)
        if row["retired"]:
            return seat_json(row)
        updated = seat_json(conn.execute(
            "UPDATE seats SET active=false,retired=true WHERE id=%s RETURNING *", (seat_id,)
        ).fetchone())
        audit_change(conn, identity, "seat", seat_json(row), updated)
        return updated


def require_room_reader(request: Request):
    require_service_caller(request, "D", ("M1", "M2", "M3"))


@router.get("/internal/v1/rooms", dependencies=[Depends(require_room_reader)])
def internal_list_rooms():
    with db.connection() as conn:
        # One statement gives a consistent snapshot of room/seat state.
        rows = conn.execute("""SELECT r.*, COALESCE((SELECT jsonb_agg(to_jsonb(s) ORDER BY s.number,s.id)
            FROM seats s WHERE s.room_id=r.id), '[]'::jsonb) AS seats
            FROM rooms r ORDER BY r.building,r.code""").fetchall()
        return {"items": [{**room_json(row), "seats": [seat_json(s) for s in row["seats"]]} for row in rows]}


@router.get("/internal/v1/rooms/{room_id}", dependencies=[Depends(require_room_reader)])
def internal_read_room(room_id: str):
    with db.connection() as conn:
        row = conn.execute("""SELECT r.*, COALESCE((SELECT jsonb_agg(to_jsonb(s) ORDER BY s.number,s.id)
            FROM seats s WHERE s.room_id=r.id), '[]'::jsonb) AS seats FROM rooms r WHERE r.id=%s""", (room_id,)).fetchone()
        if row is None:
            raise Problem(404, "ROOM_NOT_FOUND", "房间不存在")
        return {**room_json(row), "seats": [seat_json(s) for s in row["seats"]]}
