"""Public synthetic identity selector, mounted only in the isolated staging sandbox."""
from contextlib import asynccontextmanager
from datetime import timedelta
import os
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from services.d.identity import auth
from services.d.identity.audit_log import write_event
from services.d.identity.router import LoginResult
from services.d.identity.security import new_token, token_digest
from services.d.identity.seed import DEMO_USERS
from services.d.main import create_app
from services.platform import Problem, utc_text, utcnow


DEMO_NAMES = frozenset(account[0] for account in DEMO_USERS)
SESSION_LIFETIME = timedelta(minutes=15)
router = APIRouter(route_class=auth.IdentityRoute)


class SelectAccount(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    username: Annotated[str, Field(min_length=1, max_length=32)]


def require_sandbox(conn):
    if (os.getenv("APP_ENV") != "demo-sandbox" or
            os.getenv("D_IDENTITY_URL") != "http://d-api:3104"):
        raise Problem(503, "SANDBOX_UNAVAILABLE", "沙盒运行环境配置不匹配")
    # The operator adds the marker while provisioning a separate PostgreSQL instance.
    # The application role cannot create databases or change this database's comment.
    verified = conn.execute("""
        SELECT 1 FROM pg_catalog.pg_database db JOIN pg_catalog.pg_roles r ON r.rolname=current_user
        WHERE db.datname=current_database() AND db.datname='campus_demo_d'
          AND current_user='campus_demo_d_app' AND session_user=current_user
          AND NOT (r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls)
          AND NOT pg_catalog.pg_has_role(r.oid, db.datdba, 'MEMBER')
          AND pg_catalog.shobj_description(db.oid, 'pg_database')='project1:public-demo-sandbox:d:v1'
    """).fetchone()
    if not verified:
        raise Problem(503, "SANDBOX_UNAVAILABLE", "未能确认独立的演示数据库")


def selector_limit(conn, now):
    bucket = auth._lock_bucket(conn, "sandbox", "public-selector")
    attempts = [time for time in bucket["attempts"] if time > now - auth.IP_WINDOW]
    if len(attempts) >= 60:
        raise auth.RateLimited(attempts[0] + auth.IP_WINDOW - now)
    conn.execute("UPDATE login_limits SET attempts=%s WHERE bucket=%s", (attempts + [now], bucket["bucket"]))


def issue_session(conn, user_id, now, lifetime):
    """Issue an ordinary opaque session after the caller has authorized this user."""
    expires = now + lifetime
    token = new_token()
    digest = token_digest(token)
    conn.execute("INSERT INTO sessions(token_digest,user_id,created_at,expires_at) VALUES (%s,%s,%s,%s)",
                 (digest, user_id, now, expires))
    return {"accessToken": token, "expiresAt": utc_text(expires), "user": auth._session_user(conn, digest)}


def revoke_session(conn, digest, now):
    return conn.execute("""
        UPDATE sessions s SET revoked_at=%s FROM users u
        WHERE u.id=s.user_id AND s.token_digest=%s AND s.revoked_at IS NULL
            AND s.expires_at>%s AND u.status='ACTIVE'
        RETURNING u.id, u.display_name AS "displayName"
    """, (now, digest, now)).fetchone()


@router.post("/test/session", response_model=LoginResult)
def select_account(body: SelectAccount, request: Request):
    if body.username not in DEMO_NAMES:
        raise Problem(403, "SANDBOX_ACCOUNT_UNAVAILABLE", "请选择已启用的演示账号")
    with auth.db.connection() as conn:
        require_sandbox(conn)
        now = utcnow()
        selector_limit(conn, now)
        target = conn.execute("SELECT id FROM users WHERE username=%s AND status='ACTIVE' FOR SHARE",
                              (body.username,)).fetchone()
        if not target:
            raise Problem(403, "SANDBOX_ACCOUNT_UNAVAILABLE", "请选择已启用的演示账号")
        # Unknown or expired bearer credentials cannot identify an actor in this database.
        scheme, _, value = request.headers.get("authorization", "").partition(" ")
        prior = token_digest(value) if scheme.lower() == "bearer" else None
        previous_actor = revoke_session(conn, prior, now) if prior else None
        session = issue_session(conn, target["id"], now, SESSION_LIFETIME)
        write_event(conn, previous_actor, "d.sandbox.select", "user", target["id"],
                    {"username": body.username}, occurred_at=now)
        return session


app = create_app()
original_lifespan = app.router.lifespan_context


@asynccontextmanager
async def isolated_lifespan(application):
    # Verify before normal D startup can migrate or serve any database.
    with auth.db.connection() as conn:
        require_sandbox(conn)
    async with original_lifespan(application):
        yield


app.router.lifespan_context = isolated_lifespan
app.include_router(router)
