"""d-worker：D-03 邮件投递（需求 D-03-03）。

运行：python -m services.d.worker（循环）或 python -m services.d.worker --once（处理一轮后退出）。
- 每轮用 FOR UPDATE SKIP LOCKED 领取到期的待发邮件，并设置短租约，多个 worker 并行时不会同时发送同一封；
- SMTP 发送在数据库事务之外进行；
- 首次失败后最多重试 5 次，间隔 1、5、15、60、240 分钟，仍失败则标记 FAILED；
- 收件人没有邮箱时标记 SKIPPED；已 SENT 的邮件不会再发。
投递是「至少一次」：若进程恰好在发出邮件、写回状态之前退出，租约到期后会再发一次。
"""

import argparse
from datetime import datetime, timedelta
from email.message import EmailMessage
import logging
import os
import smtplib
import time

from services.platform import Database, utcnow

BACKOFF_MINUTES = (1, 5, 15, 60, 240)
MAX_RETRIES = len(BACKOFF_MINUTES)
LEASE = timedelta(minutes=2)
log = logging.getLogger("d-worker")
db = Database("d")


def send_email(recipient: str, subject: str, body: str) -> None:
    host = os.getenv("D_SMTP_HOST")
    if not host:
        raise RuntimeError("D_SMTP_HOST is not configured")
    message = EmailMessage()
    message["From"] = os.getenv("D_MAIL_FROM", "campus-resource@example.edu")
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP(host, int(os.getenv("D_SMTP_PORT", "25")), timeout=10) as smtp:
        smtp.send_message(message)


def email_body(row) -> str:
    text = row["body"]
    if row["link"]:
        base = os.getenv("D_PUBLIC_BASE_URL", "").rstrip("/")
        text += f"\n\n查看详情：{base}{row['link']}"
    return text + "\n\n——校园资源服务平台（系统邮件，请勿回复）"


def claim_due(now: datetime, batch: int) -> list:
    with db.connection() as conn:
        return conn.execute(
            """UPDATE notification_deliveries SET next_attempt_at = %s
               WHERE id IN (SELECT id FROM notification_deliveries
                            WHERE channel = 'EMAIL' AND status = 'PENDING' AND next_attempt_at <= %s
                            ORDER BY next_attempt_at, id LIMIT %s FOR UPDATE SKIP LOCKED)
               RETURNING id, notification_id, attempts""", (now + LEASE, now, batch)).fetchall()


def _short_error(exc: Exception) -> str:
    # 只记录异常类型与简短原因，不记录 SMTP 凭据或邮件内容。
    return f"{type(exc).__name__}: {str(exc)[:200]}"


def deliver_due_emails(now: datetime | None = None, send=send_email, batch: int = 20) -> dict:
    """处理一轮到期邮件，返回各结果的数量。now 与 send 可替换，便于测试。"""
    now = now or utcnow()
    results = {"sent": 0, "retry": 0, "failed": 0, "skipped": 0}
    for claimed in claim_due(now, batch):
        with db.connection() as conn:
            row = conn.execute(
                """SELECT n.title, n.body, n.link, u.email FROM notifications n
                   LEFT JOIN users u ON u.id = n.recipient_id WHERE n.id = %s""",
                (claimed["notification_id"],)).fetchone()
        if row is None or not row["email"]:
            with db.connection() as conn:
                conn.execute("UPDATE notification_deliveries SET status = 'SKIPPED', next_attempt_at = NULL WHERE id = %s",
                             (claimed["id"],))
            results["skipped"] += 1
            continue
        attempts = claimed["attempts"] + 1
        try:
            send(row["email"], row["title"], email_body(row))
        except Exception as exc:  # noqa: BLE001 — 任何发送失败都按重试规则处理
            with db.connection() as conn:
                if attempts > MAX_RETRIES:
                    conn.execute(
                        """UPDATE notification_deliveries SET status = 'FAILED', attempts = %s, last_error = %s,
                           next_attempt_at = NULL WHERE id = %s""", (attempts, _short_error(exc), claimed["id"]))
                    results["failed"] += 1
                else:
                    retry_at = now + timedelta(minutes=BACKOFF_MINUTES[attempts - 1])
                    conn.execute(
                        """UPDATE notification_deliveries SET attempts = %s, last_error = %s, next_attempt_at = %s
                           WHERE id = %s""", (attempts, _short_error(exc), retry_at, claimed["id"]))
                    results["retry"] += 1
            log.warning("email delivery %s failed (attempt %s): %s", claimed["id"], attempts, type(exc).__name__)
            continue
        with db.connection() as conn:
            conn.execute(
                """UPDATE notification_deliveries SET status = 'SENT', attempts = %s, sent_at = %s, last_error = NULL,
                   next_attempt_at = NULL WHERE id = %s""", (attempts, utcnow(), claimed["id"]))
        results["sent"] += 1
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="D-03 邮件投递 worker")
    parser.add_argument("--once", action="store_true", help="处理一轮后退出")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    interval = int(os.getenv("D_WORKER_INTERVAL_SECONDS", "10"))
    while True:
        try:
            results = deliver_due_emails()
            if any(results.values()):
                log.info("email delivery round: %s", results)
        except Exception:  # noqa: BLE001 — 一轮失败不终止进程，下一轮重试
            log.exception("email delivery round failed")
        if args.once:
            return
        time.sleep(interval)


if __name__ == "__main__":
    main()
