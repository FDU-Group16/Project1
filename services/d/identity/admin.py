"""D-01 administrative operations. Roles and status take effect on the next request."""
from contextlib import contextmanager
from uuid import uuid4

from fastapi import APIRouter, Query, Request, Response

from services.platform import Problem
from .admin_models import (
    CreatedUser, InitialPassword, PermissionList, RoleCreate, RolePage, RolePatch, RoleView,
    Status, UserCreate, UserPage, UserPatch, UserView,
)
from .auth import IdentityRoute, current_user, db
from .audit_log import role_change, user_change
from .catalog import PERMISSIONS
from .security import ITERATIONS, new_password, password_record


admin_router = APIRouter(prefix="/api/v1", route_class=IdentityRoute, tags=["D-01 管理"])

USER_SELECT = """
    SELECT u.id, u.username, u.display_name AS "displayName", u.user_type AS "userType",
           u.department_id AS "departmentId", d.name AS "departmentName", u.email, u.status,
           ARRAY(SELECT role_code FROM user_roles WHERE user_id = u.id ORDER BY role_code) AS roles
    FROM users u JOIN departments d ON d.code = u.department_id
"""
ROLE_SELECT = """
    SELECT r.code, r.name, r.description, r.builtin,
           ARRAY(SELECT permission FROM role_permissions WHERE role_code = r.code ORDER BY permission)
               AS permissions
    FROM roles r
"""


def authorize(request, permission):
    actor = current_user(request)
    if permission not in actor["permissions"]:
        raise Problem(403, "PERMISSION_DENIED", "缺少管理权限")
    return actor


@contextmanager
def admin_write(request, permission):
    with db.connection() as conn:
        # The invariant spans multiple users and roles. Serialize all management writes
        # and resolve actor permissions after any preceding management transaction commits.
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('d:identity:admin-writes'))")
        actor = authorize(request, permission)
        yield conn, actor


def get_user(conn, user_id):
    row = conn.execute(USER_SELECT + " WHERE u.id = %s", (user_id,)).fetchone()
    if row is None:
        raise Problem(404, "USER_NOT_FOUND", "用户不存在")
    return row


def get_role(conn, code):
    row = conn.execute(ROLE_SELECT + " WHERE r.code = %s", (code,)).fetchone()
    if row is None:
        raise Problem(404, "ROLE_NOT_FOUND", "角色不存在")
    return row


def keep_admin(conn):
    if not conn.execute("""
        SELECT 1 FROM users u JOIN user_roles ur ON ur.user_id = u.id
        JOIN role_permissions rp ON rp.role_code = ur.role_code
        WHERE u.status = 'ACTIVE' AND rp.permission = 'user:manage' LIMIT 1
    """).fetchone():
        raise Problem(409, "LAST_ADMIN", "至少保留一名可用的系统管理员")


def validate_profile(conn, department, email, user_id):
    if not conn.execute("SELECT 1 FROM departments WHERE code = %s", (department,)).fetchone():
        raise Problem(422, "VALIDATION_FAILED", "院系不存在")
    if email and conn.execute(
        "SELECT 1 FROM users WHERE lower(email) = lower(%s) AND id <> %s", (email, user_id),
    ).fetchone():
        raise Problem(409, "EMAIL_TAKEN", "邮箱已存在")


def set_user_roles(conn, user_id, roles):
    requested = sorted(set(roles))
    existing = conn.execute("SELECT code FROM roles WHERE code = ANY(%s)", (requested,)).fetchall()
    if len(existing) != len(requested):
        raise Problem(422, "VALIDATION_FAILED", "包含不存在的角色")
    conn.execute("DELETE FROM user_roles WHERE user_id = %s", (user_id,))
    conn.execute("""
        INSERT INTO user_roles (user_id, role_code)
        SELECT %s, code FROM unnest(%s::text[]) AS codes(code)
    """, (user_id, requested))


def set_permissions(conn, code, permissions):
    requested = set(permissions)
    if not requested <= PERMISSIONS.keys():
        raise Problem(422, "VALIDATION_FAILED", "包含不存在的权限")
    if code == "SYS_ADMIN" and not {"user:manage", "role:manage"} <= requested:
        raise Problem(409, "ROLE_LOCKOUT", "系统管理员必须保留用户管理和角色管理权限")
    conn.execute("DELETE FROM role_permissions WHERE role_code = %s", (code,))
    conn.execute("""
        INSERT INTO role_permissions (role_code, permission)
        SELECT %s, permission FROM unnest(%s::text[]) AS permissions(permission)
    """, (code, sorted(requested)))


