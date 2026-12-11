"""Build D-03/D-04 payloads, including for pending pre-upgrade events."""
from datetime import timedelta
from urllib.parse import quote

NOTIFICATION_CATEGORIES = {
    'BEFORE_START': 'M1_REMINDER_BEFORE_START',
    'CHECKIN_REMINDER': 'M1_REMINDER_CHECKIN',
    'NO_SHOW': 'M1_NO_SHOW',
}
NOTIFICATION_TITLES = {
    'BEFORE_START': '预约即将开始',
    'CHECKIN_REMINDER': '请尽快签到',
    'NO_SHOW': '预约已取消并记违约',
}
AUDIT_ACTIONS = {
    'RESERVED': ('m1.reservation.create', 'reservation'),
    'CANCELLED': ('m1.reservation.cancel', 'reservation'),
    'CHECKED_IN': ('m1.reservation.checkin', 'reservation'),
    'NO_SHOW': ('m1.reservation.no_show', 'reservation'),
    'CHECKIN_CODE_VIEWED': ('m1.checkin_code.view', 'room'),
    'SETTINGS_UPDATED': ('m1.settings.update', 'settings'),
    'ACTIVE': ('m1.room_block.apply', 'room-block'),
    'RELEASED': ('m1.room_block.apply', 'room-block'),
}


def notification(key, user_id, reservation_id, kind, room_name, seat_number, starts_at):
    from services.m1.core import LOCAL_TZ
    local_start = starts_at.astimezone(LOCAL_TZ)
    deadline = (local_start + timedelta(minutes=15)).strftime('%H:%M')
    if kind == 'BEFORE_START':
        body = f'您预约的{room_name} {seat_number} 座位将于 {local_start:%H:%M} 开始，请按时签到。'
    elif kind == 'CHECKIN_REMINDER':
        body = f'请在 {deadline} 前签到，否则将自动取消并记违约。'
    else:
        body = f'您未在 {deadline} 前签到，{room_name} {seat_number} 座位预约已取消并记违约。'
    return {
        'eventId': key, 'recipientId': user_id, 'category': NOTIFICATION_CATEGORIES[kind],
        'title': NOTIFICATION_TITLES[kind], 'body': body[:500],
        'link': '/m1/reservations/' + quote(reservation_id, safe=''),
        'sourceSystem': 'M1', 'sourceRef': reservation_id,
    }


def audit(key, source, source_id, room_id, action, detail, occurred_at):
    name, target_type = AUDIT_ACTIONS[action]
    actor = {'type': 'USER', 'id': detail.get('actorId')}
    if source in {'M2', 'M3'}:
        actor = {'type': 'SERVICE', 'id': source}
    elif action == 'NO_SHOW':
        actor = {'type': 'SYSTEM', 'id': 'system:m1-scheduler'}
    return {
        'eventId': key, 'occurredAt': occurred_at, 'sourceSystem': 'M1',
        'actor': actor, 'action': name, 'target': {'type': target_type, 'id': source_id},
        'result': 'SUCCESS', 'detail': {'roomId': room_id, 'origin': source, 'operation': action, **detail},
    }


def notification_kind(payload):
    for kind, category in NOTIFICATION_CATEGORIES.items():
        if payload.get('category') == category:
            return kind
    return payload.get('kind')


def delivery_payload(kind, payload):
    """Keep the key of persisted pre-switch events when translating their payload."""
    if kind == 'notification' and 'category' not in payload and 'reservationId' in payload:
        from services.m1.core import parse_utc
        return notification(
            payload['eventId'], payload['userId'], payload['reservationId'], payload['kind'],
            payload['roomName'], payload['seatNumber'], parse_utc(payload['startsAt']),
        )
    if kind == 'audit' and 'actor' not in payload and 'sourceId' in payload:
        return audit(payload['eventId'], payload['sourceSystem'], payload['sourceId'], payload['roomId'],
                     payload['action'], payload['detail'], payload['occurredAt'])
    return payload
