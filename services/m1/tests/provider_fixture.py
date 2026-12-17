"""Test-only responses at the external D HTTP boundary."""

from services.platform import Problem

IDENTITIES = {
    "dev-student-cs": ("cs", ["seat:reserve"]),
    "dev-student-ee": ("ee", ["seat:reserve"]),
    "dev-room-admin": (None, ["room:manage"]),
    "dev-config-admin": (None, ["config:manage"]),
    "dev-operator": (None, ["operations:read"]),
}


def request_d(path, token, payload=None):
    if path == "/api/v1/auth/me":
        identity = IDENTITIES.get(token)
        if identity is None:
            raise Problem(401, "UNAUTHORIZED", "Unknown test identity")
        department, permissions = identity
        return {"id": token, "departmentId": department, "permissions": permissions}
    if path in ("/internal/v1/notifications", "/internal/v1/audit-events"):
        return {"eventId": payload["eventId"], "status": "accepted"}
    raise AssertionError(f"Unexpected D path in test: {path}")
