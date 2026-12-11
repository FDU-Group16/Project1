"""D-03 通知的真实 PostgreSQL 行为测试（需求 D-03-01～D-03-03）。

- 存在 D-01 正式迁移时用其种子逻辑创建收件人；站内信身份响应由本文件的 HTTP 夹具提供；
- 邮件回归使用本地 SMTP 接收器；Mailpit 验收通过 HTTP 核对真实收件箱；
- 需要 TEST_D_DATABASE_URL 指向隔离的测试数据库。
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import timedelta
import email
from email import policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import smtplib
import socket
import socketserver
import string
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch
import uuid
from urllib.error import URLError
from urllib.request import urlopen

from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.d import worker
from services.d.notifications.router import db, router
from services.platform import install_errors, utcnow

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"
SERVICE_TOKENS = {  # synthetic test-only values
    "D_M1_TOKEN": "d03-test-m1-credential", "D_M2_TOKEN": "d03-test-m2-credential", "D_M3_TOKEN": "d03-test-m3-credential",
}


class IdentityHandler(BaseHTTPRequestHandler):
    identities: dict = {}

    def do_GET(self):
        token = self.headers.get("Authorization", "")[len("Bearer "):]
        identity = self.identities.get(token)
        if self.path != "/api/v1/auth/me" or identity is None:
            self.send_response(401)
            self.end_headers()
            return
        data = json.dumps(identity).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class SMTPHandler(socketserver.StreamRequestHandler):
    def reply(self, text: str):
        self.wfile.write(text.encode() + b"\r\n")
        self.wfile.flush()

    def handle(self):
        self.reply("220 d03-test-smtp")
        while True:
            line = self.rfile.readline()
            if not line:
                return
            command = line.strip().upper()
            if command.startswith((b"EHLO", b"HELO")):
                self.reply("250 d03-test-smtp")
            elif command.startswith((b"MAIL FROM", b"RCPT TO")) or command in (b"RSET", b"NOOP"):
                self.reply("250 OK")
            elif command == b"DATA":
                self.reply("354 End data with <CR><LF>.<CR><LF>")
                lines = []
                while True:
                    data = self.rfile.readline()
                    if data in (b".\r\n", b".\n", b""):
                        break
                    lines.append(data[1:] if data.startswith(b"..") else data)
                self.server.messages.append(email.message_from_bytes(b"".join(lines), policy=policy.default))
                self.reply("250 OK")
            elif command == b"QUIT":
                self.reply("221 Bye")
                return
            else:
                self.reply("502 Command not implemented")


class SMTPReceiver(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), SMTPHandler)
        self.messages = []


def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def mailpit_ports() -> tuple[int, int]:
    with socket.socket() as smtp, socket.socket() as http:
        smtp.bind(("127.0.0.1", 0))
        http.bind(("127.0.0.1", 0))
        return smtp.getsockname()[1], http.getsockname()[1]


def mailpit_json(http_port: int, path: str) -> dict:
    with urlopen(f"http://127.0.0.1:{http_port}/mailpit{path}", timeout=2) as response:
        return json.load(response)


@contextmanager
def mailpit_running(smtp_port: int, http_port: int):
    """Own a private inbox for this test. Leaving the context closes its SMTP listener."""
    smtp = f"127.0.0.1:{smtp_port}"
    http = f"127.0.0.1:{http_port}"
    with ExitStack() as cleanup:
        if binary := os.getenv("TEST_MAILPIT_BINARY"):
            process = cleanup.enter_context(subprocess.Popen(
                [binary, "--smtp", smtp, "--listen", http, "--webroot", "/mailpit/",
                 "--disable-version-check", "--quiet"],
                env={k: v for k, v in os.environ.items() if not k.startswith("MP_")},
            ))
            cleanup.callback(process.terminate)
        else:
            container = subprocess.check_output([
                "docker", "create", "-p", f"{smtp}:1025", "-p", f"{http}:8025",
                "-e", "MP_WEBROOT=/mailpit/", "-e", "MP_DISABLE_VERSION_CHECK=true",
                "axllent/mailpit:v1.34.1",
            ], text=True).strip()
            cleanup.callback(subprocess.run, ["docker", "rm", "-f", container],
                             check=True, stdout=subprocess.DEVNULL)
            subprocess.run(["docker", "start", container], check=True, stdout=subprocess.DEVNULL)

        deadline = time.monotonic() + 15
        while True:
            try:
                mailpit_json(http_port, "/api/v1/messages")
                with smtplib.SMTP("127.0.0.1", smtp_port, timeout=2):
                    pass
                break
            except (URLError, OSError) as exc:
                if time.monotonic() >= deadline:
                    raise RuntimeError("Mailpit SMTP/HTTP did not become ready") from exc
                time.sleep(0.1)
        yield


@unittest.skipUnless(os.getenv("TEST_D_DATABASE_URL"), "Requires isolated PostgreSQL TEST_D_DATABASE_URL; no in-memory replacement")
class NotificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(patch.dict(os.environ, {"D_DATABASE_URL": os.environ["TEST_D_DATABASE_URL"],
                                                       "APP_ENV": "test", **SERVICE_TOKENS}))
        os.environ.pop("D_USE_DEV_IDENTITY", None)
        db.migrate(MIGRATIONS)
        with db.connection() as conn:
            cls.formal_users = (MIGRATIONS / "003_identity.sql").is_file()
            if cls.formal_users:
                cls.department = "D" + "".join(secrets.choice(string.ascii_uppercase) for _ in range(9))
                conn.execute("INSERT INTO departments (code, name) VALUES (%s, '通知联测')", (cls.department,))
            else:
                # develop 合入 D-01 之前的独立回归。正式迁移存在时，必须使用正式用户表。
                conn.execute("CREATE TABLE users (id text PRIMARY KEY, email text, status text NOT NULL)")
        cls.addClassCleanup(cls.clean_identity_fixture)
        cls.identity_server = ThreadingHTTPServer(("127.0.0.1", 0), IdentityHandler)
        threading.Thread(target=cls.identity_server.serve_forever, daemon=True).start()
        os.environ["D_IDENTITY_URL"] = f"http://127.0.0.1:{cls.identity_server.server_port}"
        cls.smtp = SMTPReceiver()
        threading.Thread(target=cls.smtp.serve_forever, daemon=True).start()
        app = FastAPI()
        install_errors(app)
        app.include_router(router)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.identity_server.shutdown()
        cls.identity_server.server_close()
        cls.smtp.shutdown()
        cls.smtp.server_close()

    @classmethod
    def clean_identity_fixture(cls):
        with db.connection() as conn:
            if cls.formal_users:
                conn.execute("DELETE FROM departments WHERE code = %s", (cls.department,))
            else:
                conn.execute("DROP TABLE users")

    def setUp(self):
        suffix = uuid.uuid4().hex[:10]
        self.users = []
        self.addCleanup(self.clean_recipients)
        self.user_a = self.make_user(f"d03-a-{suffix}", f"a-{suffix}@example.edu")
        self.user_b = self.make_user(f"d03-b-{suffix}", f"b-{suffix}@example.edu")
        self.disabled = self.make_user(f"d03-c-{suffix}", f"c-{suffix}@example.edu", status="DISABLED")
        self.no_email = self.make_user(f"d03-d-{suffix}", None)
        IdentityHandler.identities = {
            f"user-a-{suffix}": {"id": self.user_a, "departmentId": None, "permissions": ["seat:reserve"]},
            f"user-b-{suffix}": {"id": self.user_b, "departmentId": None, "permissions": ["seat:reserve"]},
        }
        self.token_a, self.token_b = f"user-a-{suffix}", f"user-b-{suffix}"
        self.smtp.messages.clear()
        self.enterContext(patch.dict(os.environ, {"D_SMTP_HOST": "127.0.0.1", "D_SMTP_PORT": str(self.smtp.server_address[1])}))

    def clean_recipients(self):
        with db.connection() as conn:
            ids = conn.execute("SELECT id FROM notifications WHERE recipient_id = ANY(%s)", (self.users,)).fetchall()
            conn.execute("DELETE FROM notification_deliveries WHERE notification_id = ANY(%s)", ([r["id"] for r in ids],))
            conn.execute("DELETE FROM notifications WHERE recipient_id = ANY(%s)", (self.users,))
            conn.execute("DELETE FROM users WHERE id = ANY(%s)", (self.users,))

    def make_user(self, username: str, mail: str | None, status: str = "ACTIVE") -> str:
        with db.connection() as conn:
            if self.formal_users:
                # 与 D-01 demo 种子走同一账号创建逻辑。仅修改本用例创建的收件人。
                from services.d.identity.seed import _create_account

                _create_account(conn, (username, "通知测试", "STUDENT", self.department, ()), secrets.token_urlsafe(24))
                row = conn.execute(
                    "UPDATE users SET email = %s, status = %s WHERE username = %s AND department_id = %s RETURNING id",
                    (mail, status, username, self.department),
                ).fetchone()
                self.assertIsNotNone(row, "D-01 未在本用例的院系创建该用户")
                user_id = row["id"]
            else:
                user_id = username
                conn.execute("INSERT INTO users (id, email, status) VALUES (%s, %s, %s)", (user_id, mail, status))
        self.users.append(user_id)
        return user_id

    def payload(self, **changes) -> dict:
        data = {"eventId": f"m1:{uuid.uuid4()}:REMINDER_BEFORE_START", "recipientId": self.user_a,
                "category": "M1_REMINDER_BEFORE_START", "title": "预约即将开始",
                "body": "您预约的三教 101 A-07 座位将于 14:00 开始，请按时签到。", "link": "/m1/reservations/r-1",
                "sourceSystem": "M1", "sourceRef": "r-1"}
        data.update(changes)
        return data

    def send(self, data: dict, token: str | None = SERVICE_TOKENS["D_M1_TOKEN"]):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return self.client.post("/internal/v1/notifications", json=data, headers=headers)

    def deliveries(self, notification_id: str) -> dict:
        with db.connection() as conn:
            rows = conn.execute("SELECT * FROM notification_deliveries WHERE notification_id = %s", (notification_id,)).fetchall()
        return {row["channel"]: row for row in rows}

    def mails_to(self, user_id: str) -> list:
        with db.connection() as conn:
            address = conn.execute("SELECT email FROM users WHERE id = %s", (user_id,)).fetchone()["email"]
        return [m for m in self.smtp.messages if m["To"] == address]

    def later(self, seconds: float = 1):
        return utcnow() + timedelta(seconds=seconds)

    # D-03-01 接收

    def test_D_03_01_AC1_same_event_three_times_one_notification_one_email(self):
        data = self.payload()
        first, second, third = self.send(data), self.send(data), self.send(data)
        self.assertEqual(first.status_code, 202, first.text)
        self.assertEqual(first.json()["status"], "accepted")
        self.assertEqual((second.status_code, third.status_code), (200, 200))
        self.assertEqual(second.json(), first.json())
        with db.connection() as conn:
            count = conn.execute("SELECT count(*) AS n FROM notifications WHERE event_id = %s", (data["eventId"],)).fetchone()["n"]
        self.assertEqual(count, 1)
        channels = self.deliveries(first.json()["notificationId"])
        self.assertEqual((channels["IN_APP"]["status"], channels["EMAIL"]["status"]), ("SENT", "PENDING"))
        self.assertEqual(worker.deliver_due_emails(now=self.later())["sent"], 1)
        self.assertEqual(worker.deliver_due_emails(now=self.later(5))["sent"], 0)
        self.assertEqual(len(self.mails_to(self.user_a)), 1)

    def test_D_03_01_AC2_same_event_different_content_is_409(self):
        data = self.payload()
        self.assertEqual(self.send(data).status_code, 202)
        changed = self.send({**data, "body": "另一段正文"})
        self.assertEqual(changed.status_code, 409)
        self.assertEqual(changed.json()["code"], "NOTIFICATION_EVENT_CONFLICT")

    def test_D_03_01_AC3_disabled_or_unknown_recipient_is_422(self):
        for recipient in (self.disabled, "no-such-user"):
            data = self.payload(recipientId=recipient)
            response = self.send(data)
            self.assertEqual(response.status_code, 422, recipient)
            self.assertEqual(response.json()["code"], "RECIPIENT_INVALID")
            with db.connection() as conn:
                stored = conn.execute("SELECT id FROM notifications WHERE event_id = %s", (data["eventId"],)).fetchone()
                self.assertIsNone(stored)

    def test_D_03_01_AC4_user_token_or_missing_token_is_401(self):
        for token in (self.token_a, None, "not-a-service-token"):
            response = self.send(self.payload(), token=token)
            self.assertEqual(response.status_code, 401, token)
        with patch.dict(os.environ, {}):
            for name in SERVICE_TOKENS:
                os.environ.pop(name)
            self.assertEqual(self.send(self.payload()).status_code, 503)

    def test_D_03_01_R5_invalid_fields_are_rejected(self):
        unknown = self.send(self.payload(category="M9_UNKNOWN"))
        self.assertEqual((unknown.status_code, unknown.json()["code"]), (422, "NOTIFICATION_CATEGORY_UNKNOWN"))
        for changes in ({"link": "https://evil.example/x"}, {"link": "//evil.example"}, {"title": "长" * 61},
                        {"body": "   "}, {"channels": ["EMAIL", "EMAIL"]}, {"unexpected": True}):
            response = self.send(self.payload(**changes))
            self.assertEqual(response.status_code, 422, changes)

    def test_D_03_01_source_system_must_match_service_token(self):
        response = self.send(self.payload(sourceSystem="M1"), token=SERVICE_TOKENS["D_M2_TOKEN"])
        self.assertEqual((response.status_code, response.json()["code"]), (403, "SOURCE_SYSTEM_MISMATCH"))
        accepted = self.send(self.payload(sourceSystem="M2", category="M2_SUBMITTED", eventId=f"m2:{uuid.uuid4()}:SUBMITTED"),
                             token=SERVICE_TOKENS["D_M2_TOKEN"])
        self.assertEqual(accepted.status_code, 202, accepted.text)

    # D-03-02 站内信

    def test_D_03_02_AC1_inbox_is_private(self):
        mine = self.send(self.payload()).json()["notificationId"]
        theirs = self.send(self.payload(recipientId=self.user_b)).json()["notificationId"]
        listing = self.client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {self.token_a}"})
        self.assertEqual(listing.status_code, 200)
        self.assertEqual([item["id"] for item in listing.json()["items"]], [mine])
        stolen = self.client.post(f"/api/v1/notifications/{theirs}/read", headers={"Authorization": f"Bearer {self.token_a}"})
        self.assertEqual(stolen.status_code, 404)
        self.assertEqual(self.client.get("/api/v1/notifications").status_code, 401)

    def test_D_03_02_AC2_mark_read_and_read_all_clear_unread_count(self):
        auth = {"Authorization": f"Bearer {self.token_a}"}
        first = self.send(self.payload()).json()["notificationId"]
        second = self.send(self.payload()).json()["notificationId"]
        self.assertEqual(self.client.get("/api/v1/notifications/unread-count", headers=auth).json(), {"count": 2})
        read = self.client.post(f"/api/v1/notifications/{first}/read", headers=auth).json()
        again = self.client.post(f"/api/v1/notifications/{first}/read", headers=auth).json()
        self.assertEqual(read["readAt"], again["readAt"])
        self.assertEqual(self.client.get("/api/v1/notifications/unread-count", headers=auth).json(), {"count": 1})
        self.assertEqual(self.client.post("/api/v1/notifications/read-all", headers=auth).json(), {"updated": 1})
        self.assertEqual(self.client.get("/api/v1/notifications/unread-count", headers=auth).json(), {"count": 0})
        everything = self.client.get("/api/v1/notifications", headers=auth).json()
        self.assertEqual(everything["total"], 2)
        self.assertEqual([item["id"] for item in everything["items"]], [second, first])
        unread = self.client.get("/api/v1/notifications?unreadOnly=true", headers=auth).json()
        self.assertEqual(unread, {"items": [], "total": 0})

    def test_D_03_02_email_only_notification_is_not_in_inbox(self):
        notification = self.send(self.payload(channels=["EMAIL"])).json()["notificationId"]
        listing = self.client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {self.token_a}"}).json()
        self.assertEqual(listing["total"], 0)
        self.assertEqual(list(self.deliveries(notification)), ["EMAIL"])

    # D-03-03 邮件

    @unittest.skipUnless(os.getenv("TEST_MAILPIT_DOCKER") == "1" or os.getenv("TEST_MAILPIT_BINARY"),
                         "Requires Mailpit via TEST_MAILPIT_DOCKER=1 or TEST_MAILPIT_BINARY")
    def test_D_03_01_AC1_D_03_03_AC1_AC2_mailpit_delivery_and_recovery(self):
        smtp_port, http_port = mailpit_ports()
        self.enterContext(patch.dict(os.environ, D_SMTP_PORT=str(smtp_port)))
        with db.connection() as conn:
            recipient = conn.execute("SELECT email FROM users WHERE id = %s", (self.user_a,)).fetchone()["email"]

        def assert_one_mail(payload):
            mailbox = mailpit_json(http_port, "/api/v1/messages")
            self.assertEqual(mailbox["total"], 1)
            message_id = mailbox["messages"][0]["ID"]
            message = mailpit_json(http_port, f"/api/v1/message/{message_id}")
            self.assertEqual([to["Address"] for to in message["To"]], [recipient])
            self.assertEqual(message["Subject"], payload["title"])
            self.assertIn(payload["body"], message["Text"])
            self.assertIn(payload["link"], message["Text"])

        with mailpit_running(smtp_port, http_port):
            data = self.payload()
            first = self.send(data)
            self.assertEqual(first.status_code, 202, first.text)
            receipt = first.json()
            self.assertEqual((receipt["eventId"], receipt["status"]), (data["eventId"], "accepted"))
            for _ in range(2):
                replay = self.send(data)
                self.assertEqual(replay.status_code, 200, replay.text)
                self.assertEqual(replay.json(), receipt)
            inbox = self.client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {self.token_a}"})
            self.assertEqual(inbox.status_code, 200, inbox.text)
            self.assertEqual([item["id"] for item in inbox.json()["items"]], [receipt["notificationId"]])

            for _ in range(2):
                subprocess.run([sys.executable, "-m", "services.d.worker", "--once"], check=True, timeout=30)
            self.assertEqual(self.deliveries(receipt["notificationId"])["EMAIL"]["status"], "SENT")
            assert_one_mail(data)

        retry_data = self.payload(title="通知补发验收")
        retry = self.send(retry_data)
        self.assertEqual(retry.status_code, 202, retry.text)
        notification = retry.json()["notificationId"]
        start = self.later()
        self.assertEqual(worker.deliver_due_emails(now=start)["retry"], 1)
        email_row = self.deliveries(notification)["EMAIL"]
        due = start + timedelta(minutes=1)
        self.assertEqual((email_row["status"], email_row["attempts"], email_row["next_attempt_at"]), ("PENDING", 1, due))

        with mailpit_running(smtp_port, http_port):
            self.assertEqual(worker.deliver_due_emails(now=due - timedelta(seconds=1))["sent"], 0)
            self.assertEqual(mailpit_json(http_port, "/api/v1/messages")["total"], 0)
            self.assertEqual(worker.deliver_due_emails(now=due)["sent"], 1)
            self.assertEqual(worker.deliver_due_emails(now=due + timedelta(minutes=1))["sent"], 0)
            email_row = self.deliveries(notification)["EMAIL"]
            self.assertEqual((email_row["status"], email_row["attempts"]), ("SENT", 2))
            assert_one_mail(retry_data)

    def test_D_03_03_AC1_email_has_recipient_subject_and_body(self):
        self.send(self.payload())
        worker.deliver_due_emails(now=self.later())
        [mail] = self.mails_to(self.user_a)
        self.assertEqual(mail["Subject"], "预约即将开始")
        content = mail.get_content()
        self.assertIn("三教 101 A-07", content)
        self.assertIn("/m1/reservations/r-1", content)

    def test_D_03_03_AC2_smtp_down_keeps_pending_then_delivers_after_backoff(self):
        notification = self.send(self.payload()).json()["notificationId"]
        start = self.later()
        with patch.dict(os.environ, {"D_SMTP_PORT": str(closed_port())}):
            self.assertEqual(worker.deliver_due_emails(now=start)["retry"], 1)
        row = self.deliveries(notification)["EMAIL"]
        self.assertEqual((row["status"], row["attempts"]), ("PENDING", 1))
        self.assertEqual(row["next_attempt_at"], start + timedelta(minutes=1))
        self.assertTrue(row["last_error"])
        self.assertEqual(worker.deliver_due_emails(now=start + timedelta(seconds=30))["sent"], 0)
        self.assertEqual(worker.deliver_due_emails(now=start + timedelta(minutes=1, seconds=1))["sent"], 1)
        self.assertEqual(self.deliveries(notification)["EMAIL"]["status"], "SENT")
        self.assertEqual(len(self.mails_to(self.user_a)), 1)

    def test_D_03_03_AC3_fails_after_five_retries(self):
        notification = self.send(self.payload()).json()["notificationId"]
        moment = self.later()
        with patch.dict(os.environ, {"D_SMTP_PORT": str(closed_port())}):
            for minutes in (*worker.BACKOFF_MINUTES, None):
                results = worker.deliver_due_emails(now=moment)
                if minutes is not None:
                    self.assertEqual(results["retry"], 1)
                    moment += timedelta(minutes=minutes, seconds=1)
            self.assertEqual(results["failed"], 1)
        row = self.deliveries(notification)["EMAIL"]
        self.assertEqual((row["status"], row["attempts"]), ("FAILED", 6))
        self.assertEqual(worker.deliver_due_emails(now=moment + timedelta(days=1))["sent"], 0)

    def test_D_03_03_AC4_parallel_workers_send_once_and_sent_is_not_resent(self):
        self.send(self.payload())
        moment = self.later()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: worker.deliver_due_emails(now=moment), range(2)))
        self.assertEqual(sum(result["sent"] for result in results), 1)
        self.assertEqual(worker.deliver_due_emails(now=moment + timedelta(hours=1))["sent"], 0)
        self.assertEqual(len(self.mails_to(self.user_a)), 1)

    def test_D_03_03_R1_recipient_without_email_is_skipped(self):
        response = self.send(self.payload(recipientId=self.no_email))
        self.assertEqual(response.status_code, 202)
        notification = response.json()["notificationId"]
        self.assertEqual(worker.deliver_due_emails(now=self.later())["skipped"], 1)
        channels = self.deliveries(notification)
        self.assertEqual((channels["IN_APP"]["status"], channels["EMAIL"]["status"]), ("SENT", "SKIPPED"))
        self.assertEqual(self.smtp.messages, [])


if __name__ == "__main__":
    unittest.main()
