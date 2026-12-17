"""Run with .venv/bin/python -m unittest discover -s docker/role-sandbox -p test_sessions.py."""
from datetime import timedelta
import os
from pathlib import Path
import secrets
import subprocess
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import psycopg
from psycopg import sql

import sandbox_app
from services.d.identity import auth
from services.d.identity.seed import DEMO_USERS, seed_identity
from services.d.main import create_app
from services.platform import Problem


class SandboxSessions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # This suite owns an empty, local PostgreSQL server; never use a supplied database.
        secret = secrets.token_hex(24)
        docker = ["docker", "run", "--rm", "-d", "--platform", "linux/amd64", "--pull", "never", "-p", "127.0.0.1::5432",
                  "-e", "POSTGRES_PASSWORD", "postgres:18-alpine"]
        container = subprocess.check_output(docker, text=True, env=dict(os.environ, POSTGRES_PASSWORD=secret)).strip()
        cls.addClassCleanup(subprocess.run, ["docker", "rm", "-f", container], capture_output=True)
        port = subprocess.check_output(["docker", "port", container, "5432/tcp"], text=True).strip().split(":")[-1]
        base = f"@127.0.0.1:{port}/"
        admin = f"postgresql://postgres:{secret}" + base
        cls.dbname = "campus_demo_d"
        cls.owner_dsn = admin + cls.dbname
        role = "campus_demo_d_app"
        role_password = secrets.token_hex(24)
        for _ in range(100):
            try:
                with psycopg.connect(admin + "postgres", connect_timeout=1):
                    break
            except psycopg.OperationalError:
                time.sleep(0.2)
        with psycopg.connect(admin + "postgres", autocommit=True) as conn:
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role), sql.Literal(role_password)))
            conn.execute("CREATE DATABASE campus_demo_d")
            conn.execute("CREATE DATABASE ordinary_fixture")
        cls.sandbox_dsn = f"postgresql://{role}:{role_password}" + base + cls.dbname
        cls.ordinary_dsn = f"postgresql://{role}:{role_password}" + base + "ordinary_fixture"
        for name in (cls.dbname, "ordinary_fixture"):
            with psycopg.connect(admin + name) as conn:
                conn.execute("CREATE SCHEMA d AUTHORIZATION campus_demo_d_app")
        cls.set_marker(True)
        cls.demo_password = secrets.token_urlsafe(24)
        env = patch.dict(os.environ, APP_ENV="demo-sandbox", D_IDENTITY_URL="http://d-api:3104",
                         D_DATABASE_URL=cls.sandbox_dsn)
        env.start()
        cls.addClassCleanup(env.stop)
        with patch.dict(os.environ, D_DEMO_PASSWORD=cls.demo_password,
                        D_BOOTSTRAP_ADMIN_PASSWORD=secrets.token_urlsafe(24)):
            for dsn in (cls.sandbox_dsn, cls.ordinary_dsn):
                with patch.dict(os.environ, D_DATABASE_URL=dsn):
                    auth.db.migrate(Path(__file__).resolve().parents[2] / "services/d/migrations")
                    with auth.db.connection() as conn:
                        seed_identity(conn, "demo")
        cls.client = TestClient(sandbox_app.app, raise_server_exceptions=False)
        cls.client.__enter__()
        cls.addClassCleanup(cls.client.__exit__, None, None, None)

    @classmethod
    def set_marker(cls, enabled):
        marker = "project1:public-demo-sandbox:d:v1" if enabled else None
        with psycopg.connect(cls.owner_dsn) as conn:
            conn.execute(sql.SQL("COMMENT ON DATABASE campus_demo_d IS {}").format(sql.Literal(marker)))

    def setUp(self):
        with auth.db.connection() as conn:
            conn.execute("DELETE FROM login_limits")
            conn.execute("DELETE FROM sessions")

    @staticmethod
    def bearer(token):
        return {"Authorization": "Bearer " + token}

    def select(self, name, old=None):
        return self.client.post("/test/session", json={"username": name}, headers=self.bearer(old) if old else {})

    def test_all_14_real_sandbox_identities_have_scoped_permissions_and_previous_token_is_revoked(self):
        previous = None
        for name, _, _, _, role_codes in DEMO_USERS:
            result = self.select(name, previous)
            self.assertEqual(result.status_code, 200, name)
            self.assertEqual(result.headers["cache-control"], "no-store")
            body = result.json()
            user = body["user"]
            self.assertEqual(name, user["username"])
            self.assertEqual({r["code"] for r in user["roles"]}, set(role_codes))
            self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.bearer(body["accessToken"])).json(), user)
            if previous:
                self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.bearer(previous)).status_code, 401)
            previous = body["accessToken"]
        with auth.db.connection() as conn:
            active = conn.execute("SELECT created_at,expires_at FROM sessions WHERE revoked_at IS NULL").fetchall()
            self.assertEqual(len(active), 1)
            self.assertEqual(active[0]["expires_at"] - active[0]["created_at"], timedelta(minutes=15))
            audit = conn.execute("SELECT actor_type,detail FROM audit_events WHERE action='d.sandbox.select' ORDER BY occurred_at DESC LIMIT 1").fetchone()
            self.assertEqual(audit, {"actor_type": "USER", "detail": {"username": "sysadmin"}})
        self.assertEqual(self.client.post("/api/v1/auth/logout", headers=self.bearer(previous)).status_code, 204)
        self.assertEqual(self.select("stu-cs-01", previous).status_code, 200)

    def test_two_visitors_share_demo_changes_and_keep_independent_sessions(self):
        student = self.select("stu-cs-01").json()
        admin = self.select("sysadmin").json()
        path = "/api/v1/users/" + student["user"]["id"]
        student_headers = self.bearer(student["accessToken"])
        admin_headers = self.bearer(admin["accessToken"])
        old_name = student["user"]["displayName"]
        update = self.client.patch(path, json={"displayName": "Shared demo tester"}, headers=admin_headers)
        self.assertEqual(update.status_code, 200)
        try:
            me = self.client.get("/api/v1/auth/me", headers=student_headers)
            self.assertEqual(me.json()["displayName"], "Shared demo tester")
        finally:
            restore = self.client.patch(path, json={"displayName": old_name}, headers=admin_headers)
            self.assertEqual(restore.status_code, 200)
        self.assertEqual(self.select("teacher-cs", admin["accessToken"]).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=student_headers).status_code, 200)

    def test_disabled_unknown_initial_admin_and_client_asserted_roles_cannot_be_selected(self):
        old = self.select("stu-cs-01").json()["accessToken"]
        with auth.db.connection() as conn:
            conn.execute("UPDATE users SET status='DISABLED' WHERE username='sysadmin'")
        try:
            for name in ("sysadmin", "admin", "not-a-demo-user"):
                self.assertEqual(self.select(name, old).status_code, 403)
            self.assertEqual(self.client.post("/test/session", json={"username": "stu-cs-01", "roles": ["SYS_ADMIN"]}).status_code, 422)
            self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.bearer(old)).status_code, 200)
        finally:
            with auth.db.connection() as conn:
                conn.execute("UPDATE users SET status='ACTIVE' WHERE username='sysadmin'")

    def test_audit_failure_rolls_back_both_issue_and_revocation(self):
        old = self.select("stu-cs-01").json()["accessToken"]
        with auth.db.connection() as conn:
            conn.execute("""CREATE FUNCTION stop_selection() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN RAISE EXCEPTION 'fixture audit unavailable'; END $$""")
            conn.execute("""CREATE TRIGGER stop_selection BEFORE INSERT ON audit_events
                FOR EACH ROW WHEN (NEW.action='d.sandbox.select') EXECUTE FUNCTION stop_selection()""")
        try:
            self.assertEqual(self.select("sysadmin", old).status_code, 500)
            self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.bearer(old)).status_code, 200)
            with auth.db.connection() as conn:
                self.assertEqual(conn.execute("SELECT count(*) AS n FROM sessions").fetchone()["n"], 1)
        finally:
            with auth.db.connection() as conn:
                conn.execute("DROP TRIGGER stop_selection ON audit_events")
                conn.execute("DROP FUNCTION stop_selection()")

    def test_normal_app_has_no_selector_and_neither_database_accepts_the_other_token(self):
        token = self.select("sysadmin").json()["accessToken"]
        ordinary = TestClient(create_app())
        self.assertEqual(ordinary.post("/test/session", json={"username": "sysadmin"}).status_code, 404)
        with patch.dict(os.environ, APP_ENV="production", D_DATABASE_URL=self.ordinary_dsn):
            self.assertEqual(ordinary.post("/test/session", json={"username": "sysadmin"}).status_code, 404)
            self.assertEqual(ordinary.get("/api/v1/auth/me", headers=self.bearer(token)).status_code, 401)
            formal = ordinary.post("/api/v1/auth/login", json={"username": "sysadmin", "password": self.demo_password})
            self.assertEqual(formal.status_code, 200)
        formal_token = formal.json()["accessToken"]
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.bearer(formal_token)).status_code, 401)
        self.assertEqual(self.select("stu-cs-01", formal_token).status_code, 200)
        with patch.dict(os.environ, D_DATABASE_URL=self.ordinary_dsn):
            self.assertEqual(self.select("sysadmin").status_code, 503)
            self.assertEqual(ordinary.get("/api/v1/auth/me", headers=self.bearer(formal_token)).status_code, 200)

    def test_lifespan_and_selection_require_correct_database_role_marker_and_environment(self):
        for config in ({"APP_ENV": "production"}, {"D_IDENTITY_URL": "http://ordinary.invalid"},
                       {"D_DATABASE_URL": self.ordinary_dsn}, {"D_DATABASE_URL": self.owner_dsn}):
            with self.subTest(keys=list(config)), patch.dict(os.environ, config):
                self.assertEqual(self.select("sysadmin").status_code, 503)
                with self.assertRaises(Problem), TestClient(sandbox_app.app):
                    pass
        with self.assertRaises(psycopg.errors.InsufficientPrivilege), auth.db.connection() as conn:
            conn.execute("COMMENT ON DATABASE campus_demo_d IS 'altered'")
        self.set_marker(False)
        try:
            self.assertEqual(self.select("sysadmin").status_code, 503)
            with self.assertRaises(Problem), TestClient(sandbox_app.app):
                pass
        finally:
            self.set_marker(True)

    def test_rate_limit_preserves_old_token_and_carries_retry_after(self):
        old = self.select("stu-cs-01").json()["accessToken"]
        with auth.db.connection() as conn:
            conn.execute("UPDATE login_limits SET attempts=array_fill(now(), ARRAY[60]) WHERE bucket LIKE 'sandbox:%'")
        result = self.select("sysadmin", old)
        self.assertEqual(result.status_code, 429)
        self.assertGreater(int(result.headers["Retry-After"]), 0)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.bearer(old)).status_code, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
