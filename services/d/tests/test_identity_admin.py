"""D-01 user/role administration through HTTP, backed by disposable PostgreSQL."""
import os
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from services.d.identity.seed import seed_identity
from services.d.main import create_app
from services.platform import Database


@unittest.skipUnless(os.getenv("TEST_D_DATABASE_URL"), "Requires disposable PostgreSQL TEST_D_DATABASE_URL")
class IdentityAdminTests(unittest.TestCase):
    def setUp(self):
        url = os.environ["TEST_D_DATABASE_URL"]
        self.assertIn("test", conninfo_to_dict(url)["dbname"].lower())
        self.startup_password = secrets.token_urlsafe(24)
        env = patch.dict(os.environ, D_DATABASE_URL=url,
                         D_BOOTSTRAP_ADMIN_PASSWORD=self.startup_password)
        env.start()
        self.addCleanup(env.stop)
        self.db = Database("d")
        self.db.migrate(Path(__file__).parents[1] / "migrations")
        self.clear()
        self.addCleanup(self.clear)
        with self.db.connection() as conn:
            seed_identity(conn, "prod")
        client = TestClient(create_app())
        self.client = self.enterContext(client)
        login = self.login("admin", self.startup_password)
        self.assertEqual(login.status_code, 200)
        self.admin_id = login.json()["user"]["id"]
        self.admin = self.bearer(login)

    def clear(self):
        with self.db.connection() as conn:
            conn.execute("TRUNCATE users, user_roles, roles, role_permissions, sessions, login_limits")

    def login(self, username, password):
        return self.client.post("/api/v1/auth/login", json={"username": username, "password": password})

    @staticmethod
    def bearer(response):
        return {"Authorization": "Bearer " + response.json()["accessToken"]}

    def call(self, method, route, body=None, headers=None, **kwargs):
        return self.client.request(method, "/api/v1/" + route,
                                   headers=self.admin if headers is None else headers,
                                   json=body, **kwargs)

    def create_user(self, **overrides):
        return self.call("POST", "users", {
            "username": "test-learner", "displayName": "测试学生",
            "departmentId": "CS", "userType": "STUDENT", "roles": ["STUDENT"],
            **overrides,
        })

    def test_D_01_04_AC1_create_login_filter_and_edit(self):
        r = self.create_user()
        self.assertEqual(r.status_code, 201)
        user = r.json()
        password = user["initialPassword"]
        self.assertEqual(len(password), 12)
        self.assertEqual(r.headers.get("cache-control"), "no-store")
        self.assertEqual(self.login("test-learner", password).status_code, 200)
        query = self.call("GET", "users", params={
            "q": "学生", "role": "STUDENT", "departmentId": "CS", "status": "ACTIVE",
        }).json()
        self.assertEqual(query["total"], 1)
        detail = self.call("GET", "users/" + user["id"]).json()
        self.assertEqual(query["items"], [detail])
        self.assertNotIn("initialPassword", detail)
        self.assertNotIn("password_hash", detail)
        self.assertEqual(self.call("GET", "users", params={"offset": 20}).json(), {"total": 2, "items": []})
        path = "users/" + user["id"]
        self.assertEqual(self.call("PATCH", path, {"username": "cannot-edit"}).status_code, 422)
        self.assertEqual(self.call("PATCH", path, {"roles": []}).status_code, 422)
        self.assertEqual(self.call("PATCH", path, {"departmentId": "XX"}).status_code, 422)
        self.assertEqual(self.call("PATCH", path, {"email": "invalid"}).status_code, 422)
        self.assertEqual(self.call("PATCH", path, {"displayName": "更新姓名"}).json()["displayName"], "更新姓名")

    def test_D_01_04_AC2_duplicate_and_disabled_username(self):
        user = self.create_user(email="test-learner@example.edu").json()
        r = self.call("POST", "users/" + user["id"] + "/disable")
        self.assertEqual(r.status_code, 200)
        duplicate = self.create_user(username="TEST-LEARNER")
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(duplicate.json()["code"], "USERNAME_TAKEN")
        self.assertEqual(self.create_user(username="test-b", email="Test-learner@example.edu").status_code, 409)

    def test_D_01_04_AC3_AC4_protect_admin_and_rollback(self):
        path = "users/" + self.admin_id
        self.assertEqual(self.call("POST", path + "/disable").json()["code"], "LAST_ADMIN")
        result = self.call("PATCH", path, {"roles": ["STUDENT"], "displayName": "应当回滚"})
        self.assertEqual((result.status_code, result.json()["code"]), (409, "LAST_ADMIN"))
        detail = self.call("GET", path).json()
        self.assertEqual(detail["roles"], ["SYS_ADMIN"])
        self.assertNotEqual(detail["displayName"], "应当回滚")

    def test_D_01_04_AC4_concurrent_disables_recheck_requester(self):
        other = self.create_user(username="test-admin", roles=["SYS_ADMIN"]).json()
        other_token = self.bearer(self.login("test-admin", other["initialPassword"]))
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.call, "POST", "users/" + other["id"] + "/disable")
            second = pool.submit(self.call, "POST", "users/" + self.admin_id + "/disable", headers=other_token)
            self.assertCountEqual([first.result().status_code, second.result().status_code], [200, 401])
        with self.db.connection() as conn:
            remaining = conn.execute("SELECT count(*) AS n FROM users WHERE status='ACTIVE'").fetchone()
        self.assertEqual(remaining["n"], 1)

    def test_D_01_04_AC5_reset_revokes_all_sessions(self):
        user = self.create_user().json()
        path = "users/" + user["id"]
        tokens = [self.bearer(self.login(user["username"], user["initialPassword"])) for _ in range(2)]
        reset = self.call("POST", path + "/reset-password")
        self.assertEqual(reset.status_code, 200)
        self.assertEqual(len(reset.json()["initialPassword"]), 12)
        for headers in tokens:
            self.assertEqual(self.call("GET", "auth/me", headers=headers).status_code, 401)
        self.assertEqual(self.login(user["username"], user["initialPassword"]).status_code, 401)
        restored = self.login(user["username"], reset.json()["initialPassword"])
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(self.call("POST", path + "/disable").json()["status"], "DISABLED")
        self.assertEqual(self.call("POST", path + "/enable").json()["status"], "ACTIVE")
        self.assertEqual(self.call("GET", "auth/me", headers=self.bearer(restored)).status_code, 401)

    def test_D_01_04_AC6_denied_for_all_management_endpoints(self):
        u = self.create_user().json()
        headers = self.bearer(self.login(u["username"], u["initialPassword"]))
        user_path = "users/" + self.admin_id
        role_payload = {"name": "运营查看", "code": "STATS", "permissions": ["operations:read"]}
        user_payload = {"username": "extra", "displayName": "例", "departmentId": "CS",
                        "userType": "STAFF", "roles": ["TEACHER"]}
        for method, path, body in [
            ("GET", "users", None), ("POST", "users", user_payload), ("GET", user_path, None),
            ("PATCH", user_path, {"displayName": "例"}), ("POST", user_path + "/disable", None),
            ("POST", user_path + "/enable", None), ("POST", user_path + "/reset-password", None),
            ("GET", "permissions", None), ("GET", "roles", None), ("GET", "roles/STUDENT", None),
            ("POST", "roles", role_payload), ("DELETE", "roles/STUDENT", None),
            ("PATCH", "roles/STUDENT", {"name": "例"}),
        ]:
            with self.subTest(method=method, path=path):
                self.assertEqual(self.call(method, path, body, headers).status_code, 403)

    def test_D_01_02_AC4_D_01_06_AC3_AC4_AC5_role_edit_effects_and_invariants(self):
        user = self.create_user().json()
        headers = self.bearer(self.login(user["username"], user["initialPassword"]))
        path = "users/" + user["id"]
        self.assertNotIn("operations:read", self.call("GET", "auth/me", headers=headers).json()["permissions"])
        self.assertEqual(self.call("PATCH", path, {"roles": ["STUDENT", "OPS_ADMIN"]}).status_code, 200)
        self.assertIn("operations:read", self.call("GET", "auth/me", headers=headers).json()["permissions"])
        role = {"code": "REPORT", "name": "统计查看员", "permissions": ["operations:read"]}
        self.assertEqual(self.call("POST", "roles", role).status_code, 201)
        self.assertEqual(self.call("POST", "roles", role).json()["code"], "ROLE_CODE_TAKEN")
        self.assertEqual(self.call("PATCH", path, {"roles": ["REPORT", "STUDENT"]}).status_code, 200)
        self.assertIn("operations:read", self.call("GET", "auth/me", headers=headers).json()["permissions"])
        in_use = self.call("DELETE", "roles/REPORT")
        self.assertEqual(in_use.status_code, 409)
        self.assertEqual(in_use.json()["code"], "ROLE_IN_USE")
        self.assertIn("1", in_use.json()["detail"])
        self.assertEqual(self.call("PATCH", "roles/REPORT", {"permissions": ["repair:report"]}).status_code, 200)
        self.assertNotIn("operations:read", self.call("GET", "auth/me", headers=headers).json()["permissions"])
        bad = self.call("PATCH", "roles/SYS_ADMIN", {"permissions": ["user:manage"]})
        self.assertEqual((bad.status_code, bad.json()["code"]), (409, "ROLE_LOCKOUT"))
        self.assertEqual(self.call("DELETE", "roles/STUDENT").json()["code"], "ROLE_BUILTIN")
        self.assertEqual(self.call("PATCH", "roles/REPORT", {"permissions": ["invented"]}).status_code, 422)
        self.assertEqual(self.call("PATCH", path, {"roles": ["STUDENT"]}).status_code, 200)
        self.assertEqual(self.call("DELETE", "roles/REPORT").status_code, 204)

    def test_D_01_04_AC7_D_01_06_R6_admin_changes_have_one_redacted_event_each(self):
        with self.db.connection() as conn:
            since = conn.execute("SELECT clock_timestamp() AS t").fetchone()["t"]
        role = {"code": "READER", "name": "运营查看", "permissions": ["operations:read"]}
        self.assertEqual(self.call("POST", "roles", role).status_code, 201)
        user = self.create_user().json()
        path = "users/" + user["id"]
        self.assertEqual(self.call("PATCH", path, {"roles": ["READER"], "email": "test-ac7@example.edu"}).status_code, 200)
        self.assertEqual(self.call("PATCH", "roles/READER", {"permissions": ["repair:report"]}).status_code, 200)
        self.assertEqual(self.call("DELETE", "roles/READER").status_code, 409)
        self.assertEqual(self.call("POST", path + "/disable").status_code, 200)
        self.assertEqual(self.call("POST", path + "/enable").status_code, 200)
        reset = self.call("POST", path + "/reset-password").json()
        self.assertEqual(self.call("PATCH", path, {"roles": ["STUDENT"]}).status_code, 200)
        self.assertEqual(self.call("DELETE", "roles/READER").status_code, 204)
        with self.db.connection() as conn:
            events = conn.execute("""
                SELECT actor_id, target_id, action, detail, result FROM audit_events
                WHERE source_system='D' AND received_at >= %s AND target_id IN (%s, %s)
                ORDER BY received_at
            """, (since, user["id"], role["code"])).fetchall()
        self.assertEqual([r["action"] for r in events], [
            "d.role.create", "d.user.create", "d.user.update", "d.role.update",
            "d.user.disable", "d.user.enable", "d.user.reset_password", "d.user.update", "d.role.delete",
        ])
        self.assertTrue(all(r["actor_id"] == self.admin_id and r["result"] == "SUCCESS" for r in events))
        self.assertEqual(events[2]["target_id"], user["id"])
        self.assertCountEqual(events[2]["detail"]["changedFields"], ["email", "roles"])
        self.assertEqual(events[2]["detail"]["oldRoles"], ["STUDENT"])
        self.assertEqual(events[2]["detail"]["newRoles"], ["READER"])
        self.assertEqual(events[3]["detail"]["addedPermissions"], ["repair:report"])
        self.assertEqual(events[3]["detail"]["removedPermissions"], ["operations:read"])
        for value in (user["initialPassword"], reset["initialPassword"], self.admin["Authorization"].split()[1],
                      "test-ac7@example.edu"):
            self.assertFalse(value in repr(events), "Private account or credential data reached the audit log")

    def test_D_01_06_R6_role_creation_rolls_back_when_audit_write_fails(self):
        # Reject this one test role's audit INSERT in PostgreSQL, exercising the real commit boundary.
        with self.db.connection() as conn:
            conn.execute("""ALTER TABLE audit_events ADD CONSTRAINT identity_test_reject_role
                            CHECK (action <> 'd.role.create' OR target_id <> 'ROLLBACK_TEST') NOT VALID""")
        try:
            with TestClient(create_app(), raise_server_exceptions=False) as client:
                result = client.post("/api/v1/roles", headers=self.admin, json={
                    "code": "ROLLBACK_TEST", "name": "回滚测试", "permissions": ["operations:read"],
                })
            self.assertGreaterEqual(result.status_code, 500)
            self.assertEqual(self.call("GET", "roles/ROLLBACK_TEST").status_code, 404)
        finally:
            with self.db.connection() as conn:
                conn.execute("ALTER TABLE audit_events DROP CONSTRAINT identity_test_reject_role")
