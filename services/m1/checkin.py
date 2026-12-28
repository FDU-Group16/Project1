"""M1-07/08: daily per-room Web code and atomic owner-only check-in."""
import hashlib
import hmac
import os
from datetime import timedelta
from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from services.platform import Problem, utc_text
from services.m1 import core, dependencies

router = APIRouter(prefix='/api/v1')
CHECK_IN_MARGIN = timedelta(minutes=15)


class CheckIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    code: str = Field(min_length=1,max_length=64)


class RoomCheckIn(CheckIn):
    roomId: str = Field(min_length=1, max_length=128)


def daily_code(room_id, at):
    secret = os.getenv('M1_CHECKIN_SECRET','')
    if len(secret)<32:
        raise Problem(503,'CHECKIN_SECRET_NOT_CONFIGURED','Check-in secret must contain at least 32 characters.')
    day = at.astimezone(core.LOCAL_TZ).date().isoformat()
    digest = hmac.new(secret.encode(),f'{room_id}:{day}'.encode(),hashlib.sha256).hexdigest()
    # Ten hexadecimal characters are practical for display, with no small six-digit code space.
    return digest[:10].upper()


@router.get('/rooms/{room_id}/check-in-code')
def show_code(room_id: str, response: Response, user=Depends(dependencies.identity)):
    dependencies.require(user,'room:manage')
    room = dependencies.room(room_id)
    response.headers["Cache-Control"] = "no-store"
    at = core.now()
    local = at.astimezone(core.LOCAL_TZ)
    expiry = local.replace(hour=0,minute=0,second=0,microsecond=0)+timedelta(days=1)
    code = daily_code(room_id,at)
    with core.DB.connection() as conn:
        core.record(conn,'M1',room_id,room_id,'CHECKIN_CODE_VIEWED',{'actorId':user['id']},at)
    return {'roomId':room_id,'roomName':room['name'],'date':local.date().isoformat(),'code':code,'expiresAt':utc_text(expiry)}


@router.post('/reservations/{reservation_id}/check-in')
def check_in(reservation_id: str,body: CheckIn,user=Depends(dependencies.identity)):
    return _check_in(user, body.code, reservation_id=reservation_id)


def _candidate(conn, user, room_id, at, *, lock=False):
    row = conn.execute(
        """SELECT * FROM reservations WHERE user_id=%s AND room_id=%s
           AND status IN ('RESERVED','CHECKED_IN')
           AND starts_at <= %s AND starts_at > %s""" + (" FOR UPDATE" if lock else ""),
        (user['id'], room_id, at + CHECK_IN_MARGIN, at - CHECK_IN_MARGIN),
    ).fetchone()
    if row is None:
        raise Problem(404, 'NO_RESERVATION_TO_CHECK_IN', '您在该自习室当前没有可签到的预约')
    return row


@router.get('/check-in')
def check_in_candidate(response: Response, roomId: str = Query(min_length=1, max_length=128),
                       user=Depends(dependencies.identity)):
    dependencies.require(user, 'seat:reserve')
    response.headers['Cache-Control'] = 'no-store'
    with core.DB.connection() as conn:
        at = core.now()
        return core.reservation_json(_candidate(conn, user, roomId, at), at)


@router.post('/check-in')
def check_in_by_room(body: RoomCheckIn, user=Depends(dependencies.identity)):
    return _check_in(user, body.code, room_id=body.roomId)


def _check_in(user, code, *, reservation_id=None, room_id=None):
    dependencies.require(user, 'seat:reserve')
    with core.DB.connection() as conn:
        if reservation_id is not None:
            room_id = core.owned(conn, reservation_id, user)['room_id']
        core.lock(conn, 'room:' + room_id, 'user:' + user['id'])
        at = core.now()
        if reservation_id is None:
            # Resolve only the authenticated student's reservation after taking both locks.
            row = _candidate(conn, user, room_id, at, lock=True)
            reservation_id = row['id']
        else:
            row = core.owned(conn, reservation_id, user, True)
        start = row['starts_at']
        opens_at = start - CHECK_IN_MARGIN
        deadline = start + CHECK_IN_MARGIN
        if at < opens_at:
            local = opens_at.astimezone(core.LOCAL_TZ)
            raise Problem(409, 'CHECKIN_NOT_OPEN', f'签到时间为 {local:%H:%M}–{deadline.astimezone(core.LOCAL_TZ):%H:%M}')
        if at >= deadline:
            raise Problem(409, 'CHECKIN_CLOSED', '签到时间已结束')
        if row['status'] == 'CHECKED_IN':
            return core.reservation_json(row, at)
        if row['status'] != 'RESERVED':
            raise Problem(409, 'RESERVATION_NOT_ACTIVE', 'Reservation cannot be checked in.')
        attempts = conn.execute(
            'SELECT failed_at, locked_until FROM reservation_checkin_attempts WHERE reservation_id=%s',
            (reservation_id,),
        ).fetchone()
        if attempts and attempts['locked_until'] and at < attempts['locked_until']:
            raise Problem(429, 'CHECKIN_LOCKED', '签到暂时锁定，请稍后重试')
        supplied = ''.join(code.split()).replace('-', '').upper()
        if hmac.compare_digest(daily_code(row['room_id'], at).encode(), supplied.encode()):
            row = conn.execute(
                "UPDATE reservations SET status='CHECKED_IN',checked_in_at=%s WHERE id=%s RETURNING *",
                (at, reservation_id),
            ).fetchone()
            conn.execute('DELETE FROM reservation_checkin_attempts WHERE reservation_id=%s', (reservation_id,))
            core.record(conn, 'M1', reservation_id, row['room_id'], 'CHECKED_IN',
                        {'actorId': user['id'], 'seatId': row['seat_id']}, at)
            return core.reservation_json(row, at)
        cutoff = at - timedelta(minutes=10)
        recent = [failure for failure in (attempts['failed_at'] if attempts else []) if failure > cutoff]
        recent.append(at)
        locked_until = at + timedelta(minutes=10) if len(recent) >= 5 else None
        conn.execute(
            """INSERT INTO reservation_checkin_attempts(reservation_id, failed_at, locked_until)
               VALUES (%s, %s, %s) ON CONFLICT (reservation_id) DO UPDATE
               SET failed_at=excluded.failed_at, locked_until=excluded.locked_until""",
            (reservation_id, recent, locked_until),
        )
    # Commit the failure before reporting the invalid code to the caller.
    raise Problem(422, 'CHECKIN_CODE_INVALID', '签到码错误或已过期')
