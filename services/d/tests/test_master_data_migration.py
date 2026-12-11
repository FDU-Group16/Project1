"""Verify additive D-02 upgrades in a disposable PostgreSQL schema."""

import os
from pathlib import Path
from unittest import TestCase, skipUnless
from uuid import uuid4

import psycopg
from psycopg import sql


@skipUnless(
    os.getenv("DATABASE_ADMIN_URL") and os.getenv("TEST_D_DATABASE_URL"),
    "Requires a disposable, explicitly configured PostgreSQL test database",
)
class MasterDataMigrationTests(TestCase):
    def test_D_02_01_AC5_legacy_ids_counts_and_sockets_survive_upgrade(self):
        directory = Path(__file__).parents[1] / "migrations"
        migration = directory / "004_master_data_ext.sql"
        with psycopg.connect(os.environ["DATABASE_ADMIN_URL"]) as conn:
            self.assertEqual(conn.info.dbname, "campus_test")
            with conn.transaction(force_rollback=True):
                schema = sql.Identifier(f"d02_upgrade_{uuid4().hex}")
                conn.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
                conn.execute(sql.SQL("SET LOCAL search_path TO {}").format(schema))
                for path in sorted(directory.glob("00[123]_*.sql")):
                    conn.execute(path.read_text())
                conn.execute("""
                    INSERT INTO rooms (id, name, open_hour, close_hour, weekdays)
                    VALUES ('12345678-a', 'Legacy A', 8, 22, ARRAY[0]),
                           ('12345678-b', 'Legacy B', 8, 22, ARRAY[0])
                """)
                conn.execute("""
                    INSERT INTO seats (id, room_id, number, has_socket)
                    VALUES ('legacy-fixed', '12345678-a', '01', true),
                           ('legacy-none', '12345678-a', '02', false)
                """)
                conn.execute(migration.read_text())
                rooms = conn.execute("""
                    SELECT id, code, capacity, building FROM rooms ORDER BY id
                """).fetchall()
                self.assertEqual(rooms[0], ("12345678-a", "R-12345678", 2, "未登记"))
                self.assertRegex(rooms[1][1], r"^R-LEGACY-[0-9]{10}$")
                self.assertEqual(rooms[1][2:], (1, "未登记"))
                self.assertEqual(conn.execute(
                    "SELECT socket_type FROM seats ORDER BY id"
                ).fetchall(), [("FIXED",), ("NONE",)])
                conn.execute("UPDATE seats SET has_socket=false WHERE id='legacy-fixed'")
                conn.execute("UPDATE seats SET socket_type='RAIL' WHERE id='legacy-none'")
                self.assertEqual(conn.execute(
                    "SELECT socket_type, has_socket FROM seats ORDER BY id"
                ).fetchall(), [("NONE", False), ("RAIL", True)])
