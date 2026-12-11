"""CLI acceptance of D-01 password login across the real D, M1 and M3 APIs.

This file deliberately has no pytest test functions and never starts processes
on import. Run it separately against exclusively owned TEST_* PostgreSQL URLs
with M3_TEST_ALLOW_RESET=1. No development identity fixture or authentication mock
is used. The runner resets identity fixtures only in the dedicated test database.
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

import httpx
import psycopg
from psycopg.conninfo import conninfo_to_dict

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from services.m3.tests.integration_real_providers import (
    ROOT, clear_disposable_m3_data, free_port, sanitized_log_tail, stamp,
)


EXPECTED_PERMISSIONS = {
    "stu-cs-01": {"repair:report", "seat:reserve"},
    "dispatcher": {"repair:dispatch", "repair:report"},
    "tech-01": {"repair:work", "repair:report"},
    "tech-02": {"repair:work", "repair:report"},
}


def clear_test_identity_tables():
    if os.getenv("M3_TEST_ALLOW_RESET") != "1":
        raise RuntimeError("Explicit M3_TEST_ALLOW_RESET=1 is required for the exclusively owned test database")
    url = os.environ["TEST_D_DATABASE_URL"]
    if not url.startswith("postgresql://"):
        raise RuntimeError("Explicit TEST_D_DATABASE_URL must use PostgreSQL")
    if "test" not in conninfo_to_dict(url).get("dbname", "").lower():
        raise RuntimeError("Refusing to clear identity tables outside an explicitly named test database")
    with psycopg.connect(url) as conn:
        if conn.execute("SELECT to_regclass('d.users')").fetchone()[0]:
            conn.execute("TRUNCATE d.sessions, d.user_roles, d.users, d.role_permissions, d.roles, d.departments, d.login_limits")


def verify_d_delivery(order, sessions, env, request):
    """Wait for the running M3 worker, replay ACKed events and read D's public APIs."""
    with psycopg.connect(env["M3_DATABASE_URL"], autocommit=True) as connection:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            rows = connection.execute(
                "SELECT kind, payload, status FROM m3.outbox WHERE order_id = %s AND kind IN ('NOTIFICATION', 'AUDIT')",
                (order["id"],),
            ).fetchall()
            if rows and all(status == "succeeded" for _, _, status in rows):
                break
            time.sleep(0.1)
        else:
            raise AssertionError("M3 notifications and audits did not reach D before the deadline")

    for kind, endpoint in (("NOTIFICATION", "notifications"), ("AUDIT", "audit-events")):
        message = next(payload for row_kind, payload, _ in rows if row_kind == kind and "eventId" in payload)
        ack = request("d", "POST", f"/internal/v1/{endpoint}", token=env["D_M3_TOKEN"], json=message)
        assert ack["status"] == "accepted" and ack["eventId"] == message["eventId"]

    notifications = {
        "dispatcher": ["M3_SUBMITTED"],
        "stu-cs-01": ["M3_ASSIGNED", "M3_IN_PROGRESS", "M3_COMPLETED", "M3_CLOSED"],
        "tech-01": ["M3_ASSIGNED", "M3_CLOSED"],
        "tech-02": [],
    }
    for username, expected in notifications.items():
        inbox = request("d", "GET", "/api/v1/notifications", username, params={"limit": 100})
        messages = [item for item in inbox["items"] if item["sourceRef"] == order["id"]]
        assert sorted(item["category"] for item in messages) == sorted(expected), username
        assert all(item["sourceSystem"] == "M3" and item["link"] == f'/m3/orders/{order["id"]}'
                   and order["code"] in item["body"] for item in messages)

    audits = request("d", "GET", "/api/v1/audit-events", "sysadmin",
                     params={"sourceSystem": "M3", "targetType": "work_order", "targetId": order["id"]})
    expected_actors = {"create": "stu-cs-01", "assign": "dispatcher", "start": "tech-01",
                       "complete": "tech-01", "accept": "stu-cs-01", "rate": "stu-cs-01"}
    expected = {f"m3.work_order.{action}": sessions[name]["user"]["id"] for action, name in expected_actors.items()}
    assert audits["total"] == len(audits["items"]) == len(expected)
    assert {item["action"]: item["actor"]["id"] for item in audits["items"]} == expected
    assert all(item["result"] == "SUCCESS" and item["target"]["code"] == order["code"] for item in audits["items"])


