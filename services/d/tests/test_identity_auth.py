"""D-01 HTTP acceptance with real PostgreSQL, a controllable clock and synthetic users."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path
import secrets
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from services.d.identity import auth, security
from services.d.main import create_app


class IdentityPasswordTests(unittest.TestCase):
    def test_D_01_01_AC7_independent_salt_and_reference_derivation(self):
        password = secrets.token_urlsafe(24)
        salt, derived = security.password_record(password)
        salt2, _ = security.password_record(password)
        self.assertEqual(len(salt), 32)
        self.assertNotEqual(salt, salt2)
        self.assertTrue(derived == hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000))


@unittest.skipUnless(os.getenv("TEST_D_DATABASE_URL"), "Requires disposable PostgreSQL TEST_D_DATABASE_URL")
class IdentityApiTests(unittest.TestCase):
    def setUp(self):
        url = os.environ["TEST_D_DATABASE_URL"]
        self.assertIn("test", conninfo_to_dict(url)["dbname"].lower())
        env = patch.dict(os.environ, D_DATABASE_URL=url, APP_ENV="test",
                         D_SESSION_TTL_MINUTES="120", D_M3_TOKEN=secrets.token_urlsafe(32))
        env.start()
        self.addCleanup(env.stop)
        self.now = datetime(2040, 2, 3, 8, tzinfo=timezone.utc)
        clock = patch.object(auth, "utcnow", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        auth.db.migrate(Path(__file__).parents[1] / "migrations")
        self.clear()
        self.addCleanup(self.clear)
        self.password = secrets.token_urlsafe(32)
        with auth.db.connection() as conn:
            conn.execute("INSERT INTO departments(code,name) VALUES ('CS','计算机'),('EE','电子') ON CONFLICT (code) DO NOTHING")
            for role, permission in [("STUDENT", "seat:reserve"), ("OPS_ADMIN", "operations:read"),
                                     ("TECH", "repair:work"), ("DISPATCH", "repair:dispatch")]:
                conn.execute("INSERT INTO roles(code,name) VALUES (%s,%s)", (role, role))
                conn.execute("INSERT INTO role_permissions VALUES (%s,%s)", (role, permission))
            conn.execute("INSERT INTO role_permissions VALUES ('OPS_ADMIN','seat:reserve')")
            for name, role, department in [("stu-cs-01", "STUDENT", "CS"), ("dispatcher", "DISPATCH", "CS"),
                                          ("tech-01", "TECH", "EE"), ("tech-02", "TECH", "EE")]:
                salt, derived = security.password_record(self.password)
                conn.execute("""INSERT INTO users(id,username,display_name,department_id,user_type,email,
                                password_salt,password_hash,password_iterations)
                                VALUES (%s,%s,%s,%s,'STAFF',%s,%s,%s,600000)""",
                             (name, name, name, department, name + "@example.edu", salt, derived))
                conn.execute("INSERT INTO user_roles VALUES (%s,%s)", (name, role))
        self.client = TestClient(create_app())
        self.addCleanup(self.client.close)

    @staticmethod
    def clear():
        with auth.db.connection() as conn:
            conn.execute("TRUNCATE users, roles, login_limits CASCADE")

    def login(self, username="stu-cs-01", password=None):
        return self.client.post("/api/v1/auth/login", json={
            "username": username, "password": self.password if password is None else password})

    def bearer(self, username="stu-cs-01"):
        result = self.login(username)
        self.assertEqual(result.status_code, 200, result.text)
        return {"Authorization": "Bearer " + result.json()["accessToken"]}

    def test_D_01_01_AC1_AC5_login_context_session_and_storage(self):
        self.assertEqual(self.client.get("/api/v1/auth/context").json(), {"mode": "password"})
        response = self.login("STU-CS-01")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        result = response.json()
        user, token = result["user"], result["accessToken"]
        self.assertEqual(user["permissions"], ["seat:reserve"])
        self.assertEqual(user["username"], "stu-cs-01")
        self.assertEqual(user["roles"], [{"code": "STUDENT", "name": "STUDENT"}])
        self.assertEqual(user["sessionExpiresAt"], result["expiresAt"])
        me = self.client.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + token})
        self.assertEqual(me.json(), user)
        with auth.db.connection() as conn:
            data = conn.execute("SELECT * FROM sessions").fetchone()
            self.assertTrue(bytes(data["token_digest"]) == hashlib.sha256(token.encode()).digest())
            self.assertNotIn(token, repr(data))
            account = conn.execute("SELECT * FROM users WHERE id=%s", (user["id"],)).fetchone()
            self.assertNotIn(self.password, repr(account))
        self.assertFalse({"password_salt", "password_hash", "token_digest"} & set(user))

    def test_D_01_01_AC2_AC4_identical_public_failures(self):
        bad, unknown = self.login(password=secrets.token_urlsafe()), self.login("unknown")
        with auth.db.connection() as conn:
            conn.execute("UPDATE users SET status='DISABLED' WHERE username='stu-cs-01'")
        disabled = self.login()
        self.assertEqual([x.status_code for x in (bad, unknown, disabled)], [401, 401, 401])
        self.assertEqual(disabled.content, unknown.content)
        self.assertEqual(unknown.content, bad.content)
        self.assertEqual(bad.json()["code"], "AUTH_INVALID_CREDENTIALS")

    def test_D_01_01_AC4_auth_audit_outcomes_and_logout_replay(self):
        with auth.db.connection() as conn:
            since = conn.execute("SELECT clock_timestamp() AS t").fetchone()["t"]
        session = self.login().json()
        headers = {"Authorization": "Bearer " + session["accessToken"]}
        for _ in range(2):
            self.assertEqual(self.client.post("/api/v1/auth/logout", headers=headers).status_code, 204)
        wrong = secrets.token_urlsafe(24)
        self.assertEqual(self.login(password=wrong).status_code, 401)
        self.assertEqual(self.login("unknown").status_code, 401)
        with auth.db.connection() as conn:
            conn.execute("UPDATE users SET status='DISABLED' WHERE id='stu-cs-01'")
        self.assertEqual(self.login().status_code, 401)
        with auth.db.connection() as conn:
            rows = conn.execute("""
                SELECT actor_type, actor_id, target_id, action, result, detail
                FROM audit_events WHERE source_system='D' AND action IN ('d.auth.login','d.auth.logout')
                AND received_at >= %s ORDER BY received_at
            """, (since,)).fetchall()
        self.assertEqual([(r["action"], r["result"], r["detail"].get("reason")) for r in rows], [
            ("d.auth.login", "SUCCESS", None), ("d.auth.logout", "SUCCESS", None),
            ("d.auth.login", "FAILURE", "BAD_PASSWORD"), ("d.auth.login", "FAILURE", "UNKNOWN_USER"),
            ("d.auth.login", "FAILURE", "DISABLED"),
        ])
        self.assertEqual([(r["actor_type"], r["actor_id"]) for r in rows[:2]], [("USER", "stu-cs-01")] * 2)
        self.assertEqual(rows[-1]["target_id"], session["user"]["id"])
        for secret in (session["accessToken"], self.password, wrong):
            self.assertFalse(secret in repr(rows), "An authentication credential reached the audit log")

    def test_D_01_01_AC3_AC7_failures_lock_from_fifth_and_unknowns_count(self):
        for _ in range(5):
            self.assertEqual(self.login().status_code, 200)
        for _ in range(4):
            self.assertEqual(self.login(password="incorrect").status_code, 401)
            self.assertEqual(self.login("unknown").status_code, 401)
        self.now += timedelta(minutes=14)
        with auth.db.connection() as conn:
            since = conn.execute("SELECT clock_timestamp() AS t").fetchone()["t"]
        for user in ("stu-cs-01", "unknown"):
            self.assertEqual(self.login(user, "incorrect").status_code, 401)
            locked = self.login(user)
            self.assertEqual(locked.status_code, 429)
            self.assertEqual(locked.json()["code"], "AUTH_RATE_LIMITED")
            self.assertEqual(locked.headers["Retry-After"], "900")
        with auth.db.connection() as conn:
            reasons = conn.execute("""
                SELECT detail->>'reason' AS reason FROM audit_events
                WHERE action='d.auth.login' AND result='FAILURE' AND received_at >= %s ORDER BY received_at
            """, (since,)).fetchall()
        self.assertEqual([r["reason"] for r in reasons],
                         ["BAD_PASSWORD", "RATE_LIMITED", "UNKNOWN_USER", "RATE_LIMITED"])
        self.now += timedelta(minutes=15) - timedelta(seconds=1)
        self.assertEqual(self.login().headers["Retry-After"], "1")
        self.now += timedelta(seconds=1)
        self.assertEqual(self.login().status_code, 200)

    def test_D_01_01_R3_ip_window_and_concurrent_failures(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            statuses = list(pool.map(lambda _: self.login("unknown").status_code, range(8)))
        self.assertEqual(sorted(statuses), [401] * 5 + [429] * 3)
        for i in range(12):
            self.assertEqual(self.login("unknown" + str(i)).status_code, 401)
        with auth.db.connection() as conn:
            since = conn.execute("SELECT clock_timestamp() AS t").fetchone()["t"]
        self.assertEqual(self.login().headers["Retry-After"], "60")
        with auth.db.connection() as conn:
            rows = conn.execute("""
                SELECT detail FROM audit_events WHERE action='d.auth.login'
                AND result='FAILURE' AND received_at >= %s
            """, (since,)).fetchall()
        self.assertEqual([r["detail"]["reason"] for r in rows], ["RATE_LIMITED"])
        self.now += timedelta(minutes=1)
        self.assertEqual(self.login().status_code, 200)

    def test_D_01_02_AC1_AC2_D_01_03_AC1_session_expiry_and_revocation(self):
        bearer = self.bearer()
        other = self.bearer()
        self.assertEqual(self.client.post("/api/v1/auth/logout", headers=bearer).status_code, 204)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=bearer).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/auth/logout", headers=bearer).status_code, 204)
        self.now += timedelta(minutes=119)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=other).status_code, 200)
        self.now += timedelta(minutes=1)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=other).status_code, 401)

    def test_D_01_02_AC4_effective_permissions_on_next_request(self):
        bearer = self.bearer()
        with auth.db.connection() as conn:
            conn.execute("INSERT INTO user_roles VALUES ('stu-cs-01','OPS_ADMIN')")
        me = self.client.get("/api/v1/auth/me", headers=bearer)
        self.assertEqual(me.json()["permissions"], ["operations:read", "seat:reserve"])
        with auth.db.connection() as conn:
            conn.execute("DELETE FROM user_roles WHERE role_code='OPS_ADMIN'")
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=bearer).json()["permissions"], ["seat:reserve"])

    def test_D_01_08_AC1_AC2_AC3_D_01_09_AC1_AC2_directory_scope(self):
        student = self.bearer()
        dispatcher = self.bearer("dispatcher")
        service = {"Authorization": "Bearer " + os.environ["D_M3_TOKEN"]}
        with auth.db.connection() as conn:
            conn.execute("UPDATE users SET status='DISABLED' WHERE id='tech-02'")
        url = "/internal/v1/users"
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.get(url, headers=student).status_code, 401)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=service).status_code, 401)
        self.assertEqual(self.client.get(url + "/tech-02", headers=service).status_code, 404)
        self.assertEqual(self.client.get(url + "/tech-01", headers=service).json(), {
            "id": "tech-01", "displayName": "tech-01", "status": "ACTIVE", "departmentId": "EE",
            "email": "tech-01@example.edu"})
        rows = self.client.get(url, params={"permission": "repair:work", "departmentId": "EE"}, headers=service)
        self.assertEqual(rows.json()["items"], [{"id": "tech-01", "displayName": "tech-01",
                                                "departmentId": "EE", "permissions": ["repair:work"]}])
        self.assertEqual(self.client.get(url, params={"permission": "repair:work", "departmentId": "CS"},
                                         headers=service).json()["items"], [])
        roster = "/api/v1/repair-technicians"
        self.assertEqual(self.client.get(roster, headers=student).status_code, 403)
        self.assertEqual([u["id"] for u in self.client.get(roster, headers=dispatcher).json()["items"]], ["tech-01"])
