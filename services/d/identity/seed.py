"""Initialize formal D-01 accounts in the caller's transaction (D-01-10)."""

import os
from pathlib import Path
import secrets
import stat
import tempfile
from uuid import uuid4

from .catalog import BUILTIN_ROLES
from .security import ITERATIONS, password_record


DEPARTMENTS = {"CS": "计算机学院", "EE": "电子工程系", "MATH": "数学学院", "ADMIN": "行政与后勤"}
ADMIN = ("admin", "初始系统管理员", "STAFF", "ADMIN", ("SYS_ADMIN",))
DEMO_USERS = (
    ("stu-cs-01", "张同学", "STUDENT", "CS", ("STUDENT",)),
    ("stu-cs-02", "李同学", "STUDENT", "CS", ("STUDENT",)),
    ("stu-ee-01", "王同学", "STUDENT", "EE", ("STUDENT",)),
    ("leader-cs", "赵同学", "STUDENT", "CS", ("STUDENT_LEADER",)),
    ("teacher-cs", "陈老师", "STAFF", "CS", ("TEACHER",)),
    ("approver-cs", "刘老师", "STAFF", "CS", ("TEACHER", "DEPT_APPROVER")),
    ("approver-ee", "周老师", "STAFF", "EE", ("TEACHER", "DEPT_APPROVER")),
    ("venue-admin", "场地中心", "STAFF", "ADMIN", ("VENUE_ADMIN",)),
    ("room-admin", "自习室管理员", "STAFF", "ADMIN", ("ROOM_ADMIN",)),
    ("ops-admin", "运营专员", "STAFF", "ADMIN", ("OPS_ADMIN",)),
    ("dispatcher", "物业调度", "STAFF", "ADMIN", ("DISPATCHER",)),
    ("tech-01", "维修工甲", "STAFF", "ADMIN", ("TECHNICIAN",)),
    ("tech-02", "维修工乙", "STAFF", "ADMIN", ("TECHNICIAN",)),
    ("sysadmin", "系统管理员", "STAFF", "ADMIN", ("SYS_ADMIN",)),
)


def _local_password(filename: str) -> str:
    # A complete mode-0600 file is published before any account can commit.
    # A retry after a crash or a failed DB transaction reuses the same secret.
    directory = Path.home() / ".campus-resource"
    directory.mkdir(mode=0o700, exist_ok=True)
    directory_info = directory.lstat()
    if (not stat.S_ISDIR(directory_info.st_mode) or directory_info.st_uid != os.geteuid()
            or directory_info.st_mode & 0o022):
        raise ValueError("Seed password directory must be owned and writable only by the current user")
    path = directory / filename
    if not path.exists():
        with tempfile.NamedTemporaryFile(mode="w", dir=directory, encoding="ascii") as stream:
            stream.write(secrets.token_urlsafe(32) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
            try:
                os.link(stream.name, path)
            except FileExistsError:
                pass
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, encoding="ascii") as stream:
        info = os.fstat(fd)
        if not (stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600
                and info.st_uid == os.geteuid()):
            raise ValueError("Seed password file must be an owned regular file with mode 0600")
        password = stream.read(129).rstrip("\n")
        if not 20 <= len(password) <= 128:
            raise ValueError("Invalid seed password file")
        return password


def _create_account(conn, account, password):
    username, name, user_type, department, roles = account
    salt, digest = password_record(password)
    user_id = "u_" + uuid4().hex
    inserted = conn.execute("""
        INSERT INTO users (id, username, display_name, user_type, department_id, email,
                           password_salt, password_hash, password_iterations)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (username) DO NOTHING RETURNING id
    """, (user_id, username, name, user_type, department, username + "@example.edu",
          salt, digest, ITERATIONS)).fetchone()
    if inserted:
        for role in roles:
            conn.execute("INSERT INTO user_roles (user_id, role_code) VALUES (%s, %s)", (user_id, role))


def seed_identity(conn, profile: str) -> None:
    if profile not in {"demo", "prod"}:
        raise ValueError("Unknown D seed profile")
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('d:identity:seed'))")
    for code, name in DEPARTMENTS.items():
        conn.execute("INSERT INTO departments (code, name) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                     (code, name))
    for code, (name, permissions) in BUILTIN_ROLES.items():
        created = conn.execute("""
            INSERT INTO roles (code, name, builtin) VALUES (%s,%s,true)
            ON CONFLICT DO NOTHING RETURNING code
        """, (code, name)).fetchone()
        if created:
            for permission in permissions:
                conn.execute("INSERT INTO role_permissions (role_code, permission) VALUES (%s,%s)",
                             (code, permission))

    accounts = (ADMIN, *DEMO_USERS) if profile == "demo" else (ADMIN,)
    existing = {row["username"] for row in conn.execute(
        "SELECT username FROM users WHERE username = ANY(%s)", ([account[0] for account in accounts],)
    )}
    if ADMIN[0] not in existing:
        password = os.getenv("D_BOOTSTRAP_ADMIN_PASSWORD")
        if not password and profile == "prod":
            raise ValueError("Set D_BOOTSTRAP_ADMIN_PASSWORD before first production setup")
        _create_account(conn, ADMIN, password or _local_password("demo-bootstrap-password"))
    pending_demo = [account for account in accounts if account != ADMIN and account[0] not in existing]
    if pending_demo:
        password = os.getenv("D_DEMO_PASSWORD") or _local_password("demo-password")
        for account in pending_demo:
            _create_account(conn, account, password)
