"""M3 lifecycle evidence for D-03/D-04. HTTP substitutes only the remote service."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json

import httpx
import pytest
from sqlalchemy import select

from services.m3.database import outbox
from services.m3.d_client import DClient
from services.m3.m1_client import SyncFailure
from services.m3.tests.test_independent import (
    ADMIN, OTHER, REPORTER, TECH, TECH2, act, create, peer_server, system, worker_for,
)
from services.m3.worker import Worker


def jobs(service, kind):
    with service.db.transaction() as connection:
        return connection.execute(select(outbox).where(outbox.c.kind == kind)).mappings().all()


def direct_recipients(service, category):
    return Counter(job["payload"]["recipientId"] for job in jobs(service, "NOTIFICATION")
                   if job["payload"].get("category") == category)


def audit_actions(service):
    return Counter(job["payload"]["action"] for job in jobs(service, "AUDIT"))


def test_D_04_02_M3_lifecycle_records_actions_and_D_03_05_recipients(system):
    service, _ = system
    order = create(service)
    assert create(service)["id"] == order["id"]
    act(service, order, "assign", ADMIN, assigneeId=TECH.id)
    act(service, order, "assign", ADMIN, assigneeId=TECH2.id)
    assert direct_recipients(service, "M3_ASSIGNED") == {REPORTER.id: 2, TECH.id: 2, TECH2.id: 1}
    with peer_server() as m1:
        worker = worker_for(service, m1)
        act(service, order, "start", TECH2)
        assert not direct_recipients(service, "M3_IN_PROGRESS")
        assert worker.run_once(kinds=("M1",))
        assert direct_recipients(service, "M3_IN_PROGRESS") == {REPORTER.id: 1}
        act(service, order, "complete", TECH2, note="维修完毕")
        act(service, order, "reject", REPORTER, note="仍需返工")
        act(service, order, "complete", TECH2, note="完成返工")
        act(service, order, "accept", ADMIN, note="代为验收")
        assert not direct_recipients(service, "M3_CLOSED")
        assert worker.run_once(kinds=("M1",))
        act(service, order, "rate", REPORTER, score=5)
    assert direct_recipients(service, "M3_COMPLETED") == {REPORTER.id: 2}
    assert direct_recipients(service, "M3_REWORK") == {TECH2.id: 1}
    assert direct_recipients(service, "M3_CLOSED") == {REPORTER.id: 1, TECH2.id: 1}
    assert audit_actions(service) == {
        f"m3.work_order.{action}": count for action, count in [
            ("create", 1), ("assign", 1), ("reassign", 1), ("start", 1), ("complete", 2),
            ("reject", 1), ("accept_on_behalf", 1), ("rate", 1),
        ]
    }
    for job in jobs(service, "AUDIT"):
        event = job["payload"]
        assert event["target"] == {"type": "work_order", "id": order["id"], "code": order["code"]}
        assert event["occurredAt"].endswith("Z") and event["result"] == "SUCCESS"
        assert event["actor"]["type"] == "USER"
    accepted = create(service, key="self-accept")
    act(service, accepted, "assign", ADMIN, assigneeId=TECH.id)
    act(service, accepted, "start", TECH)
    with peer_server() as m1:
        assert worker_for(service, m1).run_once(kinds=("M1",))
    act(service, accepted, "complete", TECH, note="修复完成")
    act(service, accepted, "accept", REPORTER)
    cancelled = create(service, key="cancel")
    act(service, cancelled, "cancel", REPORTER, note="报修撤回")
    assert audit_actions(service)["m3.work_order.accept"] == audit_actions(service)["m3.work_order.cancel"] == 1


def test_M3_09_D_03_05_dispatch_fanout_and_stable_retry_receipts(system):
    service, clock = system
    order = create(service)
    act(service, order, "assign", ADMIN, assigneeId=TECH.id)
    clock.advance(hours=48)
    with ThreadPoolExecutor(max_workers=3) as pool:
        assert sum(pool.map(lambda _: service.scan_sla(), range(3))) == 1

    # TECH also dispatches. The directory may list the same user twice.
    auth = "synthetic-d-m3-token"
    posts = []
    fail_once = True

    def respond(request):
        nonlocal fail_once
        assert request.headers["Authorization"] == "Bearer " + auth
        if request.method == "GET":
            assert request.url.path == "/internal/v1/users"
            assert request.url.params == httpx.QueryParams({"permission": "repair:dispatch"})
            return httpx.Response(200, json={"items": [
                {"id": user, "permissions": ["repair:dispatch"]} for user in (ADMIN.id, TECH.id, ADMIN.id)
            ]})
        payload = json.loads(request.content)
        posts.append((request.url.path, payload))
        if fail_once and payload.get("category") == "M3_ESCALATED" and payload["recipientId"] == TECH.id:
            fail_once = False
            return httpx.Response(503)
        receipt = {"eventId": payload["eventId"], "status": "accepted"}
        if request.url.path == "/internal/v1/notifications":
            receipt["notificationId"] = "n-test"
        else:
            assert request.url.path == "/internal/v1/audit-events"
        return httpx.Response(200, json=receipt)

    worker = Worker(service, None, DClient("http://d.test", auth, transport=httpx.MockTransport(respond)))
    def drain():
        for _ in range(32):
            if not worker.run_once():
                return
        pytest.fail("D outbox did not drain")

    drain()
    assert direct_recipients(service, "M3_SUBMITTED") == {ADMIN.id: 1, TECH.id: 1}
    assert direct_recipients(service, "M3_ESCALATED") == {ADMIN.id: 1, TECH.id: 1}
    escalation = next(job["payload"] for job in jobs(service, "AUDIT") if job["payload"]["action"].endswith(".escalate"))
    assert escalation["actor"] == {"type": "SYSTEM", "id": "system:m3-worker"}
    retried = next(job for job in jobs(service, "NOTIFICATION") if job["status"] == "pending")
    assert retried["attempts"] == 1 and retried["error"]
    clock.advance(seconds=1)
    drain()
    assert all(job["status"] == "succeeded" for kind in ("NOTIFICATION", "AUDIT") for job in jobs(service, kind))
    matching = [p for path, p in posts if p["eventId"] == retried["payload"]["eventId"]]
    assert matching == [retried["payload"], retried["payload"]]
    for path, payload in posts:
        assert payload["sourceSystem"] == "M3"
        if path == "/internal/v1/notifications":
            assert payload["sourceRef"] == order["id"] and payload["link"] == f'/m3/orders/{order["id"]}'
            assert order["code"] in payload["body"]


def test_M3_11_failed_sync_notifies_once_manual_retry_audited(system):
    service, clock = system
    order = create(service)
    act(service, order, "assign", ADMIN, assigneeId=TECH.id)
    act(service, order, "start", TECH)
    with peer_server() as m1:
        m1.responses = [503] * 5
        worker = worker_for(service, m1)
        for delay in (0, 1, 5, 30, 120):
            clock.advance(seconds=delay)
            assert worker.run_once(kinds=("M1",))
        assert not worker.run_once(kinds=("M1",))
        failures = [j["payload"] for j in jobs(service, "NOTIFICATION") if j["payload"].get("message", {}).get("category") == "M3_SYNC_FAILED"]
        assert len(failures) == 1 and failures[0]["recipientPermission"] == "repair:dispatch"
        act(service, order, "retry-sync", ADMIN)
        assert audit_actions(service)["m3.sync.retry"] == 1
        assert worker.run_once(kinds=("M1",))
        assert direct_recipients(service, "M3_IN_PROGRESS") == {REPORTER.id: 1}


def test_D_03_05_concurrent_directory_claim_and_expired_lease_expand_once(system):
    service, clock = system
    create(service)
    workers = [Worker(service, None), Worker(service, None)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(lambda worker: worker.claim(kinds=("NOTIFICATION",)), workers))
    [original] = [job for job in claims if job is not None]
    clock.advance(seconds=31)
    renewed = workers[1].claim(kinds=("NOTIFICATION",))
    assert renewed["id"] == original["id"] and renewed["lease_token"] != original["lease_token"]
    assert not workers[0].settle(original, recipients={REPORTER.id})
    assert workers[1].settle(renewed, recipients={ADMIN.id, TECH.id})
    assert not workers[1].settle(renewed, recipients={OTHER.id})
    assert direct_recipients(service, "M3_SUBMITTED") == {ADMIN.id: 1, TECH.id: 1}


@pytest.mark.parametrize("kind,receipt", [
    ("AUDIT", {"eventId": "wrong", "status": "accepted"}),
    ("NOTIFICATION", {"eventId": "expected", "status": "accepted"}),
    ("NOTIFICATION", {"eventId": "expected", "status": "rejected", "notificationId": "n"}),
])
def test_D_03_D_04_receipt_must_match(kind, receipt):
    client = DClient("http://d.test", "synthetic-service-token",
                     transport=httpx.MockTransport(lambda request: httpx.Response(202, json=receipt)))
    with pytest.raises(SyncFailure) as error:
        client.deliver(kind, {"eventId": "expected"})
    assert not error.value.retryable
