"""Prepare only the Compose-managed PostgreSQL roles and schemas before migration.

The deployment controller sends a narrow set of resolved settings on stdin. Never
print driver exceptions: PostgreSQL errors and URLs can include credentials.
"""
import sys

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url


class ConfigurationError(Exception):
    pass


def managed_url(settings, key, role):
    if not settings.get(key):
        return None
    url = make_url(settings[key])
    if (url.host, url.port, url.database, url.username) == ("postgres", 5432, "campus", role):
        if not url.password:
            raise ConfigurationError(f"{key} has no password")
        return url
    return None  # The owner of a custom database provisions its roles and schemas.


def ensure_login(conn, url, schema, *, owns_schema):
    role = url.username
    ident, namespace = sql.Identifier(role), sql.Identifier(schema)
    owner = conn.execute(
        "SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = %s", (schema,)
    ).fetchone()
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
    if owns_schema and owner and owner[0] != role:
        raise ConfigurationError(f"Existing {schema} schema has a different owner; check its service URL")
    if exists:
        # A URL regenerated after a lost .env must never reset a live login.
        try:
            dsn = url.set(drivername="postgresql").render_as_string(hide_password=False)
            with psycopg.connect(dsn, connect_timeout=5):
                pass
        except psycopg.Error:
            raise ConfigurationError(f"Existing {role} login failed; restore its original service URL") from None
    else:
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(ident, sql.Literal(url.password)))
        conn.execute(sql.SQL("ALTER ROLE {} SET search_path TO {}").format(ident, namespace))
    if owns_schema and not owner:
        conn.execute(sql.SQL("CREATE SCHEMA {} AUTHORIZATION {}").format(namespace, ident))
        conn.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM PUBLIC").format(namespace))
    return not exists


def provision(settings):
    local = {}
    for service in ("d", "m1", "m2", "m3"):
        url = managed_url(settings, f"{service.upper()}_DATABASE_URL", f"campus_{service}")
        if url is not None:
            local[service] = url
    migrator = managed_url(settings, "M2_MIGRATION_DATABASE_URL", "campus_m2_migrator")
    if migrator is not None and "m2" not in local:
        raise ConfigurationError("A custom M2_DATABASE_URL requires its matching migration URL")
    if not local:
        return

    with psycopg.connect(host="postgres", port=5432, dbname="campus", user="campus",
                         password=settings["POSTGRES_PASSWORD"], connect_timeout=10) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('campus:deploy:provision'))")
        created_service_role = False
        for service, url in local.items():
            if ensure_login(conn, url, service, owns_schema=True):
                created_service_role = True
        # Alembic creates/checks its namespace on every M2 upgrade. Only this
        # separate deployment login needs database CREATE; the API/worker do not.
        if migrator is not None:
            ensure_login(conn, migrator, "m2", owns_schema=False)
            conn.execute("GRANT campus_m2 TO campus_m2_migrator")
            conn.execute("GRANT CREATE ON DATABASE campus TO campus_m2_migrator")
            conn.execute("ALTER DEFAULT PRIVILEGES FOR ROLE campus_m2_migrator IN SCHEMA m2 "
                         "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO campus_m2")
            conn.execute("ALTER DEFAULT PRIVILEGES FOR ROLE campus_m2_migrator IN SCHEMA m2 "
                         "GRANT USAGE, SELECT ON SEQUENCES TO campus_m2")
        if created_service_role:
            conn.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")


if __name__ == "__main__":
    try:
        provision(dict(line.rstrip("\n").split("=", 1) for line in sys.stdin if line.strip()))
    except ConfigurationError as error:
        sys.exit(str(error))
    except Exception:
        sys.exit("Database provisioning failed; check private configuration and PostgreSQL availability")
