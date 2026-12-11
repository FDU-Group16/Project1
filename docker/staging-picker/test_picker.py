"""Integration tests for the staging-only wrapper, using a disposable PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient
from services.d.identity import auth
from services.d.identity.seed import DEMO_USERS, seed_identity
from services.d.main import create_app
import staging_picker as picker


ORIGIN = "https://staging.example.test"
ROOT = Path(__file__).resolve().parents[2]
HEADERS = {"Origin": ORIGIN}


class PickerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = secrets.token_hex(24)
        args = ["docker", "run", "--rm", "-d", "--platform", "linux/amd64", "--pull", "never",
                "-p", "127.0.0.1::5432", "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_DB=picker_test", "postgres:18-alpine"]
        container = subprocess.check_output(args, env=dict(os.environ, POSTGRES_PASSWORD=pw), text=True).strip()
        cls.addClassCleanup(subprocess.run, ["docker", "rm", "-f", container], capture_output=True)
        port = subprocess.check_output(["docker", "port", container, "5432/tcp"], text=True).strip().split(":")[-1]
        dsn = f"postgresql://postgres:{pw}@127.0.0.1:{port}/picker_test"
        for _ in range(120):
            try:
                with psycopg.connect(dsn, connect_timeout=1) as conn:
                    conn.execute("CREATE SCHEMA d")
                break
            except psycopg.OperationalError:
                time.sleep(0.1)
        cls.password = secrets.token_hex(24)
        env = patch.dict(os.environ, D_DATABASE_URL=dsn, APP_ENV="staging", STAGING_PICKER_ORIGIN=ORIGIN)
        env.start()
        cls.addClassCleanup(env.stop)
        auth.db.migrate(ROOT / "services/d/migrations")
        with patch.dict(os.environ, D_DEMO_PASSWORD=cls.password, D_BOOTSTRAP_ADMIN_PASSWORD=cls.password), auth.db.connection() as conn:
            seed_identity(conn, "demo")
        with TestClient(picker.app):
            pass

    def setUp(self):
        with auth.db.connection() as conn:
            conn.execute("TRUNCATE staging_picker_grants, sessions, login_limits")
        self.client = self.browser()

    def browser(self):
        browser = TestClient(picker.app, base_url=ORIGIN, raise_server_exceptions=False)
        self.addCleanup(browser.close)
        return browser

    def activate(self, client=None, invite=None):
        return (client or self.client).post("/test/activate", json={"invite": invite or picker.invite()}, headers=HEADERS)

    def select(self, name, bearer=None, client=None):
        headers = dict(HEADERS)
        if bearer:
            headers["Authorization"] = "Bearer " + bearer
        return (client or self.client).post("/test/session", json={"username": name}, headers=headers)

    def login(self, name):
        r = self.client.post("/api/v1/auth/login", json={"username": name, "password": self.password})
        self.assertEqual(r.status_code, 200)
        return r.json()["accessToken"]

    def me(self, value):
        return self.client.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + value})

    def test_main_and_anonymous_or_ordinary_users_cannot_delegate_shared_roles(self):
        main = TestClient(create_app(), base_url=ORIGIN)
        for path, data in [("/test/session", {"username": "sysadmin"}), ("/test/activate", {"invite": "sample"})]:
            self.assertEqual(main.post(path, json=data, headers=HEADERS).status_code, 404)
        self.assertEqual(self.select("sysadmin").status_code, 403)
        for who in ("stu-cs-01", "admin"):
            token = self.login(who)
            self.assertEqual(self.select("sysadmin", token).status_code, 403)
            self.assertEqual(self.me(token).status_code, 200)

    def test_invite_cli_concurrent_consumption_and_cookie_are_separate_from_d_bearers(self):
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(Path(__file__).parent), str(ROOT)]))
        result = subprocess.run([sys.executable, "-m", "staging_picker", "invite"], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        invite = result.stdout.strip()
        self.assertRegex(invite, r"^invite\.[A-Za-z0-9_-]{43}$")
        self.assertEqual(self.me(invite).status_code, 401)
        first, second = self.browser(), self.browser()
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda c: self.activate(c, invite), [first, second]))
        self.assertEqual(sorted(r.status_code for r in replies), [204, 403])
        index = next(i for i, r in enumerate(replies) if r.status_code == 204)
        cookie = replies[index].headers["set-cookie"].lower()
        for field in ("httponly", "samesite=strict", "secure", "path=/test"):
            self.assertIn(field, cookie)
        grant = [first, second][index].cookies.get(picker.COOKIE)
        self.assertEqual(self.me(grant).status_code, 401)
        self.assertEqual(self.activate(self.client, grant).status_code, 403)
        self.assertEqual(self.activate(self.client, invite).status_code, 403)
        with auth.db.connection() as conn:
            row = conn.execute("SELECT grant_digest,invite_digest FROM staging_picker_grants").fetchone()
            self.assertIsNone(row["invite_digest"])
            self.assertEqual(row["grant_digest"], picker.choice_digest("grant", grant))

    def test_all_demo_roles_switch_atomically_and_get_actual_shared_permissions(self):
        self.assertEqual(self.activate().status_code, 204)
        previous = None
        for name, _, _, _, roles in DEMO_USERS:
            result = self.select(name)
            self.assertEqual(result.status_code, 200, name)
            session = result.json()
            self.assertEqual(result.headers["cache-control"], "no-store")
            self.assertEqual(session["user"]["username"], name)
            self.assertEqual({r["code"] for r in session["user"]["roles"]}, set(roles))
            self.assertEqual(self.me(session["accessToken"]).json(), session["user"])
            if previous:
                self.assertEqual(self.me(previous).status_code, 401)
            previous = session["accessToken"]
        self.assertEqual(self.select("admin").status_code, 403)
        self.assertEqual(self.select("unlisted-user").status_code, 403)
        self.assertEqual(self.me(previous).status_code, 200)
        with auth.db.connection() as conn:
            expires = conn.execute("""SELECT s.expires_at AS session_expiry,g.expires_at AS grant_expiry
                FROM sessions s JOIN staging_picker_grants g ON g.last_session_digest=s.token_digest""").fetchone()
            self.assertLessEqual(expires["session_expiry"], expires["grant_expiry"])
            self.assertLessEqual(expires["grant_expiry"] - picker.utcnow(), timedelta(hours=2))

    def test_new_invitation_and_concurrent_switches_leave_one_active_test_session(self):
        self.assertEqual(self.activate().status_code, 204)
        old = self.select("sysadmin").json()["accessToken"]
        normal = TestClient(create_app(), base_url=ORIGIN)
        self.assertEqual(normal.get("/api/v1/users", headers={"Authorization": "Bearer " + old}).status_code, 200)
        previous_cookie = self.client.cookies.get(picker.COOKIE)
        self.assertEqual(self.activate().status_code, 204)
        self.assertEqual(self.me(old).status_code, 200)
        retired = self.browser()
        retired.cookies.set(picker.COOKIE, previous_cookie, domain="staging.example.test", path="/test")
        self.assertEqual(self.select("sysadmin", client=retired).status_code, 403)
        other = self.browser()
        other.cookies.update(self.client.cookies)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda c: self.select("stu-cs-01", client=c), (self.client, other)))
        self.assertEqual([r.status_code for r in results], [200, 200])
        tokens = [r.json()["accessToken"] for r in results]
        self.assertEqual(sorted(self.me(token).status_code for token in tokens), [200, 401])
        self.assertEqual(self.me(old).status_code, 401)
        with auth.db.connection() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM sessions WHERE revoked_at IS NULL").fetchone()["n"], 1)

    def test_csrf_expiry_and_unconfigured_origin_preserve_the_current_identity(self):
        invite = picker.invite()
        for headers in ({}, {"Origin": "https://untrusted.example"}, dict(HEADERS, **{"Sec-Fetch-Site": "cross-site"})):
            result = self.client.post("/test/activate", json={"invite": invite}, headers=headers)
            self.assertEqual(result.status_code, 403)
        self.assertEqual(self.activate(invite=invite).status_code, 204)
        old = self.select("stu-cs-01").json()["accessToken"]
        for headers in ({}, {"Origin": "https://untrusted.example"}):
            self.assertEqual(self.client.post("/test/session", json={"username":"sysadmin"}, headers=headers).status_code, 403)
        with auth.db.connection() as conn:
            conn.execute("UPDATE staging_picker_grants SET expires_at=now()-interval '1 second'")
        self.assertEqual(self.select("sysadmin").status_code, 403)
        self.assertEqual(self.me(old).status_code, 200)
        for value in ("", "http://public.example.test"):
            with patch.dict(os.environ, STAGING_PICKER_ORIGIN=value), TestClient(picker.app) as client:
                self.assertEqual(client.get("/api/v1/auth/context").status_code, 200)
                self.assertEqual(self.select("sysadmin").status_code, 503)
        expired = picker.invite()
        with auth.db.connection() as conn:
            conn.execute("UPDATE staging_picker_grants SET expires_at=now()-interval '1 second'")
        self.assertEqual(self.activate(invite=expired).status_code, 403)

    def test_only_a_formal_privileged_demo_sysadmin_can_bootstrap_and_cannot_delegate_again(self):
        formal = self.login("sysadmin")
        with auth.db.connection() as conn:
            conn.execute("DELETE FROM role_permissions WHERE role_code='SYS_ADMIN' AND permission='role:manage'")
        try:
            self.assertEqual(self.select("stu-cs-01", formal).status_code, 403)
            self.assertEqual(self.me(formal).status_code, 200)
        finally:
            with auth.db.connection() as conn:
                conn.execute("INSERT INTO role_permissions(role_code,permission) VALUES('SYS_ADMIN','role:manage')")
        response = self.select("sysadmin", formal)
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(self.client.cookies.get(picker.COOKIE))
        issued = response.json()["accessToken"]
        self.assertEqual(self.me(formal).status_code, 401)
        self.assertEqual(self.select("teacher-cs", issued, self.browser()).status_code, 403)
        self.assertEqual(self.me(issued).status_code, 200)
        self.assertEqual(self.select("teacher-cs", issued).status_code, 200)

    def test_audit_or_target_failure_does_not_revoke_existing_session(self):
        self.assertEqual(self.activate().status_code, 204)
        old = self.select("stu-cs-01").json()["accessToken"]
        with auth.db.connection() as conn:
            conn.execute("UPDATE users SET status='DISABLED' WHERE username='sysadmin'")
        try:
            self.assertEqual(self.select("sysadmin").status_code, 403)
        finally:
            with auth.db.connection() as conn:
                conn.execute("UPDATE users SET status='ACTIVE' WHERE username='sysadmin'")
        self.assertEqual(self.me(old).status_code, 200)
        with auth.db.connection() as conn:
            conn.execute("""CREATE FUNCTION reject_select() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN RAISE EXCEPTION 'test audit failure'; END $$""")
            conn.execute("""CREATE TRIGGER reject_select BEFORE INSERT ON audit_events FOR EACH ROW
                WHEN (NEW.action='d.staging_picker.select') EXECUTE FUNCTION reject_select()""")
        try:
            self.assertEqual(self.select("teacher-cs").status_code, 500)
            self.assertEqual(self.me(old).status_code, 200)
            with auth.db.connection() as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM sessions").fetchone()["n"], 1)
        finally:
            with auth.db.connection() as conn:
                conn.execute("DROP TRIGGER reject_select ON audit_events")
                conn.execute("DROP FUNCTION reject_select()")


if __name__ == "__main__":
    unittest.main(verbosity=2)
