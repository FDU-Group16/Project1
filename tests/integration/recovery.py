"""X-02 timeout and retry checks. Run serially in a fresh, isolated demo stack."""
from datetime import datetime, timedelta
from time import monotonic

from client import check, eventually
from rooms import APPLICATIONS, OWNER, TASKS, _application, _detail, _events, _withdraw_pending


# expire_due_tasks scans pending approvals. Only the throwaway worker process
# advances time. Delivery uses the same instant because next_attempt_at is set
# to the expiry time, and dispatch is limited to the application under test.
_EXPIRE = """
import sys
from datetime import datetime
from uuid import UUID
from services.m2.application_service import Applications
from services.m2.approvals import expire_due_tasks
from services.m2.delivery import dispatch_one
from services.m2.runtime import configured

uid, at, count = UUID(sys.argv[1]), datetime.fromisoformat(sys.argv[2]), int(sys.argv[3])
with configured() as service:
    if expire_due_tasks(at, session_factory=service.factory) != count:
        raise SystemExit("unexpected expired task count")
    if count:
        if expire_due_tasks(at, session_factory=service.factory):
            raise SystemExit("duplicate expiration")
        timed = Applications(service.factory, service.clients, clock=lambda: at)
        for _ in range(32):
            if not dispatch_one(timed, active=False, app_id=uid):
                break
        else:
            raise SystemExit("expiry delivery did not drain")
"""


def _released(ctx, uid, status, room, slot, seats):
    eventually(lambda: _detail(ctx, uid)["m1Sync"] == "RELEASED", f"{status} 后 M1 未释放")
    check(_detail(ctx, uid)["status"] == status, f"申请未进入 {status}")
    check(ctx.seats(room, slot) == seats, f"{status} 后未恢复原座位集合")
    check(_events(ctx, room, uid) == [("ACTIVE", 1), ("RELEASED", 2)], "预占和释放来源应各一次")


def _notices(ctx, uid, category):
    inbox = ctx.call("d", "GET", "/api/v1/notifications", OWNER, params={"limit": 100})
    return [n for n in inbox["items"] if n["sourceSystem"] == "M2"
            and n["sourceRef"] == uid and n["category"] == category]


def test_IT_05(ctx):  # X-02 X-05
    """M2-08-AC1. Run the real expiry job one minute before and exactly at the deadline."""
    room, slot = ctx.room("H2-301")["id"], ctx.slot(6, 10)
    seats = ctx.seats(room, slot)
    check(seats, "IT-05 申请前应有可约座位")
    with _application(ctx, "IT-05", room, slot) as uid:
        check(ctx.seats(room, slot) == [], "IT-05 申请后未预占")
        # Check every seeded approval queue before invoking the global sweep.
        for reviewer in ("approver-ee", "venue-admin"):
            page = ctx.call("m2", "GET", TASKS, reviewer)
            check(page["total"] == 0, "存在其他待审批任务，停止推进审批时间")
        page = ctx.call("m2", "GET", TASKS, "approver-cs")
        check(page["total"] == 1 and page["items"][0]["applicationId"] == uid,
              "本轮申请并非唯一待审批任务，停止推进审批时间")
        task = page["items"][0]
        created = datetime.fromisoformat(task["createdAt"].replace("Z", "+00:00"))
        deadline = datetime.fromisoformat(task["deadlineAt"].replace("Z", "+00:00"))
        check(task["level"] == "DEPT" and deadline == created + timedelta(hours=24), "一级审批截止时间不符")
        eventually(lambda: _notices(ctx, uid, "M2_SUBMITTED"), "等待本次整室申请的提交通知")

        before = deadline - timedelta(minutes=1)
        ctx.exec_in("m2-worker", "python", "-c", _EXPIRE, uid, before.isoformat(), "0")
        app = _detail(ctx, uid)
        check(app["status"] == "PENDING_DEPT" and app["m1Sync"] == "HELD", "一级审批提前过期")
        check(not _notices(ctx, uid, "M2_EXPIRED"), "截止前出现了超时通知")

        ctx.exec_in("m2-worker", "python", "-c", _EXPIRE, uid, deadline.isoformat(), "1")
        _released(ctx, uid, "EXPIRED", room, slot, seats)
        expired = ctx.call("m2", "GET", f"{TASKS}/{task['id']}", "approver-cs")
        check(expired["status"] == "EXPIRED", "院系审批待办未过期")
        notices = eventually(lambda: _notices(ctx, uid, "M2_EXPIRED"), "申请人未收到 M2_EXPIRED")
        check(len(notices) == 1 and notices[0]["link"] == f"/m2/applications/{uid}", "超时通知重复或链接错误")
        ctx.audit(uid, "m2.application.submit", "m2.application.expire", "m2.sync.release", "m1.room_block.apply")


def test_IT_08(ctx):  # X-02
    """M2-03-AC5. Only the running worker may retry the hold when M1 comes back."""
    room, slot = ctx.room("H2-301")["id"], ctx.slot(6, 14)
    seats = ctx.seats(room, slot)
    check(seats, "IT-08 申请前应有可约座位")
    title = f"IT-08-{ctx.run_id}"
    body = dict(roomId=room, title=title, activityType="MEETING", attendeeCount=2, **slot)
    try:
        with ctx.outage("m1-api"):
            app = ctx.call("m2", "POST", APPLICATIONS, OWNER, expected=202, json=body)
            check(app["status"] == "SUBMITTING", "M1 停机期间应保留提交中的申请")
            uid = app["id"]

        started = monotonic()

        def pending():
            current = _detail(ctx, uid)
            check(current["status"] in {"SUBMITTING", "PENDING_DEPT"}, "M1 恢复后申请进入异常状态")
            return current if current["status"] == "PENDING_DEPT" else None

        held = eventually(pending, "M1 恢复后一分钟内未自动进入院系审批", timeout=60)
        check(monotonic() - started <= 60 and held["m1Sync"] == "HELD", "重试预占超时或未确认")
        check(ctx.seats(room, slot) == [], "重试后仍可预约该时段")
        check(_events(ctx, room, uid) == [("ACTIVE", 1)], "重试应只产生一次 ACTIVE")
        ctx.call("m2", "POST", f"{APPLICATIONS}/{uid}/withdraw", OWNER, json={"version": held["version"]})
        _released(ctx, uid, "WITHDRAWN", room, slot, seats)
        ctx.audit(uid, "m2.application.submit", "m2.application.withdraw", "m2.sync.release", "m1.room_block.apply")
    except Exception:
        _withdraw_pending(ctx, room, title)
        raise
