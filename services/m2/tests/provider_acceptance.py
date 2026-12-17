"""X-02 black-box checks. Run only against an explicitly provisioned local stack."""
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from uuid import uuid4


def eventually(read, expected, timeout=20):
    deadline = monotonic() + timeout
    while True:
        value = read()
        if value == expected:
            return
        if monotonic() >= deadline:
            raise AssertionError(f"Expected {expected!r}, observed {value!r}")
        sleep(0.2)


def check_stack(call, room, stop_m1=None, start_m1=None, set_task_due=None, *, rejection_only=False):
    """The launcher supplies isolated service URLs and disposable user sessions."""
    start = (datetime.now(UTC) + timedelta(days=3)).replace(hour=6, minute=0, second=0, microsecond=0)

    def slot(hours=0):
        return {key: (start + timedelta(hours=hours + shift)).isoformat().replace("+00:00", "Z")
                for key, shift in (("startsAt", 0), ("endsAt", 2))}

    def seats(hours=0):
        data = call("m1", "GET", "/api/v1/seats", "student", params=slot(hours) | {"roomId": room})
        return sorted(item["id"] for item in data["items"])

    def submit(hours=0, expected=201):
        body = dict(roomId=room, title="本地联调", activityType="MEETING", attendeeCount=2, **slot(hours))
        return call("m2", "POST", "/api/m2/v1/applications", "owner", expected=expected,
                    headers={"Idempotency-Key": str(uuid4())}, json=body)

    def detail(uid):
        return call("m2", "GET", f"/api/m2/v1/applications/{uid}", "owner")

    original = seats()
    assert original and original == seats(2)
    app = submit()
    uid = app["id"]
    assert app["status"] == "PENDING_DEPT" and app["m1Sync"] == "HELD"
    assert seats() == [] and seats(2) == original
    def pending_task(application_id, role):
        tasks = call("m2", "GET", "/api/m2/v1/approval-tasks", role)["items"]
        task, = [item for item in tasks if item["applicationId"] == application_id]
        return task

    task = pending_task(uid, "dept")
    call("m2", "POST", f"/api/m2/v1/approval-tasks/{task['id']}/reject", "dept",
         json={"version": task["version"], "reason": "时间安排需调整"})
    eventually(lambda: detail(uid)["m1Sync"], "RELEASED")
    rejected = detail(uid)
    assert rejected["status"] == "REJECTED" and seats() == original
    decision, = [e for e in rejected["timeline"] if e["label"] == "院系审批驳回"]
    assert decision["message"] == "时间安排需调整"
    assert decision["actorName"] == call("d", "GET", "/api/v1/auth/me", "dept")["displayName"]
    events = call("m1", "GET", f"/api/v1/rooms/{room}/provenance", "staff")["items"]
    assert sorted((e["action"], e["detail"]["revision"]) for e in events
                  if e["sourceSystem"] == "M2" and e["sourceId"] == uid) == [("ACTIVE", 1), ("RELEASED", 2)]
    print("PASS IT-04: submit -> M1 held only requested half-open interval -> B rejection -> seats restored; one ACTIVE and one RELEASED", flush=True)

    if rejection_only:
        return

    def notices(role):
        return set(n["category"] for n in call("d", "GET", "/api/v1/notifications", role)["items"]
                   if n["sourceRef"] == uid)

    eventually(lambda: notices("owner"), {"M2_SUBMITTED", "M2_REJECTED"})
    eventually(lambda: notices("dept"), {"M2_TASK_ASSIGNED"})
    def audit_actions():
        events = call("d", "GET", "/api/v1/audit-events", "staff", params={"targetId": uid})["items"]
        return {e["action"] for e in events}
    eventually(audit_actions, {"m2.application.submit", "m2.approval.reject", "m2.sync.release"})
    print("PASS D-03 inboxes and D-04 persistent audit via HTTP", flush=True)

    booking = call("m1", "POST", "/api/v1/reservations", "student", headers={"Idempotency-Key": str(uuid4())},
                   json=slot() | {"startsAt": slot(1)["startsAt"], "roomId": room, "seatId": original[0]})
    assert submit(expected=409)["code"] == "ROOM_HAS_PERSONAL_RESERVATIONS"
    conflicts = call("m2", "GET", "/api/m2/v1/applications", "owner", params={"status": "CONFLICT"})
    assert conflicts["total"] == 1 and conflicts["items"][0]["status"] == "CONFLICT"
    reservation = call("m1", "GET", "/api/v1/reservations/" + booking["id"], "student")
    assert reservation["status"] == "RESERVED"
    call("m1", "POST", "/api/v1/reservations/" + booking["id"] + "/cancel", "student")
    assert seats() == original
    print("PASS IT-07: real personal reservation refused room block and was preserved", flush=True)

    stop_m1()
    delayed = submit(hours=2, expected=202)
    assert delayed["status"] == "SUBMITTING"
    start_m1()
    uid = delayed["id"]
    eventually(lambda: detail(uid)["status"], "PENDING_DEPT")
    assert seats(2) == []
    events = call("m1", "GET", f"/api/v1/rooms/{room}/provenance", "staff")["items"]
    assert [e["action"] for e in events if e["sourceSystem"] == "M2" and e["sourceId"] == uid] == ["ACTIVE"]
    call("m2", "POST", f"/api/m2/v1/applications/{uid}/withdraw", "owner",
         json={"version": detail(uid)["version"]})
    eventually(lambda: detail(uid)["m1Sync"], "RELEASED")
    assert seats(2) == original
    print("PASS IT-08: M1 offline -> 202 -> worker retry after restart -> held -> withdraw -> released", flush=True)

    approved_id = submit()["id"]
    call("m2", "GET", "/api/m2/v1/rooms", "student", expected=403)
    call("m2", "GET", f"/api/m2/v1/applications/{approved_id}", "dept", expected=404)
    for role, label, status in (("dept", "院系审批通过", "PENDING_VENUE"), ("venue", "场地审批通过", "APPROVED")):
        task = pending_task(approved_id, role)
        comment = f"{label}，同意安排"
        call("m2", "POST", f"/api/m2/v1/approval-tasks/{task['id']}/approve", role,
             json={"version": task["version"], "comment": comment})
        result = detail(approved_id)
        assert result["status"] == status and result["m1Sync"] == "HELD"
        event, = [entry for entry in result["timeline"] if entry["label"] == label]
        assert event["actorName"] == call("d", "GET", "/api/v1/auth/me", role)["displayName"]
        assert event["message"] == comment
    assert seats() == [] and seats(2) == original
    print("PASS both approvals with approver names and comments, continued hold, and applicant access rules", flush=True)

    expiring_id = submit(hours=2)["id"]
    set_task_due(expiring_id)
    eventually(lambda: detail(expiring_id)["m1Sync"], "RELEASED")
    expired = detail(expiring_id)
    assert expired["status"] == "EXPIRED" and seats(2) == original
    assert [entry["label"] for entry in expired["timeline"]].count("院系审批超时撤销") == 1
    print("PASS real worker expired due approval and restored seats", flush=True)

