"""Invited role testing on shared staging. Only the staging Compose overlay mounts this module."""
import argparse
from contextlib import asynccontextmanager
from datetime import timedelta
import hashlib
import os
import re
from urllib.parse import urlsplit

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from services.d.identity import auth
from services.d.identity.audit_log import write_event
from services.d.identity.router import LoginResult
from services.d.identity.security import new_token, token_digest
from services.d.identity.seed import DEMO_USERS
from services.d.main import create_app
from services.platform import Problem, utc_text, utcnow


NAMES = frozenset(account[0] for account in DEMO_USERS)
INVITE_TTL = timedelta(minutes=10)
GRANT_TTL = timedelta(hours=2)
COOKIE = "staging_picker_grant"
router = APIRouter(route_class=auth.IdentityRoute)
SCHEMA = """
CREATE TABLE IF NOT EXISTS d.staging_picker_grants (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    invite_digest bytea UNIQUE,
    grant_digest bytea UNIQUE,
    expires_at timestamptz NOT NULL,
    last_session_digest bytea,
    CHECK (invite_digest IS NULL OR grant_digest IS NULL)
)
"""


class Invitation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    invite: str = Field(min_length=1, max_length=100)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    username: str = Field(min_length=1, max_length=32)


def origin():
    text = os.getenv("STAGING_PICKER_ORIGIN", "")
    url = urlsplit(text)
    if (os.getenv("APP_ENV") != "staging" or not url.hostname or url.username is not None or
            url.password is not None or url.path or url.query or url.fragment or
            (url.scheme != "https" and not (url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")))):
        raise Problem(503, "PICKER_UNAVAILABLE", "请使用已配置的 HTTPS 开发站或本机 SSH 入口")
    return text


def check_request(request):
    if request.headers.get("origin") != origin() or request.headers.get("sec-fetch-site") == "cross-site":
        raise Problem(403, "PICKER_ORIGIN_DENIED", "选角只允许来自本站的请求")
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/json":
        raise Problem(415, "PICKER_JSON_REQUIRED", "选角请求须使用 JSON")


def choice_digest(kind, value):
    if not isinstance(value, str) or not re.fullmatch(kind + r"\.[A-Za-z0-9_-]{43}", value):
        return None
    return hashlib.sha256(("staging-picker/v1/" + kind + "/" + value).encode("ascii")).digest()


def initialize():
    with auth.db.connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('d:staging-picker:init'))")
        conn.execute(SCHEMA)


def invite():
    origin()
    initialize()
    value = "invite." + new_token()
    with auth.db.connection() as conn:
        conn.execute("DELETE FROM d.staging_picker_grants WHERE expires_at <= now()")
        grant = conn.execute("""INSERT INTO d.staging_picker_grants(invite_digest,expires_at)
                                VALUES (%s,%s) RETURNING id""",
                             (choice_digest("invite", value), utcnow() + INVITE_TTL)).fetchone()
        write_event(conn, None, "d.staging_picker.invite", "picker", str(grant["id"]), {})
    return value


def set_grant_cookie(response, value, expiry):
    seconds = max(0, int((expiry - utcnow()).total_seconds()))
    response.set_cookie(COOKIE, value, max_age=seconds, path="/test", httponly=True,
                        secure=origin().startswith("https://"), samesite="strict")


@router.post("/test/activate", status_code=204)
def activate(body: Invitation, request: Request, response: Response):
    check_request(request)
    value = "grant." + new_token()
    now = utcnow()
    with auth.db.connection() as conn:
        grant = conn.execute("""
            UPDATE d.staging_picker_grants SET invite_digest=NULL,grant_digest=%s,expires_at=%s
            WHERE invite_digest=%s AND expires_at>%s RETURNING id,expires_at
        """, (choice_digest("grant", value), now + GRANT_TTL, choice_digest("invite", body.invite), now)).fetchone()
        if not grant:
            raise Problem(403, "PICKER_INVITE_INVALID", "邀请已使用、已过期或无效")
        # Replacing a browser's valid grant keeps its previous identity until a successful switch.
        previous = conn.execute("""
            UPDATE d.staging_picker_grants SET grant_digest=NULL,last_session_digest=NULL,expires_at=%s
            FROM (SELECT id AS previous_id,last_session_digest AS previous_session FROM d.staging_picker_grants
                  WHERE grant_digest=%s AND expires_at>%s FOR UPDATE) old
            WHERE id=old.previous_id RETURNING old.previous_session
        """, (now, choice_digest("grant", request.cookies.get(COOKIE)), now)).fetchone()
        if previous:
            conn.execute("UPDATE d.staging_picker_grants SET last_session_digest=%s WHERE id=%s",
                         (previous["previous_session"], grant["id"]))
        write_event(conn, None, "d.staging_picker.activate", "picker", str(grant["id"]), {}, occurred_at=now)
    set_grant_cookie(response, value, grant["expires_at"])


def existing_actor(conn, request):
    scheme, _, raw = request.headers.get("authorization", "").partition(" ")
    digest = token_digest(raw) if scheme.lower() == "bearer" else None
    if not digest:
        return None, None
    try:
        conn.execute("SELECT 1 FROM sessions WHERE token_digest=%s FOR UPDATE", (digest,))
        return auth._session_user(conn, digest), digest
    except Problem as error:
        if error.code != "AUTH_TOKEN_INVALID":
            raise
        return None, None


@router.post("/test/session", response_model=LoginResult)
def select(body: Selection, request: Request, response: Response):
    check_request(request)
    if body.username not in NAMES:
        raise Problem(403, "PICKER_ACCOUNT_UNAVAILABLE", "请选择已启用的演示账号")
    now = utcnow()
    new_grant_cookie = None
    with auth.db.connection() as conn:
        grant = conn.execute("""SELECT id,expires_at,last_session_digest FROM d.staging_picker_grants
                                WHERE grant_digest=%s AND expires_at>%s FOR UPDATE""",
                             (choice_digest("grant", request.cookies.get(COOKIE)), now)).fetchone()
        actor, active_digest = existing_actor(conn, request)
        if not grant:
            # Only a pre-existing D login for the designated privileged demo account can authorize
            # a new browser. A session issued by this selector cannot renew or delegate its grant.
            if (not actor or actor["username"] != "sysadmin" or
                    not {"user:manage", "role:manage"} <= set(actor["permissions"]) or
                    conn.execute("SELECT 1 FROM d.staging_picker_grants WHERE last_session_digest=%s",
                                 (active_digest,)).fetchone()):
                raise Problem(403, "PICKER_AUTHORIZATION_REQUIRED", "请通过测试邀请进入")
            new_grant_cookie = "grant." + new_token()
            grant = conn.execute("""INSERT INTO d.staging_picker_grants(grant_digest,expires_at)
                    VALUES (%s,LEAST(%s,%s::timestamptz)) RETURNING id,expires_at,last_session_digest""",
                                 (choice_digest("grant", new_grant_cookie), now + GRANT_TTL,
                                  actor["sessionExpiresAt"])).fetchone()
            write_event(conn, actor, "d.staging_picker.authorize", "picker", str(grant["id"]), {}, occurred_at=now)
        target = conn.execute("SELECT id FROM users WHERE username=%s AND status='ACTIVE' FOR SHARE",
                              (body.username,)).fetchone()
        if not target:
            raise Problem(403, "PICKER_ACCOUNT_UNAVAILABLE", "请选择已启用的演示账号")
        limit = auth._record_ip_attempt(conn, "staging-picker:" + str(grant["id"]), now)
        if limit:
            raise limit
        revoke = {grant["last_session_digest"]}
        if actor and actor["username"] in NAMES:
            revoke.add(active_digest)
        for old in revoke - {None}:
            conn.execute("UPDATE sessions SET revoked_at=%s WHERE token_digest=%s AND revoked_at IS NULL", (now, old))
        raw = new_token()
        digest = token_digest(raw)
        expires = min(grant["expires_at"], now + timedelta(minutes=int(os.getenv("D_SESSION_TTL_MINUTES", "120"))))
        conn.execute("INSERT INTO sessions(token_digest,user_id,created_at,expires_at) VALUES (%s,%s,%s,%s)",
                     (digest, target["id"], now, expires))
        conn.execute("UPDATE d.staging_picker_grants SET last_session_digest=%s WHERE id=%s", (digest, grant["id"]))
        user = auth._session_user(conn, digest)
        write_event(conn, actor, "d.staging_picker.select", "user", target["id"],
                    {"authorizationId": str(grant["id"])}, occurred_at=now)
    if new_grant_cookie:
        set_grant_cookie(response, new_grant_cookie, grant["expires_at"])
    return {"accessToken": raw, "expiresAt": utc_text(expires), "user": user}


app = create_app()
normal_lifespan = app.router.lifespan_context


@asynccontextmanager
async def staging_lifespan(application):
    async with normal_lifespan(application):
        try:
            origin()
        except (Problem, ValueError):
            pass  # An unavailable picker must leave the normal shared D application usable.
        else:
            initialize()
        yield


app.router.lifespan_context = staging_lifespan
app.include_router(router)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("invite",))
    parser.parse_args()
    print(invite())