def run(*, browser_check=None):
    for service in ("M1", "D", "M3"):
        if not os.getenv(f"TEST_{service}_DATABASE_URL", "").startswith("postgresql://"):
            raise RuntimeError(f"Explicit disposable TEST_{service}_DATABASE_URL is required")
        if "test" not in conninfo_to_dict(os.environ[f"TEST_{service}_DATABASE_URL"]).get("dbname", "").lower():
            raise RuntimeError(f"TEST_{service}_DATABASE_URL must identify an explicitly named test database")
    if os.getenv("M3_TEST_ALLOW_RESET") != "1":
        raise RuntimeError("M3_TEST_ALLOW_RESET=1 is required; never run against a shared database")
    clear_disposable_m3_data()
    clear_test_identity_tables()
    ports = {service: free_port() for service in ("d", "m1", "m3")}
    env = os.environ.copy()
    env.update({f"{service}_DATABASE_URL": os.environ[f"TEST_{service}_DATABASE_URL"]
                for service in ("M1", "D", "M3")})
    for key in ("D_M1_TOKEN", "D_M3_TOKEN", "M1_M2_TOKEN", "M1_M3_TOKEN", "M1_CHECKIN_SECRET"):
        env[key] = secrets.token_hex(32)
    env.update(APP_ENV="test", D_SESSION_TTL_MINUTES="120", D_BOOTSTRAP_ADMIN_PASSWORD=secrets.token_urlsafe(32),
               D_DEMO_PASSWORD=secrets.token_urlsafe(32), D_USE_DEV_IDENTITY="0", M1_USE_DEV_DEPENDENCIES="0",
               D_BASE_URL=f"http://127.0.0.1:{ports['d']}", D_IDENTITY_URL=f"http://127.0.0.1:{ports['d']}",
               M3_MODE="production", M3_DIRECTORY_MODE="http", M3_M1_MODE="http",
               M3_IDENTITY_BASE_URL=f"http://127.0.0.1:{ports['d']}",
               M3_M1_BASE_URL=f"http://127.0.0.1:{ports['m1']}", M3_M1_TOKEN=env["M1_M3_TOKEN"],
               M3_WORKER_ENABLED="true", M3_WORKER_INTERVAL_SECONDS="0.1", M3_M1_TIMEOUT_SECONDS="2")
    processes, logs, sessions = {}, [], {}

    def seed_demo(environment):
        result = subprocess.run([sys.executable, "-m", "services.d.seed", "--profile", "demo"],
                                cwd=ROOT, env=environment, capture_output=True, timeout=60)
        if result.returncode:
            raise RuntimeError("Formal D demo seed failed")

    def start(service):
        log = tempfile.TemporaryFile(mode="w+")
        logs.append(log)
        process = subprocess.Popen([sys.executable, "-m", "uvicorn", f"services.{service}.main:app", "--host",
                                    "127.0.0.1", "--port", str(ports[service])], cwd=ROOT, env=env,
                                   stdout=log, stderr=subprocess.STDOUT)
        processes[service] = process
        for _ in range(200):
            if process.poll() is not None:
                raise RuntimeError(f"{service} startup failed (redacted):\n{sanitized_log_tail(log, env)}")
            try:
                if httpx.get(f"http://127.0.0.1:{ports[service]}/healthz", timeout=0.4, trust_env=False).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.05)
        raise RuntimeError(f"{service} startup timed out")

    def request(service, method, path, account=None, expected=200, token=None, **kwargs):
        headers = dict(kwargs.pop("headers", {}))
        if token is not None or account is not None:
            bearer = token if token is not None else sessions[account]["accessToken"]
            headers["Authorization"] = "Bearer " + bearer
        response = httpx.request(method, f"http://127.0.0.1:{ports[service]}{path}", headers=headers,
                                 timeout=10, trust_env=False, **kwargs)
        if response.status_code != expected:
            # Login responses may contain a session: do not include bodies here.
            raise AssertionError(f"{service} {method} {path}: expected {expected}, received {response.status_code}")
        if "/auth/" in path:
            assert "no-store" in response.headers.get("Cache-Control", ""), "Authentication responses must not be cached"
        return response.json() if response.status_code != 204 else None

    def get_order(order):
        return request("m3", "GET", f"/api/m3/v1/work-orders/{order['id']}", "dispatcher")

    def action(order, name, account, expected=200, **payload):
        current = get_order(order)
        return request("m3", "POST", f"/api/m3/v1/work-orders/{order['id']}/{name}", account, expected=expected,
                       json={"version": current["version"], **payload})

    def wait_status(order, target):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            current = get_order(order)
            if current["status"] == target:
                return current
            if current["sync"] and current["sync"]["status"] == "failed":
                raise AssertionError("Real M3 writeback stopped before the expected state")
            time.sleep(0.05)
        raise AssertionError(f"M3 did not reach {target}")

    try:
        seed_demo(env)
        # A repeated seed must preserve existing credentials even if new passwords are supplied.
        seed_demo(dict(env, D_DEMO_PASSWORD=secrets.token_urlsafe(32),
                       D_BOOTSTRAP_ADMIN_PASSWORD=secrets.token_urlsafe(32)))

        for service in ("d", "m1", "m3"):
            start(service)
        context = request("d", "GET", "/api/v1/auth/context")
        assert context == {"mode": "password"}
        request("d", "POST", "/api/v1/auth/login", expected=401, json={"username": "stu-cs-01", "password": "incorrect"})
        request("d", "POST", "/api/v1/auth/login", expected=401, json={"username": "unknown-account", "password": "incorrect"})
        for username, permissions in EXPECTED_PERMISSIONS.items():
            session = request("d", "POST", "/api/v1/auth/login", json={"username": username, "password": env["D_DEMO_PASSWORD"]})
            sessions[username] = session
            env[f"REDACT_{username}_TOKEN"] = session["accessToken"]
            assert len(session["accessToken"]) >= 43 and session["accessToken"] != env["D_DEMO_PASSWORD"]
            assert set(session["user"]["permissions"]) == permissions
            assert session["user"]["testAccount"] is False
            assert session["user"]["departmentId"] == ("CS" if username == "stu-cs-01" else "ADMIN")
            expires = datetime.fromisoformat(session["expiresAt"].replace("Z", "+00:00"))
            assert datetime.now(timezone.utc) < expires <= datetime.now(timezone.utc) + timedelta(hours=2, seconds=2)
            assert request("d", "GET", "/api/v1/auth/me", username) == session["user"]
        assert len({item["accessToken"] for item in sessions.values()}) == 4

        # Plaintext passwords and bearer values must not be persisted in D.
        with psycopg.connect(os.environ["TEST_D_DATABASE_URL"]) as conn:
            accounts_data = json.dumps(conn.execute("SELECT row_to_json(t) FROM d.users t").fetchall(), default=str)
            sessions_data = json.dumps(conn.execute("SELECT row_to_json(t) FROM d.sessions t").fetchall(), default=str)
            assert all(env[key] not in accounts_data for key in ("D_BOOTSTRAP_ADMIN_PASSWORD", "D_DEMO_PASSWORD"))
            assert all(item["accessToken"] not in sessions_data for item in sessions.values())

        # Restart the real provider. Existing server-side sessions must remain
        # usable for refresh; no caller-side synthetic session branch is used.
        processes["d"].terminate()
        processes["d"].wait(timeout=5)
        start("d")
        assert request("d", "GET", "/api/v1/auth/me", "stu-cs-01") == sessions["stu-cs-01"]["user"]
        assert request("m3", "GET", "/api/m3/v1/me", "stu-cs-01")["role"] == "reporter"
        rooms = request("m3", "GET", "/api/m3/v1/rooms", "stu-cs-01")["items"]
        # D-02-05 permits reporters to select active repair locations across departments.
        assert {"demo-H3-101", "demo-H3-205", "demo-H2-302"} <= {room["id"] for room in rooms}
        request("d", "GET", "/api/v1/repair-technicians", "stu-cs-01", expected=403)
        request("m3", "GET", "/api/m3/v1/technicians", "tech-01", expected=403)
        roster = request("m3", "GET", "/api/m3/v1/technicians", "dispatcher")["items"]
        assert {item["id"] for item in roster} == {sessions[name]["user"]["id"] for name in ("tech-01", "tech-02")}
        request("d", "POST", "/api/v1/rooms", "dispatcher", expected=403,
                json={"code": "M3-REJECTED", "building": "Test", "floor": 1,
                      "roomType": "STUDY_ROOM", "capacity": 40, "seatReservable": True, "roomReservable": False,
                      "name": "Must not be created", "openHour": 8, "closeHour": 22, "weekdays": [0]})
        order = request("m3", "POST", "/api/m3/v1/work-orders", "stu-cs-01", expected=201,
                        headers={"Idempotency-Key": str(uuid4())}, json={"roomId": "demo-H3-101", "category": "electrical",
                        "title": "真实密码账号集成验收", "description": "通过真实登录、D02、M3与M1验证完整流程"})
        request("m3", "GET", f"/api/m3/v1/work-orders/{order['id']}", "tech-02", expected=404)
        action(order, "assign", "stu-cs-01", expected=403, assigneeId=sessions["tech-01"]["user"]["id"])
        action(order, "assign", "dispatcher", assigneeId=sessions["tech-01"]["user"]["id"])
        action(order, "start", "tech-02", expected=404)
        start_at = (datetime.now(timezone.utc) + timedelta(days=3)).replace(hour=6, minute=0, second=0, microsecond=0)
        query = {"roomId": "demo-H3-101", "startsAt": stamp(start_at), "endsAt": stamp(start_at + timedelta(hours=1))}
        seats = request("m1", "GET", "/api/v1/seats", "stu-cs-01", params=query)["items"]
        assert seats, "Real M1 must accept the newly authenticated student and find seeded seats"
        action(order, "start", "tech-01")
        wait_status(order, "IN_PROGRESS")
        assert request("m1", "GET", "/api/v1/seats", "stu-cs-01", params=query)["items"] == []
        action(order, "complete", "tech-01", note="灯具及线路修复完成")
        assert request("m1", "GET", "/api/v1/seats", "stu-cs-01", params=query)["items"] == []
        action(order, "accept", "tech-01", expected=403, note="维修人员不能自验")
        action(order, "accept", "stu-cs-01")
        wait_status(order, "CLOSED")
        assert request("m1", "GET", "/api/v1/seats", "stu-cs-01", params=query)["items"] == seats
        rated = action(order, "rate", "stu-cs-01", score=5, comment="全流程通过真实密码账号完成")
        assert rated["rating"]["score"] == 5

        sessions["sysadmin"] = request("d", "POST", "/api/v1/auth/login",
                                       json={"username": "sysadmin", "password": env["D_DEMO_PASSWORD"]})
        verify_d_delivery(order, sessions, env, request)
        if browser_check is not None:
            browser_check(ports, env["D_DEMO_PASSWORD"])
        old_token = sessions["stu-cs-01"]["accessToken"]
        request("d", "POST", "/api/v1/auth/logout", "stu-cs-01", expected=204)
        request("d", "GET", "/api/v1/auth/me", token=old_token, expected=401)
        request("m3", "GET", "/api/m3/v1/me", token=old_token, expected=401)
        request("m1", "GET", "/api/v1/seats", token=old_token, expected=401, params=query)
        assert request("d", "GET", "/api/v1/auth/me", "dispatcher")["id"] == sessions["dispatcher"]["user"]["id"]
        for attempt in range(5):
            request("d", "POST", "/api/v1/auth/login", expected=401,
                    headers={"X-Forwarded-For": f"192.0.2.{attempt + 1}"},
                    json={"username": "limited-unknown", "password": "incorrect"})
        processes["d"].terminate()
        processes["d"].wait(timeout=5)
        start("d")
        request("d", "POST", "/api/v1/auth/login", expected=429,
                headers={"X-Forwarded-For": "198.51.100.1"},
                json={"username": "limited-unknown", "password": "incorrect"})
        print("PASS formal D-01 password login across D/M1/M3: role permissions, idempotent seed, hashed storage, "
              "restart/refresh, cross-role denial, repair lifecycle, D-03 inbox and D-04 audit delivery with idempotent replay, logout revocation and persistent throttling.")
    finally:
        for process in processes.values():
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        for log in logs:
            log.close()
        clear_disposable_m3_data()
        clear_test_identity_tables()


if __name__ == "__main__":
    run()