def main():
    """Run IT-04 against a seeded, isolated loopback environment with an active worker."""
    import argparse
    import os
    from urllib.parse import urlsplit

    import httpx

    parser = argparse.ArgumentParser(description=main.__doc__)
    for service in ("d", "m1", "m2"):
        parser.add_argument(f"--{service}", required=True, help="Local HTTP base URL")
    parser.add_argument("--room", default="demo-H2-301")
    args = parser.parse_args()
    urls = {name: getattr(args, name).rstrip("/") for name in ("d", "m1", "m2")}
    for url in urls.values():
        parsed = urlsplit(url)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            parser.error("Use only loopback HTTP services in an isolated test environment")
    sessions = {role: os.environ[f"M2_IT_{role.upper()}_TOKEN"] for role in ("owner", "student", "dept", "staff")}
    with httpx.Client(timeout=5, trust_env=False) as http:
        def call(service, method, path, role, expected=200, **kwargs):
            headers = {"Authorization": "Bearer " + sessions[role], **kwargs.pop("headers", {})}
            response = http.request(method, urls[service] + path, headers=headers, **kwargs)
            if response.status_code != expected:
                raise AssertionError(f"{method} {path} returned {response.status_code}, expected {expected}")
            return response.json()

        check_stack(call, args.room, rejection_only=True)


if __name__ == "__main__":
    main()
