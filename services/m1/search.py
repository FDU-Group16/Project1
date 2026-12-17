"""M1-01/M1-02: permission-filtered availability from authoritative D data."""
import re
from typing import Literal

from fastapi import APIRouter, Depends
from services.platform import Problem, utc_text
from services.m1 import core, dependencies

router = APIRouter(prefix='/api/v1')


def natural_key(value: str):
    # Even indices are always text, odd indices are always decimal numbers.
    return tuple(int(part) if i % 2 else part.casefold()
                 for i, part in enumerate(re.split(r'(\d+)', value)))


def eligible_rooms(user, start, end, building, room_id):
    for room in dependencies.rooms():
        if room_id and room['id'] != room_id:
            continue
        if building and room.get('building') != building:
            continue
        try:
            core.validate_room(room, user, start, end)
        except Problem as exc:
            # validate_room checks department and active status before checking hours.
            if exc.code in ('ROOM_CLOSED', 'OUTSIDE_OPENING_HOURS'):
                if room_id:
                    hours = f"{room['openHour']:02d}:00–{room['closeHour']:02d}:00"
                    detail = f"该自习室开放时间为 {hours}"
                    if start.astimezone(core.LOCAL_TZ).weekday() not in room['weekdays']:
                        detail = "该自习室当天不开放，请调整日期"
                    raise Problem(422, 'OUTSIDE_OPENING_HOURS', detail) from None
                continue
            if exc.code in ('ROOM_FORBIDDEN', 'ROOM_UNAVAILABLE'):
                continue
            raise
        yield room


@router.get('/seats')
def search(startsAt: str, endsAt: str, hasSocket: bool | None = None,
           roomId: str | None = None, socket: Literal["ANY", "ANY_SOCKET", "FIXED", "RAIL"] | None = None,
           building: str | None = None, user=Depends(dependencies.identity)):
    dependencies.require(user, 'seat:reserve')
    requested_socket = socket or {None: "ANY", True: "ANY_SOCKET", False: "NONE"}[hasSocket]
    at = core.now()
    with core.DB.connection() as conn:
        settings = core.booking_settings(conn)
        start, end = core.interval(startsAt, endsAt, settings['maxReservationHours'],
                                   future=True, whole_hour=True, at=at, horizon=settings['bookingHorizonDays'])
        conflict = conn.execute(
            f"""SELECT id, room_name, seat_number, starts_at, ends_at FROM reservations
                WHERE user_id=%s AND starts_at < %s AND ends_at > %s AND {core.ACTIVE_SQL}
                ORDER BY starts_at, id LIMIT 1""", (user['id'], end, start, at),
        ).fetchone()
        if conflict:
            return {'items': [], 'userConflict': True, 'conflict': {
                'id': conflict['id'], 'roomName': conflict['room_name'], 'seatNumber': conflict['seat_number'],
                'startsAt': utc_text(conflict['starts_at']), 'endsAt': utc_text(conflict['ends_at']),
            }}

    # Keep the D network call outside any transaction and query occupancy in bulk.
    rooms = list(eligible_rooms(user, start, end, building, roomId))
    if not rooms:
        return {'items': [], 'userConflict': False}
    ids = [room['id'] for room in rooms]
    with core.DB.connection() as conn:
        blocked = {r['room_id'] for r in conn.execute(
            """SELECT room_id FROM room_blocks WHERE room_id = ANY(%s) AND status='ACTIVE'
               AND starts_at < %s AND (ends_at IS NULL OR ends_at > %s)""", (ids, end, start),
        )}
        occupied = {r['seat_id'] for r in conn.execute(
            f"""SELECT seat_id FROM reservations WHERE room_id = ANY(%s)
                AND starts_at < %s AND ends_at > %s AND {core.ACTIVE_SQL}""", (ids, end, start, at),
        )}

    available = []
    for room in rooms:
        if room['id'] in blocked:
            continue
        for seat in room['seats']:
            if not seat['active'] or seat['retired'] or seat['id'] in occupied:
                continue
            socket_type = seat.get('socketType') or ('FIXED' if seat['hasSocket'] else 'NONE')
            if not (requested_socket in ('ANY', socket_type) or
                    requested_socket == 'ANY_SOCKET' and socket_type != 'NONE'):
                continue
            available.append({
                'id': seat['id'], 'roomId': room['id'], 'roomName': room['name'],
                'number': seat['number'], 'socketType': socket_type, 'hasSocket': seat['hasSocket'],
                'departmentId': room['departmentId'], 'openHour': room['openHour'], 'closeHour': room['closeHour'],
                'building': room.get('building') or '', 'roomCode': room.get('code') or room['id'],
            })
    available.sort(key=lambda seat: (
        natural_key(seat['building']), natural_key(seat['roomCode']), natural_key(seat['number']), seat['id'],
    ))
    return {'items': available, 'userConflict': False}
