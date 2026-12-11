"""M2-B approval workflow and timeout expiration tests (M2-04, M2-05, M2-08, M2-10)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from time import monotonic, sleep
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text

from services.m2 import approvals, tasks
from services.m2.application_service import Applications, WithdrawInput
from services.m2.clients import User
from services.m2.main import app
from services.m2.models import Application, ApplicationEvent, ApprovalTask, Outbox
from services.m2.tests import test_applications_postgres as storage
from services.platform import Problem


class _DirectoryFixtureHandler(BaseHTTPRequestHandler):
    USERS = {
        "tok-teacher-cs": {
            "id": "u-teacher-cs",
            "displayName": "张老师",
            "departmentId": "CS",
            "permissions": ["application:create"],
        },
        "tok-approver-cs": {
            "id": "u-approver-cs",
            "displayName": "刘老师",
            "departmentId": "CS",
            "permissions": ["approval:dept", "application:create"],
        },
        "tok-approver-cs-2": {
            "id": "u-approver-cs-2",
            "displayName": "王老师",
            "departmentId": "CS",
            "permissions": ["approval:dept"],
        },
        "tok-approver-ee": {
            "id": "u-approver-ee",
            "displayName": "陈老师",
            "departmentId": "EE",
            "permissions": ["approval:dept"],
        },
        "tok-venue-admin": {
            "id": "u-venue-admin",
            "displayName": "场地管理员",
            "departmentId": None,
            "permissions": ["approval:venue"],
        },
        "tok-student": {
            "id": "u-stu-cs",
            "displayName": "学生甲",
            "departmentId": "CS",
            "permissions": ["seat:reserve"],
        },
    }

    def do_GET(self):
        parsed = urlparse(self.path)
        auth = self.headers.get("Authorization", "")
        token = auth[7:].strip() if auth.startswith("Bearer ") else ""

        if parsed.path == "/api/v1/auth/me":
            user = self.USERS.get(token)
            if user is None:
                self.send_response(401)
                self.end_headers()
                return
            self._json(200, user)
            return

        if parsed.path == "/internal/v1/users":
            if token != "synthetic-d-m2-token":
                self.send_response(401)
                self.end_headers()
                return
            qs = parse_qs(parsed.query)
            perm = qs.get("permission", [None])[0]
            dept = qs.get("departmentId", [None])[0]
            items = [
                u
                for u in self.USERS.values()
                if (perm is None or perm in u["permissions"])
                and (dept is None or u["departmentId"] == dept)
            ]
            self._json(200, {"items": items})
            return

        self.send_response(404)
        self.end_headers()

    def _json(self, status: int, body: dict):
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format, *args):
        return


class ApprovalUnitTests(unittest.TestCase):
    def test_M2_04_AC3_self_approval_forbidden_unit(self):
        approver = User(id="u-approver-cs", displayName="刘老师", departmentId="CS", permissions=["approval:dept"])
        fake_task = ApprovalTask(level="DEPT", department_id="CS", status="PENDING")
        fake_app = Application(applicant_id="u-approver-cs", applicant_department_id="CS")
        with self.assertRaises(Problem) as ctx:
            approvals._check_approver_permission(approver, fake_task, fake_app)
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(ctx.exception.code, "SELF_APPROVAL_FORBIDDEN")

    def test_M2_04_AC2_cross_department_forbidden_unit(self):
        ee = User(id="u-approver-ee", displayName="陈老师", departmentId="EE", permissions=["approval:dept"])
        fake_task = ApprovalTask(level="DEPT", department_id="CS", status="PENDING")
        fake_app = Application(applicant_id="u-teacher-cs", applicant_department_id="CS")
        with self.assertRaises(Problem) as ctx:
            approvals._check_approver_permission(ee, fake_task, fake_app)
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")

    def test_M2_08_AC2_deadline_formula_uses_start_minus_2h(self):
        t0 = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
        self.assertEqual(tasks.deadline_for(t0, t0 + timedelta(hours=25)), t0 + timedelta(hours=23))
        self.assertEqual(tasks.deadline_for(t0, t0 + timedelta(hours=72)), t0 + timedelta(hours=24))

    def test_M2_04_AC6_reject_reason_under_5_chars_returns_422(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _DirectoryFixtureHandler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.dict(
                os.environ,
                {
                    "D_BASE_URL": f"http://127.0.0.1:{server.server_port}",
                    "M1_BASE_URL": f"http://127.0.0.1:{server.server_port}",
                    "D_M2_TOKEN": "synthetic-d-m2-token",
                    "M1_M2_TOKEN": "synthetic-m1-m2-token",
                },
            ):
                client = TestClient(app)
                res = client.post(
                    f"/api/m2/v1/approval-tasks/{uuid4()}/reject",
                    headers={"Authorization": "Bearer tok-approver-cs"},
                    json={"version": 1, "reason": "不行"},
                )
                self.assertEqual(res.status_code, 422)
        finally:
            server.shutdown()
            server.server_close()


@unittest.skipUnless(os.getenv("M2_TEST_DATABASE_URL"), "explicit PostgreSQL test database required")
class ApprovalPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        storage.ApplicationStorageTests.setUpClass.__func__(cls)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _DirectoryFixtureHandler)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.d_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.created_apps: list = []
        self.env = patch.dict(
            os.environ,
            {
                "M2_DATABASE_URL": os.environ["M2_TEST_DATABASE_URL"],
                "D_BASE_URL": self.d_url,
                "M1_BASE_URL": self.d_url,
                "D_M2_TOKEN": "synthetic-d-m2-token",
                "M1_M2_TOKEN": "synthetic-m1-m2-token",
            },
        )
        self.env.start()
        self.client = TestClient(app)

    def tearDown(self):
        if self.created_apps:
            with self.factory.begin() as conn:
                conn.execute(delete(Outbox).where(Outbox.application_id.in_(self.created_apps)))
                conn.execute(delete(ApplicationEvent).where(ApplicationEvent.application_id.in_(self.created_apps)))
                conn.execute(delete(ApprovalTask).where(ApprovalTask.application_id.in_(self.created_apps)))
                conn.execute(delete(Application).where(Application.application_id.in_(self.created_apps)))
        self.env.stop()

    def _seed_pending_dept(
        self,
        *,
        applicant_id: str = "u-teacher-cs",
        department_id: str = "CS",
        now: datetime | None = None,
        lead_hours: int = 72,
    ) -> tuple:
        t0 = now or datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
        app_id = uuid4()
        self.created_apps.append(app_id)
        with self.factory.begin() as conn:
            code = tasks.next_code(conn, t0)
            application = Application(
                application_id=app_id,
                applicant_id=applicant_id,
                applicant_department_id=department_id,
                room_id="rm-h2-301",
                room_name="H2-301",
                start_at=t0 + timedelta(hours=lead_hours),
                end_at=t0 + timedelta(hours=lead_hours + 2),
                purpose="学术讲座",
                title="学术讲座",
                activity_type="LECTURE",
                description="整教室活动",
                attendee_count=40,
                created_at=t0,
                updated_at=t0,
                code=code,
                status="PENDING_DEPT",
                version=1,
                m1_sync_state="HELD",
                m1_revision=1,
            )
            conn.add(application)
            conn.flush()
            task = tasks.open_task(conn, application, "DEPT", t0)
            return app_id, task.id, task.deadline_at

    def test_M2_04_AC1_M2_05_AC1_AC3_M2_10_AC1_AC2_AC3_two_level_approval_flow(self):
        t0 = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
        app_id, dept_task_id, _ = self._seed_pending_dept(now=t0)

        # M2-10-AC1: approver-cs sees CS DEPT task; approver-ee and venue-admin (M2-05-AC3) do not.
        cs_list = self.client.get(
            "/api/m2/v1/approval-tasks",
            headers={"Authorization": "Bearer tok-approver-cs"},
        )
        self.assertEqual(cs_list.status_code, 200, cs_list.text)
        self.assertIn(str(dept_task_id), [i["id"] for i in cs_list.json()["items"]])

        venue_before = self.client.get(
            "/api/m2/v1/approval-tasks",
            headers={"Authorization": "Bearer tok-venue-admin"},
        )
        self.assertEqual(venue_before.status_code, 200)
        self.assertNotIn(str(dept_task_id), [i["id"] for i in venue_before.json()["items"]])

        # M2-04-AC1: approver-cs approves -> PENDING_VENUE, VENUE task created, venue-admin notified.
        with patch.object(approvals, "utcnow", return_value=t0 + timedelta(hours=1)):
            res_l1 = self.client.post(
                f"/api/m2/v1/approval-tasks/{dept_task_id}/approve",
                headers={"Authorization": "Bearer tok-approver-cs"},
                json={"version": 1, "comment": "院系同意"},
            )
        self.assertEqual(res_l1.status_code, 200, res_l1.text)
        self.assertEqual(res_l1.json()["status"], "APPROVED")

        # M2-10-AC3: handled task disappears from approver-cs pending and appears in records.
        cs_after = self.client.get(
            "/api/m2/v1/approval-tasks",
            headers={"Authorization": "Bearer tok-approver-cs"},
        ).json()["items"]
        self.assertNotIn(str(dept_task_id), [i["id"] for i in cs_after])
        cs_records = self.client.get(
            "/api/m2/v1/approval-records",
            headers={"Authorization": "Bearer tok-approver-cs"},
        ).json()["items"]
        self.assertIn(str(dept_task_id), [i["id"] for i in cs_records])

        # M2-10-AC2: venue-admin now sees VENUE task.
        venue_list = self.client.get(
            "/api/m2/v1/approval-tasks",
            headers={"Authorization": "Bearer tok-venue-admin"},
        ).json()["items"]
        venue_tasks = [i for i in venue_list if i["applicationId"] == str(app_id)]
        self.assertEqual(len(venue_tasks), 1)
        venue_task_id = venue_tasks[0]["id"]

        with self.factory.begin() as conn:
            notices = conn.scalars(select(Outbox).where(
                Outbox.application_id == app_id, Outbox.kind == "NOTIFICATION"
            )).all()
            links = {row.payload["recipientId"]: row.payload["link"] for row in notices}
            self.assertEqual(links["u-venue-admin"], f"/m2/tasks/{venue_task_id}")
            self.assertEqual(links["u-teacher-cs"], f"/m2/applications/{app_id}")

        # M2-05-AC1: venue-admin approves -> APPROVED, M1 remains HELD (no release outbox).
        with patch.object(approvals, "utcnow", return_value=t0 + timedelta(hours=2)):
            res_l2 = self.client.post(
                f"/api/m2/v1/approval-tasks/{venue_task_id}/approve",
                headers={"Authorization": "Bearer tok-venue-admin"},
                json={"version": 1, "comment": "场地同意"},
            )
        self.assertEqual(res_l2.status_code, 200, res_l2.text)

        with self.factory.begin() as conn:
            application = conn.get(Application, app_id)
            self.assertEqual(application.status, "APPROVED")
            self.assertEqual(application.m1_sync_state, "HELD")
            outbox_rows = conn.scalars(select(Outbox).where(Outbox.application_id == app_id)).all()
            self.assertFalse(any(r.kind == "M1_BLOCK" for r in outbox_rows))
            recipients = {r.payload["recipientId"] for r in outbox_rows if r.kind == "NOTIFICATION"}
            self.assertIn("u-venue-admin", recipients)
            self.assertIn("u-teacher-cs", recipients)

    def test_M2_04_AC2_AC3_permission_and_self_approval_forbidden(self):
        t0 = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
        _, task_id, _ = self._seed_pending_dept(applicant_id="u-approver-cs", department_id="CS", now=t0)

        # M2-04-AC3: self-submitted application hidden from own pending list and direct approve -> 403.
        own_list = self.client.get(
            "/api/m2/v1/approval-tasks",
            headers={"Authorization": "Bearer tok-approver-cs"},
        ).json()["items"]
        self.assertNotIn(str(task_id), [i["id"] for i in own_list])

        with patch.object(approvals, "utcnow", return_value=t0 + timedelta(hours=1)):
            self_approve = self.client.post(
                f"/api/m2/v1/approval-tasks/{task_id}/approve",
                headers={"Authorization": "Bearer tok-approver-cs"},
                json={"version": 1},
            )
        self.assertEqual(self_approve.status_code, 403)
        self.assertEqual(self_approve.json()["code"], "SELF_APPROVAL_FORBIDDEN")

        # M2-04-AC2: approver-ee cannot handle CS task -> 403.
        with patch.object(approvals, "utcnow", return_value=t0 + timedelta(hours=1)):
            cross_dept = self.client.post(
                f"/api/m2/v1/approval-tasks/{task_id}/approve",
                headers={"Authorization": "Bearer tok-approver-ee"},
                json={"version": 1},
            )
        self.assertEqual(cross_dept.status_code, 403)
        self.assertEqual(cross_dept.json()["code"], "PERMISSION_DENIED")

    def test_M2_04_AC4_concurrent_approvals_single_winner(self):
        t0 = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
        _, task_id, _ = self._seed_pending_dept(now=t0)
        u1 = User(id="u-approver-cs", displayName="刘老师", departmentId="CS", permissions=["approval:dept"])
        u2 = User(id="u-approver-cs-2", displayName="王老师", departmentId="CS", permissions=["approval:dept"])

        def run(user: User):
            try:
                approvals.decide_task(
                    self.factory,
                    None,
                    user,
                    task_id,
                    decision="approve",
                    version=1,
                    note="并发同意",
                    now=t0 + timedelta(hours=1),
                )
                return 200
            except Problem as exc:
                return (exc.status, exc.code)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, [u1, u2]))
        self.assertEqual(results.count(200), 1, results)
        self.assertEqual(results.count((409, "TASK_ALREADY_HANDLED")), 1, results)

    def _wait_for_blocked_session(self, blocker_pid, table):
        sql = text("""SELECT pid FROM pg_stat_activity
                      WHERE datname = current_database()
                        AND :blocker = ANY(pg_blocking_pids(pid))
                        AND position(:table in query) > 0""")
        deadline = monotonic() + 5
        with self.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as monitor:
            while monotonic() < deadline:
                pid = monitor.scalar(sql, {"blocker": blocker_pid, "table": table})
                if pid:
                    return pid
                sleep(0.02)
        self.fail(f"Timed out waiting for a blocked operation on {table}")

    def _withdraw_race(self, *, expire):
        app_id, task_id, deadline = self._seed_pending_dept()
        owner = User(**_DirectoryFixtureHandler.USERS["tok-teacher-cs"])
        approver = User(**_DirectoryFixtureHandler.USERS["tok-approver-cs"])
        service = Applications(self.factory, None)
        # Hold the parent briefly so the real approval/worker transaction owns the task.
        # Observe both waits in PostgreSQL before letting that transaction finish.
        with ThreadPoolExecutor(max_workers=2) as pool:
            with self.factory.begin() as gate:
                gate.get(Application, app_id, with_for_update=True)
                gate_pid = gate.scalar(text("SELECT pg_backend_pid()"))
                if expire:
                    winner = pool.submit(approvals.expire_due_tasks, deadline, session_factory=self.factory)
                else:
                    winner = pool.submit(approvals.decide_task, self.factory, None, approver, task_id,
                                         decision="approve", version=1, note=None, now=deadline-timedelta(hours=1))
                winner_pid = self._wait_for_blocked_session(gate_pid, "m2.applications")
                withdrawal = pool.submit(service.withdraw, owner, app_id, WithdrawInput(version=1))
                self._wait_for_blocked_session(winner_pid, "m2.approval_tasks")
            winner.result(timeout=10)
            with self.assertRaises(Problem) as caught:
                withdrawal.result(timeout=10)
        self.assertEqual((caught.exception.status, caught.exception.code), (409, "NOT_WITHDRAWABLE"))
        with self.factory.begin() as conn:
            application = conn.get(Application, app_id)
            self.assertEqual(application.status, "EXPIRED" if expire else "PENDING_VENUE")
            self.assertEqual(application.version, 2)

    def test_M2_06_R3_withdraw_racing_approval(self):
        self._withdraw_race(expire=False)

    def test_M2_06_R3_withdraw_racing_expiry(self):
        self._withdraw_race(expire=True)

    def test_M2_04_AC5_M2_05_AC2_reject_enqueues_m1_release(self):
        t0 = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
        app_id, task_id, _ = self._seed_pending_dept(now=t0)

        with patch.object(approvals, "utcnow", return_value=t0 + timedelta(hours=1)):
            res = self.client.post(
                f"/api/m2/v1/approval-tasks/{task_id}/reject",
                headers={"Authorization": "Bearer tok-approver-cs"},
                json={"version": 1, "reason": "活动内容与教室用途不符"},
            )
        self.assertEqual(res.status_code, 200, res.text)
        with self.factory.begin() as conn:
            application = conn.get(Application, app_id)
            self.assertEqual(application.status, "REJECTED")
            self.assertEqual(application.m1_sync_state, "RELEASING")
            release_rows = conn.scalars(
                select(Outbox).where(Outbox.application_id == app_id, Outbox.kind == "M1_BLOCK")
            ).all()
            self.assertEqual(len(release_rows), 1)
            self.assertEqual(release_rows[0].payload["status"], "RELEASED")
            self.assertEqual(release_rows[0].payload["revision"], 2)

    def test_M2_08_AC1_AC3_AC4_AC5_expiration_boundary_and_concurrent_workers(self):
        t0 = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
        app_id, task_id, deadline = self._seed_pending_dept(now=t0, lead_hours=72)
        self.assertEqual(deadline, t0 + timedelta(hours=24))

        # 1 minute before deadline -> still PENDING.
        expired_early = approvals.expire_due_tasks(deadline - timedelta(minutes=1), session_factory=self.factory)
        self.assertEqual(expired_early, 0)

        # M2-08-AC3: at deadline, even before worker runs, approve -> 409 TASK_EXPIRED.
        with patch.object(approvals, "utcnow", return_value=deadline):
            late_approve = self.client.post(
                f"/api/m2/v1/approval-tasks/{task_id}/approve",
                headers={"Authorization": "Bearer tok-approver-cs"},
                json={"version": 1},
            )
        self.assertEqual(late_approve.status_code, 409)
        self.assertEqual(late_approve.json()["code"], "TASK_EXPIRED")

        # M2-08-AC1 / AC4 / AC5: at exact deadline (now == deadline), two concurrent workers expire once.
        with ThreadPoolExecutor(max_workers=2) as pool:
            counts = list(
                pool.map(
                    lambda _: approvals.expire_due_tasks(deadline, session_factory=self.factory),
                    range(2),
                )
            )
        self.assertEqual(sum(counts), 1, counts)

        with self.factory.begin() as conn:
            application = conn.get(Application, app_id)
            task = conn.get(ApprovalTask, task_id)
            self.assertEqual(application.status, "EXPIRED")
            self.assertEqual(task.status, "EXPIRED")
            outbox_rows = conn.scalars(select(Outbox).where(Outbox.application_id == app_id)).all()
            self.assertEqual(sum(1 for r in outbox_rows if r.kind == "M1_BLOCK"), 1)
            self.assertEqual(sum(1 for r in outbox_rows if r.kind == "NOTIFICATION"), 1)
            audits = [r for r in outbox_rows if r.kind == "AUDIT"]
            self.assertEqual(len(audits), 1)
            self.assertEqual(audits[0].payload["action"], "m2.application.expire")
            self.assertEqual(audits[0].payload["actor"]["id"], "system:m2-worker")


if __name__ == "__main__":
    unittest.main()
