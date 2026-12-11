"""D-04 operation audit tests (unit + real PostgreSQL acceptance tests)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from threading import Thread
import unittest
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient
import psycopg

from services.d.audit import record
from services.d.audit.service import validate_event
from services.d.main import app
from services.d.master_data import db
from services.platform import Problem


class _IdentityFixtureHandler(BaseHTTPRequestHandler):
    TOKENS = {
        "audit-reader-token": {
            "id": "u_audit_admin",
            "departmentId": None,
            "permissions": ["audit:read"],
        },
        "student-no-audit-token": {
            "id": "u_stu_cs_01",
            "departmentId": "cs",
            "permissions": ["seat:reserve"],
        },
    }

    def do_GET(self):
        if self.path != "/api/v1/auth/me":
            self.send_response(404)
            self.end_headers()
            return
        auth = self.headers.get("Authorization", "")
        token = auth[7:].strip() if auth.startswith("Bearer ") else ""
        identity = self.TOKENS.get(token)
        if identity is None:
            self.send_response(401)
            self.end_headers()
            return
        body = json.dumps(identity).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


def _sample_event(event_id: str, **overrides) -> dict:
    payload = {
        "eventId": event_id,
        "occurredAt": "2026-12-20T06:10:00Z",
        "sourceSystem": "M2",
        "actor": {"type": "USER", "id": "u_teacher_cs", "displayName": "刘老师"},
        "action": "m2.approval.approve",
        "target": {"type": "application", "id": "ra_1001", "code": "RA-20261220-0001"},
        "result": "SUCCESS",
        "detail": {"level": "DEPT", "comment": "同意"},
        "traceId": "trace-001",
    }
    payload.update(overrides)
    return payload


class AuditValidationAndHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _IdentityFixtureHandler)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.identity_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.env = patch.dict(
            os.environ,
            {
                "APP_ENV": "test",
                "D_USE_DEV_IDENTITY": "0",
                "D_IDENTITY_URL": self.identity_url,
                "D_M1_TOKEN": "synthetic-m1-audit-token",
                "D_M2_TOKEN": "synthetic-m2-audit-token",
                "D_M3_TOKEN": "synthetic-m3-audit-token",
            },
        )
        self.env.start()
        self.client = TestClient(app)

    def tearDown(self):
        self.env.stop()

    def test_D_04_01_validate_actor_type_result_and_4kb_limit(self):
        ok = validate_event(_sample_event("unit:ok:1"))
        self.assertEqual(ok.eventId, "unit:ok:1")

        with self.assertRaises(Problem) as ctx:
            validate_event(_sample_event("unit:bad-actor", actor={"type": "ADMIN", "id": "u1"}))
        self.assertEqual(ctx.exception.status, 422)

        with self.assertRaises(Problem) as ctx:
            validate_event(_sample_event("unit:bad-result", result="UNKNOWN"))
        self.assertEqual(ctx.exception.status, 422)

        oversized = {"blob": "x" * 4100}
        with self.assertRaises(Problem) as ctx:
            validate_event(_sample_event("unit:too-large", detail=oversized))
        self.assertEqual(ctx.exception.status, 422)
        self.assertEqual(ctx.exception.code, "AUDIT_DETAIL_TOO_LARGE")

    def test_D_04_01_source_system_must_match_service_token(self):
        with self.assertRaises(Problem) as ctx:
            validate_event(_sample_event("unit:mismatch", sourceSystem="M2"), expected_source="M1")
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(ctx.exception.code, "SOURCE_SYSTEM_MISMATCH")

        res = self.client.post(
            "/internal/v1/audit-events",
            headers={"Authorization": "Bearer synthetic-m1-audit-token"},
            json=_sample_event("unit:http-mismatch", sourceSystem="M2"),
        )
        self.assertEqual(res.status_code, 403, res.text)
        self.assertEqual(res.json()["code"], "SOURCE_SYSTEM_MISMATCH")

    def test_D_04_03_AC2_forbidden_without_audit_read(self):
        res_unauth = self.client.get("/api/v1/audit-events")
        self.assertEqual(res_unauth.status_code, 401)

        res_forbidden = self.client.get(
            "/api/v1/audit-events",
            headers={"Authorization": "Bearer student-no-audit-token"},
        )
        self.assertEqual(res_forbidden.status_code, 403)
        self.assertEqual(res_forbidden.json()["code"], "PERMISSION_DENIED")

    def test_D_04_03_AC3_put_and_delete_return_405(self):
        headers = {"Authorization": "Bearer audit-reader-token"}
        for path in ("/api/v1/audit-events/evt-1", "/api/v1/audit-events"):
            self.assertEqual(self.client.put(path, headers=headers, json={}).status_code, 405)
            self.assertEqual(self.client.delete(path, headers=headers).status_code, 405)

    def test_D_04_01_internal_requires_valid_service_token(self):
        res_missing = self.client.post("/internal/v1/audit-events", json=_sample_event("unit:no-tok"))
        self.assertEqual(res_missing.status_code, 401)
        res_bad = self.client.post(
            "/internal/v1/audit-events",
            headers={"Authorization": "Bearer wrong-token"},
            json=_sample_event("unit:bad-tok"),
        )
        self.assertEqual(res_bad.status_code, 401)


@unittest.skipUnless(
    os.getenv("TEST_D_DATABASE_URL"),
    "Requires isolated PostgreSQL TEST_D_DATABASE_URL; no in-memory replacement",
)
class AuditPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _IdentityFixtureHandler)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.identity_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.env = patch.dict(
            os.environ,
            {
                "D_DATABASE_URL": os.environ["TEST_D_DATABASE_URL"],
                "APP_ENV": "test",
                "D_USE_DEV_IDENTITY": "0",
                "D_IDENTITY_URL": self.identity_url,
                "D_M1_TOKEN": "synthetic-m1-audit-token",
                "D_M2_TOKEN": "synthetic-m2-audit-token",
                "D_M3_TOKEN": "synthetic-m3-audit-token",
            },
        )
        self.env.start()
        self.client_ctx = TestClient(app)
        self.client = self.client_ctx.__enter__()
        self.service_headers = {"Authorization": "Bearer synthetic-m2-audit-token"}
        self.reader_headers = {"Authorization": "Bearer audit-reader-token"}
        self.student_headers = {"Authorization": "Bearer student-no-audit-token"}

    def tearDown(self):
        self.client_ctx.__exit__(None, None, None)
        self.env.stop()

    def _uid(self, label: str) -> str:
        return f"test-audit:{label}:{uuid.uuid4().hex}"

    def test_D_04_03_AC4_idempotent_event_id_single_row(self):
        event_id = self._uid("ac4")
        payload = _sample_event(event_id)
        first = self.client.post("/internal/v1/audit-events", headers=self.service_headers, json=payload)
        self.assertEqual(first.status_code, 202, first.text)
        self.assertEqual(first.json(), {"eventId": event_id, "status": "accepted"})

        second = self.client.post("/internal/v1/audit-events", headers=self.service_headers, json=payload)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json(), {"eventId": event_id, "status": "accepted"})

        with db.connection() as conn:
            row = conn.execute("SELECT count(*) AS cnt FROM audit_events WHERE event_id = %s", (event_id,)).fetchone()
            self.assertEqual(row["cnt"], 1)

    def test_D_04_01_conflict_409_on_different_content(self):
        event_id = self._uid("conflict")
        first = self.client.post("/internal/v1/audit-events", headers=self.service_headers, json=_sample_event(event_id))
        self.assertEqual(first.status_code, 202, first.text)

        changed = _sample_event(event_id, detail={"level": "DEPT", "comment": "篡改内容"})
        second = self.client.post("/internal/v1/audit-events", headers=self.service_headers, json=changed)
        self.assertEqual(second.status_code, 409, second.text)
        self.assertEqual(second.json()["code"], "AUDIT_EVENT_CONFLICT")

    def test_D_04_01_detail_4kb_limit_http(self):
        event_id = self._uid("4kb")
        oversized = _sample_event(event_id, detail={"data": "a" * 4090})
        res = self.client.post("/internal/v1/audit-events", headers=self.service_headers, json=oversized)
        self.assertEqual(res.status_code, 422, res.text)
        self.assertEqual(res.json()["code"], "AUDIT_DETAIL_TOO_LARGE")

    def test_D_04_01_in_process_record_and_append_only_trigger(self):
        event_id = self._uid("inproc")
        with db.connection() as conn:
            ack = record(conn, _sample_event(event_id, sourceSystem="D", action="d.room.create"))
            self.assertEqual(ack, {"eventId": event_id, "status": "accepted"})

        with self.assertRaises(psycopg.Error):
            with db.connection() as conn:
                conn.execute("UPDATE audit_events SET action = 'tampered' WHERE event_id = %s", (event_id,))

        with self.assertRaises(psycopg.Error):
            with db.connection() as conn:
                conn.execute("DELETE FROM audit_events WHERE event_id = %s", (event_id,))

        with self.assertRaises(psycopg.Error):
            with db.connection() as conn:
                conn.execute("TRUNCATE TABLE audit_events")

    def test_D_04_01_pg_source_system_mismatch_rejected(self):
        event_id = self._uid("mismatch")
        res = self.client.post(
            "/internal/v1/audit-events",
            headers={"Authorization": "Bearer synthetic-m1-audit-token"},
            json=_sample_event(event_id, sourceSystem="M2"),
        )
        self.assertEqual(res.status_code, 403, res.text)
        self.assertEqual(res.json()["code"], "SOURCE_SYSTEM_MISMATCH")
        with db.connection() as conn:
            row = conn.execute("SELECT 1 FROM audit_events WHERE event_id = %s", (event_id,)).fetchone()
            self.assertIsNone(row)

    def test_D_04_03_filters_order_and_90_day_limit(self):
        target_id = f"target-{uuid.uuid4().hex[:8]}"
        earlier = self._uid("earlier")
        later = self._uid("later")
        other = self._uid("other")

        for payload in (
            _sample_event(
                earlier,
                occurredAt="2026-12-10T08:00:00Z",
                sourceSystem="M1",
                actor={"type": "USER", "id": "u_filter_a", "displayName": "学生A"},
                action="m1.reservation.create",
                target={"type": "reservation", "id": target_id, "code": None},
                result="SUCCESS",
            ),
            _sample_event(
                later,
                occurredAt="2026-12-12T08:00:00Z",
                sourceSystem="M1",
                actor={"type": "USER", "id": "u_filter_a", "displayName": "学生A"},
                action="m1.reservation.cancel",
                target={"type": "reservation", "id": target_id, "code": None},
                result="FAILURE",
            ),
            _sample_event(
                other,
                occurredAt="2026-12-11T08:00:00Z",
                sourceSystem="M3",
                actor={"type": "SYSTEM", "id": "system:m3-worker", "displayName": None},
                action="m3.work_order.escalate",
                target={"type": "work_order", "id": "wo_other", "code": "WO-1"},
                result="SUCCESS",
            ),
        ):
            r = self.client.post(
                "/internal/v1/audit-events",
                headers={"Authorization": f"Bearer synthetic-{payload['sourceSystem'].lower()}-audit-token"},
                json=payload,
            )
            self.assertEqual(r.status_code, 202, r.text)

        res = self.client.get(
            "/api/v1/audit-events",
            headers=self.reader_headers,
            params={
                "sourceSystem": "M1",
                "actorId": "u_filter_a",
                "targetType": "reservation",
                "targetId": target_id,
                "from": "2026-12-01T00:00:00Z",
                "to": "2026-12-31T00:00:00Z",
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["total"], 2)
        self.assertEqual([item["eventId"] for item in body["items"]], [later, earlier])

        res_fail = self.client.get(
            "/api/v1/audit-events",
            headers=self.reader_headers,
            params={"targetId": target_id, "result": "FAILURE", "action": "m1.reservation.cancel"},
        )
        self.assertEqual(res_fail.status_code, 200)
        self.assertEqual([item["eventId"] for item in res_fail.json()["items"]], [later])

        res_91d = self.client.get(
            "/api/v1/audit-events",
            headers=self.reader_headers,
            params={"from": "2026-09-01T00:00:00Z", "to": "2026-12-01T00:00:01Z"},
        )
        self.assertEqual(res_91d.status_code, 422, res_91d.text)
        self.assertEqual(res_91d.json()["code"], "TIME_RANGE_TOO_LARGE")

        res_403 = self.client.get("/api/v1/audit-events", headers=self.student_headers)
        self.assertEqual(res_403.status_code, 403)

        res_405_put = self.client.put(f"/api/v1/audit-events/{earlier}", headers=self.reader_headers, json={})
        res_405_del = self.client.delete(f"/api/v1/audit-events/{earlier}", headers=self.reader_headers)
        self.assertEqual(res_405_put.status_code, 405)
        self.assertEqual(res_405_del.status_code, 405)


if __name__ == "__main__":
    unittest.main()
