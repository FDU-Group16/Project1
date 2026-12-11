"""D-01 event payloads for D-04. The caller owns the database transaction."""
from uuid import uuid4

from services.d.audit import record
from services.platform import utcnow


def write_event(conn, actor, action, target_type, target_id, detail, *, result="SUCCESS", occurred_at=None):
    # Failed authentication cannot establish a user actor. A known account may
    # still be the target. Never persist client-supplied credentials or headers.
    audit_actor = {"type": "SYSTEM", "id": "system:d-identity"} if actor is None else {
        "type": "USER", "id": actor["id"], "displayName": actor["displayName"],
    }
    record(conn, {
        "eventId": "d:" + uuid4().hex, "sourceSystem": "D", "occurredAt": occurred_at or utcnow(),
        "actor": audit_actor, "action": action, "target": {"type": target_type, "id": target_id},
        "result": result, "detail": detail,
    })


def login_failure(conn, reason, now, user=None):
    target_type, target_id = ("user", user["id"]) if user else ("auth", "login")
    write_event(conn, None, "d.auth.login", target_type, target_id, {"reason": reason},
                result="FAILURE", occurred_at=now)


def user_change(conn, actor, action, before, after):
    # Only field names and role codes are audited. The response can also contain
    # profile data or a one-time password and must never be serialized here.
    fields = ("username", "displayName", "userType", "departmentId", "email", "roles", "status")
    changed = [field for field in fields if before.get(field) != after[field]]
    if action == "d.user.reset_password":
        changed.append("password")
    write_event(conn, actor, action, "user", after["id"], {
        "changedFields": changed, "oldRoles": before.get("roles", []), "newRoles": after["roles"],
    })


def role_change(conn, actor, action, code, old_permissions, new_permissions):
    old, new = set(old_permissions), set(new_permissions)
    write_event(conn, actor, action, "role", code, {
        "addedPermissions": sorted(new - old), "removedPermissions": sorted(old - new),
    })
