"""Password login, per-request role resolution and session revocation in the D schema."""
from datetime import timedelta
import hashlib
import math
import os
import re

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from services.platform import Database, Problem, utc_text, utcnow

from .audit_log import login_failure, write_event
from .security import matches, new_token, token_digest

db = Database("d")
USER_WINDOW = timedelta(minutes=15)
IP_WINDOW = timedelta(minutes=1)

# Both login and /me project roles and effective permissions in a single snapshot.
USER_FIELDS = """
    u.id, u.username, u.display_name AS "displayName", u.user_type AS "userType",
    u.department_id AS "departmentId", d.name AS "departmentName",
    (SELECT COALESCE(jsonb_agg(jsonb_build_object('code', r.code, 'name', r.name)
                               ORDER BY r.code), '[]'::jsonb)
       FROM user_roles ur JOIN roles r ON r.code=ur.role_code
      WHERE ur.user_id=u.id) AS roles,
    ARRAY(SELECT DISTINCT rp.permission FROM user_roles ur
          JOIN role_permissions rp ON rp.role_code=ur.role_code
          WHERE ur.user_id=u.id ORDER BY rp.permission) AS permissions
"""


class RateLimited(Problem):
    def __init__(self, remaining):
        super().__init__(429, "AUTH_RATE_LIMITED", "尝试次数过多，请 15 分钟后再试")
        self.retry_after = max(1, math.ceil(remaining.total_seconds()))


class IdentityRoute(APIRoute):
    """Identity responses, including one-time credentials and errors, must never be cached."""
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def identity_response(request):
            try:
                response = await handle(request)
            except (RequestValidationError, Problem) as exc:
                error = exc if isinstance(exc, Problem) else Problem(422, "VALIDATION_FAILED", "请求字段校验失败")
                response = JSONResponse(status_code=error.status, media_type="application/problem+json", content={
                    "type": "about:blank", "title": error.code, "status": error.status,
                    "code": error.code, "detail": error.detail,
                })
                if isinstance(error, RateLimited):
                    response.headers["Retry-After"] = str(error.retry_after)
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
            return response

        return identity_response


def _lock_bucket(conn, kind, value):
    key = kind + ":" + hashlib.sha256(value.encode("utf-8")).hexdigest()
    conn.execute("INSERT INTO login_limits (bucket) VALUES (%s) ON CONFLICT DO NOTHING", (key,))
    return conn.execute("SELECT * FROM login_limits WHERE bucket=%s FOR UPDATE", (key,)).fetchone()


def record_rate_attempt(conn, kind, source, now, limit):
    bucket = _lock_bucket(conn, kind, source)
    attempts = [t for t in bucket["attempts"] if t > now - IP_WINDOW]
    if len(attempts) >= limit:
        return RateLimited(attempts[0] + IP_WINDOW - now)
    conn.execute("UPDATE login_limits SET attempts=%s WHERE bucket=%s", (attempts + [now], bucket["bucket"]))
    return None


def _session_digest(request):
    parts = request.headers.get("authorization", "").split()
    digest = token_digest(parts[1]) if len(parts) == 2 and parts[0].lower() == "bearer" else None
    if digest is None:
        raise invalid_session()
    return digest


def invalid_session():
    return Problem(401, "AUTH_TOKEN_INVALID", "身份无效或已过期，请重新登录")


def _session_user(conn, digest):
    row = conn.execute(f"""
        SELECT {USER_FIELDS}, s.expires_at FROM sessions s
        JOIN users u ON u.id=s.user_id JOIN departments d ON d.code=u.department_id
        WHERE s.token_digest=%s AND s.revoked_at IS NULL AND s.expires_at>%s AND u.status='ACTIVE'
    """, (digest, utcnow())).fetchone()
    if not row:
        raise invalid_session()
    row["sessionExpiresAt"] = utc_text(row.pop("expires_at"))
    row["testAccount"] = False
    return row


def current_user(request: Request):
    digest = _session_digest(request)
    with db.connection() as conn:
        return _session_user(conn, digest)