def revoke_sessions(conn, user_id):
    conn.execute("""
        UPDATE sessions SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL
    """, (user_id,))


@admin_router.get("/users", response_model=UserPage)
def list_users(request: Request, q: str = "", departmentId: str | None = None,
               role: str | None = None, status: Status | None = None,
               offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    authorize(request, "user:manage")
    filters = []
    values = []
    if q:
        filters.append("(strpos(lower(u.username), lower(%s)) > 0 OR strpos(lower(u.display_name), lower(%s)) > 0)")
        values.extend([q, q])
    if departmentId is not None:
        filters.append("u.department_id = %s")
        values.append(departmentId)
    if role is not None:
        filters.append("EXISTS (SELECT 1 FROM user_roles WHERE user_id = u.id AND role_code = %s)")
        values.append(role)
    if status is not None:
        filters.append("u.status = %s")
        values.append(status)
    where = " WHERE " + " AND ".join(filters) if filters else ""
    with db.connection() as conn:
        # Both queries observe a single snapshot even if a user is concurrently added.
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        total = conn.execute("SELECT count(*) AS n FROM users u" + where, values).fetchone()["n"]
        rows = conn.execute(USER_SELECT + where + " ORDER BY u.username LIMIT %s OFFSET %s",
                            [*values, limit, offset]).fetchall()
        return {"items": rows, "total": total}


@admin_router.post("/users", response_model=CreatedUser, status_code=201)
def create_user(body: UserCreate, request: Request):
    with admin_write(request, "user:manage") as (conn, actor):
        username = body.username.lower()
        if conn.execute("SELECT 1 FROM users WHERE username = %s", (username,)).fetchone():
            raise Problem(409, "USERNAME_TAKEN", "用户名已存在")
        user_id = "u_" + uuid4().hex
        validate_profile(conn, body.departmentId, body.email, user_id)
        initial = new_password()
        salt, digest = password_record(initial)
        conn.execute("""
            INSERT INTO users (id, username, display_name, user_type, department_id, email,
                               status, password_salt, password_hash, password_iterations, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now(), now())
        """, (user_id, username, body.displayName, body.userType, body.departmentId, body.email, body.status,
              salt, digest, ITERATIONS))
        set_user_roles(conn, user_id, body.roles)
        created = get_user(conn, user_id)
        user_change(conn, actor, "d.user.create", {}, created)
        return {**created, "initialPassword": initial}


@admin_router.get("/users/{user_id}", response_model=UserView)
def user_detail(user_id: str, request: Request):
    authorize(request, "user:manage")
    with db.connection() as conn:
        return get_user(conn, user_id)


@admin_router.patch("/users/{user_id}", response_model=UserView)
def edit_user(user_id: str, body: UserPatch, request: Request):
    with admin_write(request, "user:manage") as (conn, actor):
        current = get_user(conn, user_id)
        values = {**current, **body.model_dump(exclude_unset=True)}
        validate_profile(conn, values["departmentId"], values["email"], user_id)
        conn.execute("""
            UPDATE users SET display_name = %s, user_type = %s, department_id = %s, email = %s,
                updated_at = now() WHERE id = %s
        """, (values["displayName"], values["userType"], values["departmentId"], values["email"], user_id))
        if body.roles is not None:
            set_user_roles(conn, user_id, body.roles)
            keep_admin(conn)
        updated = get_user(conn, user_id)
        user_change(conn, actor, "d.user.update", current, updated)
        return updated


@admin_router.post("/users/{user_id}/disable", response_model=UserView)
def disable_user(user_id: str, request: Request):
    with admin_write(request, "user:manage") as (conn, actor):
        if user_id == actor["id"]:
            raise Problem(409, "LAST_ADMIN", "至少保留一名可用的系统管理员")
        current = get_user(conn, user_id)
        conn.execute("UPDATE users SET status = 'DISABLED', updated_at = now() WHERE id = %s", (user_id,))
        keep_admin(conn)
        revoke_sessions(conn, user_id)
        updated = get_user(conn, user_id)
        user_change(conn, actor, "d.user.disable", current, updated)
        return updated


@admin_router.post("/users/{user_id}/enable", response_model=UserView)
def enable_user(user_id: str, request: Request):
    with admin_write(request, "user:manage") as (conn, actor):
        current = get_user(conn, user_id)
        conn.execute("UPDATE users SET status = 'ACTIVE', updated_at = now() WHERE id = %s", (user_id,))
        updated = get_user(conn, user_id)
        user_change(conn, actor, "d.user.enable", current, updated)
        return updated


@admin_router.post("/users/{user_id}/reset-password", response_model=InitialPassword)
def reset_password(user_id: str, request: Request):
    with admin_write(request, "user:manage") as (conn, actor):
        current = get_user(conn, user_id)
        initial = new_password()
        salt, digest = password_record(initial)
        conn.execute("""
            UPDATE users SET password_hash = %s, password_salt = %s, password_iterations = %s,
                updated_at = now() WHERE id = %s
        """, (digest, salt, ITERATIONS, user_id))
        revoke_sessions(conn, user_id)
        user_change(conn, actor, "d.user.reset_password", current, current)
        return {"id": user_id, "initialPassword": initial}


@admin_router.get("/permissions", response_model=PermissionList)
def list_permissions(request: Request):
    authorize(request, "role:manage")
    return {"items": [{"code": code, "description": PERMISSIONS[code]} for code in sorted(PERMISSIONS)]}


@admin_router.get("/roles", response_model=RolePage)
def list_roles(request: Request, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    authorize(request, "role:manage")
    with db.connection() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        total = conn.execute("SELECT count(*) AS n FROM roles").fetchone()["n"]
        items = conn.execute(ROLE_SELECT + " ORDER BY r.code LIMIT %s OFFSET %s", (limit, offset)).fetchall()
        return {"items": items, "total": total}


@admin_router.get("/roles/{code}", response_model=RoleView)
def role_detail(code: str, request: Request):
    authorize(request, "role:manage")
    with db.connection() as conn:
        return get_role(conn, code)


@admin_router.post("/roles", response_model=RoleView, status_code=201)
def create_role(body: RoleCreate, request: Request):
    with admin_write(request, "role:manage") as (conn, actor):
        row = conn.execute("""
            INSERT INTO roles (code, name, description, builtin) VALUES (%s, %s, %s, false)
            ON CONFLICT (code) DO NOTHING RETURNING code
        """, (body.code, body.name, body.description)).fetchone()
        if row is None:
            raise Problem(409, "ROLE_CODE_TAKEN", "角色编码已存在")
        set_permissions(conn, body.code, body.permissions)
        created = get_role(conn, body.code)
        role_change(conn, actor, "d.role.create", body.code, [], created["permissions"])
        return created


@admin_router.patch("/roles/{code}", response_model=RoleView)
def edit_role(code: str, body: RolePatch, request: Request):
    with admin_write(request, "role:manage") as (conn, actor):
        current = get_role(conn, code)
        values = {**current, **body.model_dump(exclude_unset=True)}
        conn.execute("UPDATE roles SET name = %s, description = %s WHERE code = %s",
                     (values["name"], values["description"], code))
        if body.permissions is not None:
            set_permissions(conn, code, body.permissions)
            keep_admin(conn)
        updated = get_role(conn, code)
        role_change(conn, actor, "d.role.update", code, current["permissions"], updated["permissions"])
        return updated


@admin_router.delete("/roles/{code}", status_code=204)
def delete_role(code: str, request: Request):
    with admin_write(request, "role:manage") as (conn, actor):
        role = get_role(conn, code)
        if role["builtin"]:
            raise Problem(409, "ROLE_BUILTIN", "预置角色不可删除")
        holders = conn.execute("SELECT count(*) AS n FROM user_roles WHERE role_code = %s",
                               (code,)).fetchone()["n"]
        if holders:
            raise Problem(409, "ROLE_IN_USE", f"仍有 {holders} 名用户持有该角色")
        conn.execute("DELETE FROM role_permissions WHERE role_code = %s", (code,))
        conn.execute("DELETE FROM roles WHERE code = %s", (code,))
        role_change(conn, actor, "d.role.delete", code, role["permissions"], [])
        return Response(status_code=204)
