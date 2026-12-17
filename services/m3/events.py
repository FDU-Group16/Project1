"""Persist D notifications and audits in the same transaction as the work order."""
from uuid import uuid4

from sqlalchemy import insert

from services.platform import utc_text
from .database import outbox


TITLES = {
    "M3_SUBMITTED": "新的报修工单",
    "M3_ASSIGNED": "工单已派单",
    "M3_IN_PROGRESS": "开始维修",
    "M3_COMPLETED": "维修完成，请验收",
    "M3_REWORK": "工单需返工",
    "M3_CLOSED": "工单已关闭",
    "M3_ESCALATED": "工单已超时",
    "M3_SYNC_FAILED": "座位下架/恢复同步失败",
}


def enqueue(connection, kind, order_id, payload, now):
    job_id = str(uuid4())
    connection.execute(insert(outbox).values(
        id=job_id, kind=kind, order_id=order_id, correlation_id=job_id, payload=payload,
        status="pending", attempts=0, next_attempt=now.timestamp(), retryable=1,
    ))


def send_to_recipients(connection, message, recipients, now):
    for recipient in sorted(set(recipients)):
        order_id = message["sourceRef"]
        event_id = f'm3:{order_id}:{message["category"]}:{uuid4()}'
        enqueue(connection, "NOTIFICATION", order_id, {**message, "recipientId": recipient, "eventId": event_id}, now)


def notify(connection, order, category, now, *recipients, dispatchers=False):
    title = TITLES[category]
    message = {
        "sourceSystem": "M3", "sourceRef": order["id"], "category": category,
        "title": title, "body": f'工单 {order["code"]}：{title}。', "link": f'/m3/orders/{order["id"]}',
    }
    recipients = sorted({recipient for recipient in recipients if recipient})
    send_to_recipients(connection, message, recipients, now)
    if dispatchers:
        # Resolve the D-01 directory outside the transaction. Successful settlement
        # atomically records one job per remaining recipient, before any POST to D-03.
        enqueue(connection, "NOTIFICATION", order["id"], {
            "recipientPermission": "repair:dispatch", "message": message, "exclude": recipients,
        }, now)


def audit(connection, order, action, actor, now):
    event_id = f'm3:{order["id"]}:{action}:{uuid4()}'
    enqueue(connection, "AUDIT", order["id"], {
        "eventId": event_id, "occurredAt": utc_text(now), "sourceSystem": "M3",
        "actor": ({"type": "USER", "id": actor.id, "displayName": actor.name[:128]} if actor else
                  {"type": "SYSTEM", "id": "system:m3-worker"}),
        "action": action, "target": {"type": "work_order", "id": order["id"], "code": order["code"]},
        "result": "SUCCESS",
    }, now)
