"""D-02 consumer adapter for D-01 identity."""

from dataclasses import dataclass
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import Header

from services.platform import Problem


@dataclass(frozen=True)
class Identity:
    id: str
    department_id: str | None
    permissions: frozenset[str]

    @property
    def can_read_all(self) -> bool:
        return bool(self.permissions & {"room:manage", "operations:read", "approval:venue", "repair:dispatch"})


def identity_mode() -> str:
    return "real-http"


def bearer(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer ") or not authorization[7:].strip():
        raise Problem(401, "AUTHENTICATION_REQUIRED", "A bearer token is required")
    return authorization[7:].strip()


def parse_identity(value) -> Identity:
    if (not isinstance(value, dict) or not isinstance(value.get("id"), str) or not value["id"].strip()
            or "departmentId" not in value
            or not (value["departmentId"] is None or isinstance(value["departmentId"], str) and value["departmentId"].strip())
            or not isinstance(value.get("permissions"), list)
            or not all(isinstance(p, str) and p for p in value["permissions"])):
        raise Problem(503, "IDENTITY_INVALID_RESPONSE", "Identity provider returned an invalid response")
    return Identity(value["id"], value["departmentId"], frozenset(value["permissions"]))


class NoIdentityRedirect(HTTPRedirectHandler):
    """Never forward user credentials to a redirected identity endpoint."""

    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def current_identity(authorization: str | None = Header(default=None)) -> Identity:
    token = bearer(authorization)
    base = os.getenv("D_IDENTITY_URL", "").rstrip("/")
    if not base:
        raise Problem(503, "IDENTITY_NOT_CONFIGURED", "Identity provider is not configured")
    if not base.startswith(("https://", "http://")):
        raise Problem(503, "IDENTITY_NOT_CONFIGURED", "Identity provider URL is invalid")
    request = Request(base + "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    try:
        with build_opener(NoIdentityRedirect()).open(request, timeout=5) as response:
            # Bound responses so an unhealthy provider cannot exhaust the process.
            data = response.read(65537)
            if len(data) > 65536:
                raise Problem(503, "IDENTITY_INVALID_RESPONSE", "Identity response is too large")
            value = json.loads(data)
    except HTTPError as exc:
        if exc.code in {401, 403}:
            raise Problem(401, "INVALID_IDENTITY", "Identity token is invalid") from exc
        raise Problem(503, "IDENTITY_UNAVAILABLE", "Identity provider is unavailable") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise Problem(503, "IDENTITY_UNAVAILABLE", "Identity provider is unavailable") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise Problem(503, "IDENTITY_INVALID_RESPONSE", "Identity provider returned invalid JSON") from exc
    return parse_identity(value)


def require_admin(identity: Identity):
    if "room:manage" not in identity.permissions:
        raise Problem(403, "PERMISSION_DENIED", "room:manage permission is required")
