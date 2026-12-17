"""Upgrade a populated pre-alignment database, including an undelivered M1 job."""
from pathlib import Path

from alembic import command
from alembic.config import Config
import sqlalchemy as sa

from services.m3.database import Database, orders, outbox


def test_M3_01_R4_existing_orders_and_pending_M1_survive_upgrade(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'old.db'}")
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
    records = [
        {"id": "b", "createdAt": "2026-12-10T16:00:00Z", "version": 8},
        {"id": "y", "createdAt": "2026-12-10T15:59:59Z", "version": 2},
        {"id": "a", "createdAt": "2026-12-10T16:00:00Z", "version": 7},
    ]
    with db.engine.begin() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, "0001")
        legacy = sa.Table("work_orders", sa.MetaData(), autoload_with=conn)
        conn.execute(legacy.insert(), [{"id": row["id"], "data": row} for row in records])
        old_jobs = sa.Table("outbox", sa.MetaData(), autoload_with=conn)
        conn.execute(old_jobs.insert().values(id="job", order_id="b", payload={"revision": 1},
            correlation_id="original", status="pending", attempts=2, next_attempt=0, retryable=1))
    db.migrate()
    db.migrate()
    with db.engine.connect() as conn:
        numbers = {"a": "WO-20261211-0001", "b": "WO-20261211-0002", "y": "WO-20261210-0001"}
        for row in records:
            saved = conn.execute(sa.select(orders).where(orders.c.id == row["id"])).one()
            assert saved.code == numbers[row["id"]]
            assert saved.data == {**row, "code": saved.code}
        job = conn.execute(sa.select(outbox)).one()
        assert (job.kind, job.status, job.attempts, job.correlation_id) == ("M1", "pending", 2, "original")
    db.close()
