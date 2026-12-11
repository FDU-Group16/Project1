"""Verify D-01-10 against transactional, rolled-back data in disposable PostgreSQL."""

from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import secrets
import stat
import tempfile
import unittest
from unittest.mock import patch

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

from services.d.identity.catalog import PERMISSIONS
from services.d.identity.security import matches, password_record
from services.d.identity.seed import seed_identity
from services.platform import Database


@unittest.skipUnless(os.getenv("TEST_D_DATABASE_URL"), "Requires disposable PostgreSQL TEST_D_DATABASE_URL")
class IdentitySeedTests(unittest.TestCase):
    def setUp(self):
        url = os.environ["TEST_D_DATABASE_URL"]
        self.assertIn("test", conninfo_to_dict(url)["dbname"].lower())
        with patch.dict(os.environ, D_DATABASE_URL=url):
            Database("d").migrate(Path(__file__).parents[1] / "migrations")
        self.db = psycopg.connect(url, row_factory=dict_row)
        self.addCleanup(self.db.close)  # rolls back the fixture, including TRUNCATE
        self.db.execute("SET search_path TO d")
        self.db.execute("TRUNCATE departments, users, roles CASCADE")
        self.home = tempfile.TemporaryDirectory(prefix="identity-seed-")
        self.addCleanup(self.home.cleanup)
        environment = patch.dict(os.environ, HOME=self.home.name, APP_ENV="test",
                                 D_BOOTSTRAP_ADMIN_PASSWORD=secrets.token_urlsafe(32),
                                 D_DEMO_PASSWORD=secrets.token_urlsafe(32))
        environment.start()
        self.addCleanup(environment.stop)

    def test_D_01_10_AC1_demo_catalog_and_admin_edits_survive_repeated_seeding(self):
        seed_identity(self.db, "demo")
        counts = self.db.execute("""
            SELECT (SELECT count(*) FROM users) AS users, (SELECT count(*) FROM roles) AS roles,
                   (SELECT count(*) FROM departments) AS departments
        """).fetchone()
        self.assertEqual(counts, {"users": 15, "roles": 10, "departments": 4})
        permissions = {row["permission"] for row in
                       self.db.execute("SELECT DISTINCT permission FROM role_permissions")}
        self.assertEqual(permissions, set(PERMISSIONS))
        roles = {row["role_code"] for row in self.db.execute("""
            SELECT role_code FROM user_roles JOIN users ON users.id=user_roles.user_id
            WHERE username='approver-cs'
        """)}
        self.assertEqual(roles, {"TEACHER", "DEPT_APPROVER"})

        salt, digest = password_record(secrets.token_urlsafe(32))
        self.db.execute("UPDATE users SET password_salt=%s,password_hash=%s WHERE username='admin'",
                        (salt, digest))
        self.db.execute("DELETE FROM role_permissions WHERE role_code='STUDENT' AND permission='seat:reserve'")
        self.db.execute("""
            DELETE FROM user_roles WHERE role_code='TEACHER' AND user_id =
            (SELECT id FROM users WHERE username='approver-cs')
        """)
        before = self.snapshot()
        seed_identity(self.db, "demo")
        self.assertTrue(before == self.snapshot(), "A repeated seed altered persisted rows")

    def snapshot(self):
        return (
            self.db.execute("SELECT * FROM users ORDER BY id").fetchall(),
            self.db.execute("SELECT * FROM departments ORDER BY code").fetchall(),
            self.db.execute("SELECT * FROM roles ORDER BY code").fetchall(),
            self.db.execute("SELECT * FROM role_permissions ORDER BY role_code,permission").fetchall(),
            self.db.execute("SELECT * FROM user_roles ORDER BY user_id,role_code").fetchall(),
        )

    def test_D_01_10_AC2_prod_requires_secret_on_first_run_and_creates_only_admin(self):
        with patch.dict(os.environ, D_BOOTSTRAP_ADMIN_PASSWORD=""):
            with self.assertRaisesRegex(ValueError, "D_BOOTSTRAP_ADMIN_PASSWORD"):
                with self.db.transaction():
                    seed_identity(self.db, "prod")
        seed_identity(self.db, "prod")
        with patch.dict(os.environ, D_BOOTSTRAP_ADMIN_PASSWORD=""):
            seed_identity(self.db, "prod")
        self.assertEqual(self.db.execute("SELECT username FROM users").fetchall(), [{"username": "admin"}])
        self.assertFalse((Path(self.home.name) / ".campus-resource").exists())

    def test_D_01_10_AC1_generated_demo_password_private_and_stable(self):
        with patch.dict(os.environ, D_DEMO_PASSWORD=""), redirect_stdout(StringIO()) as output:
            seed_identity(self.db, "demo")
            path = Path(self.home.name) / ".campus-resource" / "demo-password"
            contents = path.read_text().strip()
            self.assertGreaterEqual(len(contents), 32)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.db.execute("DELETE FROM user_roles WHERE user_id=(SELECT id FROM users WHERE username='tech-02')")
            self.db.execute("DELETE FROM users WHERE username='tech-02'")
            seed_identity(self.db, "demo")
            self.assertTrue(contents == path.read_text().strip())
            account = self.db.execute("SELECT * FROM users WHERE username='tech-02'").fetchone()
            self.assertTrue(matches(contents, account))
        self.assertTrue(contents not in output.getvalue())
