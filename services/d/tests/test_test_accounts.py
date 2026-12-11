"""D-01 cutover checks for deployments that still have legacy account tables.

The identity auth, admin and seed suites cover current business rules. These
tests exercise pre-cutover credentials, a fresh app process and seed recovery.
"""
import os
from pathlib import Path
import secrets
import stat
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from services.d.identity.security import new_token, password_record, token_digest
from services.d.identity.seed import seed_identity
from services.d.main import create_app
from services.platform import Database


class IdentityCutoverConfigurationTests(unittest.TestCase):
    def test_D_01_01_production_login_context_and_invalid_input_are_private(self):
        with patch.dict(os.environ, APP_ENV="production", D_USE_DEV_IDENTITY="0", D_DATABASE_URL=""):
            with TestClient(create_app()) as client:
                context = client.get("/api/v1/auth/context")
                self.assertEqual(context.json(), {"mode": "password"})
                self.assertEqual(context.headers["cache-control"], "no-store")
                password = secrets.token_urlsafe(24)
                for payload in ({"username": "student", "password": password, "role": "admin"},
                                {"username": False, "password": password}, {"username": "student", "password": ""}):
                    response = client.post("/api/v1/auth/login", json=payload)
                    self.assertEqual(response.status_code, 422)
                    self.assertTrue(password not in response.text)
                    self.assertEqual(response.headers["cache-control"], "no-store")


@unittest.skipUnless(os.getenv("TEST_D_DATABASE_URL"), "Requires disposable PostgreSQL TEST_D_DATABASE_URL")
class IdentityCutoverPostgresTests(unittest.TestCase):
    def setUp(self):
        url = os.environ["TEST_D_DATABASE_URL"]
        self.assertIn("test", conninfo_to_dict(url)["dbname"].lower())
        temporary = tempfile.TemporaryDirectory(prefix="d01-cutover-")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.admin_password = secrets.token_urlsafe(32)
        env = patch.dict(os.environ, D_DATABASE_URL=url, D_BOOTSTRAP_ADMIN_PASSWORD=self.admin_password,
                         D_DEMO_PASSWORD="", D_USE_DEV_IDENTITY="0", APP_ENV="test", HOME=temporary.name)
        env.start()
        self.addCleanup(env.stop)
        self.db = Database("d")
        self.db.migrate(Path(__file__).parents[1] / "migrations")
        self.clear()
        self.addCleanup(self.clear)

    def clear(self):
        with self.db.connection() as conn:
            conn.execute("TRUNCATE test_accounts, departments, users, roles, login_limits CASCADE")

    def test_D_01_01_old_login_and_session_rejected_after_cutover(self):
        # Migration 002 remains in the database of an upgraded deployment.
        password = secrets.token_urlsafe(24)
        old_token = new_token()
        salt, digest = password_record(password)
        with self.db.connection() as conn:
            conn.execute("""
                INSERT INTO test_accounts(id, username, display_name, permissions, password_salt,
                    password_hash, password_iterations, created_at, expires_at)
                VALUES ('legacy-student','m3-student','旧报修人', ARRAY['repair:report'], %s,%s,600000,
                        now(),now()+interval '1 day')
            """, (salt, digest))
            conn.execute("""
                INSERT INTO test_sessions(token_digest, account_id, created_at, expires_at)
                VALUES (%s,'legacy-student',now(),now()+interval '1 hour')
            """, (token_digest(old_token),))
            seed_identity(conn, "prod")

        with TestClient(create_app()) as client:
            response = client.post("/api/v1/auth/login", json={"username": "m3-student", "password": password})
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json()["code"], "AUTH_INVALID_CREDENTIALS")
            self.assertEqual(client.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + old_token}).status_code, 401)
            formal = client.post("/api/v1/auth/login", json={"username": "admin", "password": self.admin_password})
            self.assertEqual(formal.status_code, 200)
            session = formal.json()
            self.assertFalse(session["user"]["testAccount"])
        headers = {"Authorization": "Bearer " + session["accessToken"]}
        with TestClient(create_app()) as restarted:
            self.assertEqual(restarted.get("/api/v1/auth/me", headers=headers).json(), session["user"])
            self.assertEqual(restarted.post("/api/v1/auth/logout", headers=headers).status_code, 204)
        with TestClient(create_app()) as restarted:
            self.assertEqual(restarted.get("/api/v1/auth/me", headers=headers).status_code, 401)

    def test_D_01_10_AC1_first_run_rollback_reuses_private_demo_password(self):
        with self.assertRaisesRegex(RuntimeError, "abort before commit"):
            with self.db.connection() as conn:
                seed_identity(conn, "demo")
                raise RuntimeError("abort before commit")
        path = self.home / ".campus-resource/demo-password"
        password = path.read_text().strip()
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        with self.db.connection() as conn:
            self.assertIsNone(conn.execute("SELECT id FROM users LIMIT 1").fetchone())
            seed_identity(conn, "demo")
        self.assertTrue(path.read_text().strip() == password)
        with TestClient(create_app()) as client:
            response = client.post("/api/v1/auth/login", json={"username": "stu-cs-01", "password": password})
            self.assertEqual(response.status_code, 200)
            self.assertIn("repair:report", response.json()["user"]["permissions"])
