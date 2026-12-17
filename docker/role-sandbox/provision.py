"""Provision the role picker only on its isolated PostgreSQL cluster."""
import runpy
import sys

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

DATABASE = "campus_demo_d"
ROLE = "campus_demo_d_app"
MARKER = "project1:public-demo-sandbox:d:v1"


def provision(settings):
    dsn = make_url(settings["D_DATABASE_URL"])
    if (dsn.drivername, dsn.host, dsn.port, dsn.database, dsn.username) != (
        "postgresql", "postgres", 5432, DATABASE, ROLE
    ) or not dsn.password or dsn.query:
        raise ValueError("Invalid isolated D database configuration")
    for key, role in (("M1_DATABASE_URL", "campus_m1"), ("M2_DATABASE_URL", "campus_m2"),
                      ("M2_MIGRATION_DATABASE_URL", "campus_m2_migrator"), ("M3_DATABASE_URL", "campus_m3")):
        url = make_url(settings[key])
        if (url.host, url.port, url.database, url.username) != ("postgres", 5432, "campus", role) or not url.password or url.query:
            raise ValueError("Invalid isolated service database configuration")

    admin = dict(host="postgres", port=5432, user="campus", password=settings["POSTGRES_PASSWORD"], connect_timeout=5)
    with psycopg.connect(dbname="campus", autocommit=True, **admin) as conn:
        conn.execute("SELECT pg_advisory_lock(hashtext('role-sandbox:provision'))")
        existing = conn.execute("SELECT rolcanlogin, rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls "
                                "FROM pg_roles WHERE rolname=%s", (ROLE,)).fetchone()
        if not existing:
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(ROLE), sql.Literal(dsn.password)))
        elif existing != (True, False):
            raise ValueError("The sandbox D login must be unprivileged")
        db = conn.execute("SELECT pg_get_userbyid(datdba), shobj_description(oid, 'pg_database') "
                          "FROM pg_database WHERE datname=%s", (DATABASE,)).fetchone()
        if not db:
            conn.execute(sql.SQL("CREATE DATABASE {} OWNER campus").format(sql.Identifier(DATABASE)))
        elif db[0] != "campus" or db[1] not in (None, MARKER):
            raise ValueError("Unexpected sandbox database owner or marker")
        if db and db[1] is None:
            with psycopg.connect(dbname=DATABASE, **admin) as candidate:
                if candidate.execute("SELECT EXISTS(SELECT FROM pg_namespace WHERE nspname NOT IN "
                                     "('pg_catalog','information_schema','public') AND nspname NOT LIKE 'pg_%') "
                                     "OR EXISTS(SELECT FROM pg_class WHERE relnamespace='public'::regnamespace)").fetchone()[0]:
                    raise ValueError("Refusing to mark an existing populated database")
        conn.execute(sql.SQL("COMMENT ON DATABASE {} IS {}").format(sql.Identifier(DATABASE), sql.Literal(MARKER)))
        conn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(DATABASE)))
        conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(DATABASE), sql.Identifier(ROLE)))
        conn.execute(sql.SQL("ALTER ROLE {} IN DATABASE {} SET search_path TO d").format(sql.Identifier(ROLE), sql.Identifier(DATABASE)))
    with psycopg.connect(dbname=DATABASE, **admin) as conn:
        conn.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        owner = conn.execute("SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname='d'").fetchone()
        if owner and owner[0] != ROLE:
            raise ValueError("Unexpected sandbox D schema owner")
        if not owner:
            conn.execute(sql.SQL("CREATE SCHEMA d AUTHORIZATION {}").format(sql.Identifier(ROLE)))
    # The dedicated role must actually authenticate with the original private password.
    with psycopg.connect(dsn.render_as_string(hide_password=False), connect_timeout=5):
        pass
    # Existing production provisioning prepares M1/M2/M3 and their migration login.
    runpy.run_path("/setup/base.py")["provision"](settings)
    with psycopg.connect(dbname="campus", **admin) as conn:
        conn.execute("REVOKE CONNECT ON DATABASE campus FROM PUBLIC")
        conn.execute("GRANT CONNECT ON DATABASE campus TO campus_m1, campus_m2, campus_m3, campus_m2_migrator")


if __name__ == "__main__":
    try:
        provision(dict(line.rstrip("\n").split("=", 1) for line in sys.stdin if line.strip()))
    except Exception as error:
        raise SystemExit("Isolated database preparation failed (" + type(error).__name__ + ")") from None
