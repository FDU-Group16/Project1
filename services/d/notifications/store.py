"""D-03 通知的存储与规则（需求 D-03-01、D-03-02）。

所有函数都使用调用方传入的数据库连接，事务由调用方掌握。
"""

from datetime import datetime
import hashlib
import json
import uuid

from services.platform import Problem, utc_text

from .catalog import CHANNELS

DIGEST_FIELDS = ("recipientId", "category", "title", "body", "link", "channels", "sourceSystem", "sourceRef")


def payload_digest(payload: dict) -> str:
    """同一 eventId 重复提交时，用规范化内容摘要判断是否为同一内容（D-03-01-R2/R3）。"""
    canonical = {field: payload.get(field) for field in DIGEST_FIELDS}
    canonical["channels"] = sorted(canonical["channels"] or CHANNELS)
    text = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def find_recipient(conn, user_id: str):
    """从 D-01 的 users 表读取收件人；返回 id、email、status，不存在时为 None。"""
    return conn.execute("SELECT id, email, status FROM users WHERE id = %s", (user_id,)).fetchone()


def _accepted(row) -> dict:
    return {"eventId": row["event_id"], "notificationId": row["id"], "status": "accepted"}


def _replay(row, digest: str) -> tuple[int, dict]:
    if row["payload_digest"] != digest:
        raise Problem(409, "NOTIFICATION_EVENT_CONFLICT", "同一 eventId 已提交过不同的通知内容")
    return 200, _accepted(row)


def accept(conn, payload: dict, now: datetime) -> tuple[int, dict]:
    """接收一条通知：首次 202，同内容重复 200，不同内容 409，收件人无效 422。"""
    digest = payload_digest(payload)
    existing = conn.execute(
        "SELECT id, event_id, payload_digest FROM notifications WHERE event_id = %s", (payload["eventId"],)).fetchone()
    if existing:
        return _replay(existing, digest)
    recipient = find_recipient(conn, payload["recipientId"])
    if recipient is None or str(recipient["status"]).upper() != "ACTIVE":
        raise Problem(422, "RECIPIENT_INVALID", "收件人不存在或已停用")
    channels = payload.get("channels") or list(CHANNELS)
    row = conn.execute(
        """INSERT INTO notifications (id, event_id, recipient_id, category, title, body, link, source_system,
                                      source_ref, in_app, payload_digest, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (event_id) DO NOTHING
           RETURNING id, event_id""",
        (str(uuid.uuid4()), payload["eventId"], payload["recipientId"], payload["category"], payload["title"],
         payload["body"], payload.get("link"), payload["sourceSystem"], payload.get("sourceRef"),
         "IN_APP" in channels, digest, now)).fetchone()
    if row is None:
        # 同一事件的并发请求已先写入，按重复提交处理。
        existing = conn.execute(
            "SELECT id, event_id, payload_digest FROM notifications WHERE event_id = %s", (payload["eventId"],)).fetchone()
        return _replay(existing, digest)
    for channel in channels:
        if channel == "IN_APP":
            conn.execute(
                """INSERT INTO notification_deliveries (id, notification_id, channel, status, attempts, sent_at)
                   VALUES (%s, %s, 'IN_APP', 'SENT', 1, %s)""", (str(uuid.uuid4()), row["id"], now))
        else:
            conn.execute(
                """INSERT INTO notification_deliveries (id, notification_id, channel, status, attempts, next_attempt_at)
                   VALUES (%s, %s, 'EMAIL', 'PENDING', 0, %s)""", (str(uuid.uuid4()), row["id"], now))
    return 202, _accepted(row)


def _view(row) -> dict:
    return {
        "id": row["id"], "category": row["category"], "title": row["title"], "body": row["body"],
        "link": row["link"], "sourceSystem": row["source_system"], "sourceRef": row["source_ref"],
        "createdAt": utc_text(row["created_at"]), "readAt": utc_text(row["read_at"]) if row["read_at"] else None,
    }


def list_inbox(conn, user_id: str, unread_only: bool, offset: int, limit: int) -> dict:
    unread = " AND read_at IS NULL" if unread_only else ""
    total = conn.execute(
        "SELECT count(*) AS n FROM notifications WHERE recipient_id = %s AND in_app" + unread, (user_id,)).fetchone()["n"]
    rows = conn.execute(
        "SELECT * FROM notifications WHERE recipient_id = %s AND in_app" + unread +
        " ORDER BY created_at DESC, id DESC OFFSET %s LIMIT %s", (user_id, offset, limit)).fetchall()
    return {"items": [_view(row) for row in rows], "total": total}


def unread_count(conn, user_id: str) -> int:
    return conn.execute(
        "SELECT count(*) AS n FROM notifications WHERE recipient_id = %s AND in_app AND read_at IS NULL",
        (user_id,)).fetchone()["n"]


def mark_read(conn, user_id: str, notification_id: str, now: datetime) -> dict:
    """只能标记本人的站内信；他人或不存在的通知一律 404。重复标记保持首次已读时间。"""
    row = conn.execute(
        """UPDATE notifications SET read_at = COALESCE(read_at, %s)
           WHERE id = %s AND recipient_id = %s AND in_app RETURNING id, read_at""",
        (now, notification_id, user_id)).fetchone()
    if row is None:
        raise Problem(404, "NOTIFICATION_NOT_FOUND", "通知不存在")
    return {"id": row["id"], "readAt": utc_text(row["read_at"])}


def mark_all_read(conn, user_id: str, now: datetime) -> int:
    cursor = conn.execute(
        "UPDATE notifications SET read_at = %s WHERE recipient_id = %s AND in_app AND read_at IS NULL", (now, user_id))
    return cursor.rowcount