def login(request, username, password):
    with db.connection() as conn:
        now = utcnow()
        source = request.client.host if request.client else "unknown"
        outcome = record_rate_attempt(conn, "ip", source, now, 20)
        if outcome is not None:
            login_failure(conn, "RATE_LIMITED", now)
        elif not re.fullmatch("[A-Za-z0-9_-]{3,32}", username):
            outcome = Problem(422, "VALIDATION_FAILED", "用户名须为 3–32 位字母、数字、下划线或连字符")
        else:
            outcome = _password_login(conn, username.lower(), password, now)

    # The response may be an error even when counters and the audit event must commit.
    if isinstance(outcome, Problem):
        raise outcome
    return outcome


def _password_login(conn, username, password, now):
    bucket = _lock_bucket(conn, "username", username)
    if bucket["locked_until"] and bucket["locked_until"] > now:
        login_failure(conn, "RATE_LIMITED", now)
        return RateLimited(bucket["locked_until"] - now)
    user = conn.execute("""SELECT id, status, password_salt, password_hash, password_iterations
                           FROM users WHERE username=%s FOR UPDATE""", (username,)).fetchone()
    if matches(password, user) and user["status"] == "ACTIVE":
        ttl = int(os.getenv("D_SESSION_TTL_MINUTES", "120"))
        if ttl < 1:
            raise ValueError("D_SESSION_TTL_MINUTES must be positive")
        session = issue_session(conn, user["id"], now, timedelta(minutes=ttl))
        write_event(conn, session["user"], "d.auth.login", "user", user["id"], {}, occurred_at=now)
        return session

    attempts = [t for t in bucket["attempts"] if t > now - USER_WINDOW] + [now]
    locked_until = now + USER_WINDOW if len(attempts) >= 5 else None
    conn.execute("UPDATE login_limits SET attempts=%s, locked_until=%s WHERE bucket=%s",
                 (attempts, locked_until, bucket["bucket"]))
    reason = "BAD_PASSWORD"
    if user is None:
        reason = "UNKNOWN_USER"
    elif user["status"] == "DISABLED":
        reason = "DISABLED"
    login_failure(conn, reason, now, user)
    return Problem(401, "AUTH_INVALID_CREDENTIALS", "用户名或密码错误")


def issue_session(conn, user_id, now, lifetime):
    """Issue an ordinary opaque session after the caller has authorized this user."""
    expires = now + lifetime
    token = new_token()
    digest = token_digest(token)
    conn.execute("INSERT INTO sessions(token_digest,user_id,created_at,expires_at) VALUES (%s,%s,%s,%s)",
                 (digest, user_id, now, expires))
    return {"accessToken": token, "expiresAt": utc_text(expires), "user": _session_user(conn, digest)}


def revoke_session(conn, digest, now):
    return conn.execute("""
        UPDATE sessions s SET revoked_at=%s FROM users u
        WHERE u.id=s.user_id AND s.token_digest=%s AND s.revoked_at IS NULL
            AND s.expires_at>%s AND u.status='ACTIVE'
        RETURNING u.id, u.display_name AS "displayName"
    """, (now, digest, now)).fetchone()


def logout(request):
    digest = _session_digest(request)
    now = utcnow()
    with db.connection() as conn:
        actor = revoke_session(conn, digest, now)
        if actor:
            write_event(conn, actor, "d.auth.logout", "user", actor["id"], {}, occurred_at=now)
        elif not conn.execute("SELECT 1 FROM sessions WHERE token_digest=%s AND revoked_at IS NOT NULL",
                              (digest,)).fetchone():
            raise invalid_session()


def directory(permission=None, department_id=None):
    with db.connection() as conn:
        return conn.execute("""
            SELECT id, display_name AS "displayName", department_id AS "departmentId", permissions
            FROM (SELECT u.id, u.username, u.display_name, u.department_id,
                     ARRAY(SELECT DISTINCT rp.permission FROM user_roles ur
                           JOIN role_permissions rp ON rp.role_code=ur.role_code
                           WHERE ur.user_id=u.id ORDER BY rp.permission) AS permissions
                  FROM users u WHERE u.status='ACTIVE'
                    AND (%s::text IS NULL OR u.department_id=%s)) AS active_users
            WHERE %s::text IS NULL OR %s=ANY(permissions) ORDER BY username
        """, (department_id, department_id, permission, permission)).fetchall()
