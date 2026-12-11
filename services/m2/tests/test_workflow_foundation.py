"""Exercise the same database primitives used by the application and approval cards."""
from datetime import UTC, datetime, timedelta
import os
import unittest
from uuid import uuid4

from sqlalchemy import select
from services.m2 import tasks
from services.m2.models import Application, ApprovalTask, Outbox
from services.m2.tests import test_applications_postgres as storage


@unittest.skipUnless(os.getenv("M2_TEST_DATABASE_URL"), "explicit PostgreSQL test database required")
class FoundationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        storage.ApplicationStorageTests.setUpClass.__func__(cls)

    def test_M2_08_R1_E07_shared_transaction_rolls_back_task_and_release(self):
        now = datetime(2026, 12, 11, 16, tzinfo=UTC)
        app_id = uuid4()
        with self.factory() as conn:
            conn.begin()
            code = tasks.next_code(conn, now)
            self.assertTrue(code.startswith("RA-20261212-"))
            app = Application(application_id=app_id, applicant_id="fixture", applicant_department_id="CS",
                              room_id="fixture", purpose="test", attendee_count=1, created_at=now,
                              start_at=now + timedelta(hours=25), end_at=now + timedelta(hours=26),
                              code=code, status="PENDING_DEPT", version=1)
            conn.add(app)
            conn.flush()
            task = tasks.open_task(conn, app, "DEPT", now)
            self.assertEqual(task.deadline_at, now + timedelta(hours=23))
            tasks.close_open_tasks(conn, app_id, "CLOSED", now)
            self.assertEqual(task.status, "CLOSED")
            tasks.enqueue_release(conn, app, now)
            tasks.enqueue_release(conn, app, now)
            row = conn.scalars(select(Outbox).where(Outbox.application_id == app_id)).one()
            self.assertEqual((row.kind, row.payload["revision"], app.m1_sync_state),
                             ("M1_BLOCK", 2, "RELEASING"))
            conn.rollback()
        with self.factory.begin() as conn:
            self.assertIsNone(conn.get(Application, app_id))
            self.assertIsNone(conn.scalar(select(ApprovalTask.id).where(ApprovalTask.application_id == app_id)))
            self.assertIsNone(conn.scalar(select(Outbox.id).where(Outbox.application_id == app_id)))
