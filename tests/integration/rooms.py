"""X-02 through the Web gateway. IT-06 leaves an approved hold in the disposable demo DB."""

from contextlib import contextmanager

from client import check, eventually


APPLICATIONS = "/api/m2/v1/applications"
TASKS = "/api/m2/v1/approval-tasks"
RESERVATIONS = "/api/v1/reservations"
OWNER = "leader-cs"
STUDENT = "stu-cs-01"


def _detail(ctx, uid):
    return ctx.call("m2", "GET", f"{APPLICATIONS}/{uid}", OWNER)


def _withdraw_pending(ctx, room, title):
    # The POST may have committed even if its HTTP status or response was unexpected.
    page = ctx.call("m2", "GET", APPLICATIONS, OWNER, params={"status": "PENDING"})
    matches = [a for a in page["items"] if a["title"] == title and a["roomId"] == room]
    if not matches:
        return
    check(len(matches) == 1, "本轮待审批申请不唯一，停止清理")
    uid = matches[0]["id"]

    def settled():
        app = _detail(ctx, uid)
        return app if app["status"] != "SUBMITTING" else None

    app = eventually(settled, "等待本次申请结束提交以便清理")
    if app["status"] in ("PENDING_DEPT", "PENDING_VENUE"):
        ctx.call("m2", "POST", f"{APPLICATIONS}/{uid}/withdraw", OWNER,
                 json={"version": app["version"]})
        eventually(lambda: _detail(ctx, uid)["m1Sync"] == "RELEASED", "撤回后 M1 未释放")


@contextmanager
def _application(ctx, case, room, slot, *, conflict=False):
    title = f"{case}-{ctx.run_id}"
    body = dict(roomId=room, title=title, activityType="MEETING", attendeeCount=2, **slot)
    try:
        app = ctx.call("m2", "POST", APPLICATIONS, OWNER, expected=409 if conflict else 201, json=body)
        if conflict:
            check(app.get("status") == 409 and app.get("code") == "ROOM_HAS_PERSONAL_RESERVATIONS",
                  "已有个人预约时应返回 409 ROOM_HAS_PERSONAL_RESERVATIONS")
            page = ctx.call("m2", "GET", APPLICATIONS, OWNER, params={"status": "CONFLICT"})
            matches = [a for a in page["items"] if a["title"] == title and a["roomId"] == room]
            check(len(matches) == 1 and matches[0]["status"] == "CONFLICT", "未找到本次冲突申请")
            yield matches[0]["id"]
        else:
            check(app["status"] == "PENDING_DEPT" and app["m1Sync"] == "HELD", "提交未成功预占")
            yield app["id"]
    except Exception:
        try:
            _withdraw_pending(ctx, room, title)
        except Exception as cleanup_error:
            print(f"撤回本次未审批申请失败 ({type(cleanup_error).__name__})")
        raise


def _decide(ctx, uid, reviewer, decision, **fields):
    tasks = ctx.call("m2", "GET", TASKS, reviewer)["items"]
    pending = [t for t in tasks if t["applicationId"] == uid and t["status"] == "PENDING"]
    check(len(pending) == 1, f"{reviewer} 应恰有一个本次申请的待办")
    task = pending[0]
    ctx.call("m2", "POST", f"{TASKS}/{task['id']}/{decision}", reviewer,
             json={"version": task["version"], **fields})


def _events(ctx, room, uid):
    return sorted((e["action"], e["detail"]["revision"]) for e in ctx.provenance(room, "M2", uid))


def test_IT_04(ctx):  # X-02 X-03 X-07
    """院系驳回后，整室预占应按原范围释放。"""
    room = ctx.room("H2-301")["id"]
    slot, adjacent = ctx.slot(3, 14), ctx.slot(3, 16)
    before, after = ctx.seats(room, slot), ctx.seats(room, adjacent)
    check(before and after, "测试时段及相邻时段应有可约座位")
    with _application(ctx, "IT-04", room, slot) as uid:
        check(ctx.seats(room, slot) == [], "提交后仍可预约预占时段")
        check(ctx.seats(room, adjacent) == after, "预占影响相邻时段")
        check(_events(ctx, room, uid) == [("ACTIVE", 1)], "预占来源记录异常")
        _decide(ctx, uid, "approver-cs", "reject", reason="活动时间需重新安排")
        eventually(lambda: _detail(ctx, uid)["m1Sync"] == "RELEASED", "驳回后 M1 未释放")
        check(_detail(ctx, uid)["status"] == "REJECTED", "申请未被驳回")
        check(ctx.seats(room, slot) == before, "驳回后原座位未完整恢复")
        check(_events(ctx, room, uid) == [("ACTIVE", 1), ("RELEASED", 2)], "预占与释放应各一条")
        ctx.audit(uid, "m2.application.submit", "m2.approval.reject", "m2.sync.release", "m1.room_block.apply")


def test_IT_06(ctx):  # X-02
    """仅限一次性演示库。两级通过后，当前 M2 不支持取消已批准的申请。"""
    room, slot = ctx.room("H2-301")["id"], ctx.slot(4, 14)
    seats = ctx.seats(room, slot)
    check(seats, "审批前应有可约座位")
    with _application(ctx, "IT-06", room, slot) as uid:
        for reviewer, status in (("approver-cs", "PENDING_VENUE"), ("venue-admin", "APPROVED")):
            _decide(ctx, uid, reviewer, "approve", comment="同意本次活动安排")
            app = _detail(ctx, uid)
            check(app["status"] == status and app["m1Sync"] == "HELD", f"{status} 阶段未保留预占")
            check(ctx.seats(room, slot) == [], f"{status} 阶段仍有座位可约")
        body = dict(roomId=room, seatId=seats[0], **slot)
        try:
            result = ctx.call("m1", "POST", RESERVATIONS, STUDENT, expected=409, json=body)
        except Exception:
            # The seat was free before the hold. Only undo an exact match in this student's account.
            try:
                current = ctx.call("m1", "GET", RESERVATIONS, STUDENT)["items"]
                matches = [b for b in current if b["status"] == "RESERVED"
                           and all(b[k] == v for k, v in body.items())]
                if len(matches) == 1:
                    ctx.call("m1", "POST", f"{RESERVATIONS}/{matches[0]['id']}/cancel", STUDENT)
            except Exception as cleanup_error:
                print(f"取消意外创建的个人预约失败 ({type(cleanup_error).__name__})")
            raise
        check(result.get("status") == 409 and result.get("code") == "ROOM_BLOCKED",
              "两级通过后学生预约应返回 409 ROOM_BLOCKED")
        check(_events(ctx, room, uid) == [("ACTIVE", 1)], "审批后应只保留原预占")
        ctx.approved_id = uid
        ctx.audit(uid, "m2.application.submit", "m2.approval.approve", "m1.room_block.apply")


def test_IT_07(ctx):  # X-02 X-07
    """整室申请覆盖个人预约时，保留原预约且不得写入整室预占。"""
    room = ctx.room("H2-301")["id"]
    slot, personal = ctx.slot(5, 14, 3), ctx.slot(5, 15, 1)
    seats = ctx.seats(room, slot)
    check(seats, "申请前应有可约座位")
    booking = ctx.call("m1", "POST", RESERVATIONS, STUDENT,
                       json=dict(roomId=room, seatId=seats[0], **personal))
    path = f"{RESERVATIONS}/{booking['id']}"
    try:
        check(booking["status"] == "RESERVED", "学生未成功预约座位")
        with _application(ctx, "IT-07", room, slot, conflict=True) as uid:
            check(_events(ctx, room, uid) == [], "冲突申请不得在 M1 写入整室预占")
            current = ctx.call("m1", "GET", path, STUDENT)
            check(all(current[k] == booking[k] for k in ("id", "roomId", "seatId", "startsAt", "endsAt", "status")),
                  "整室冲突改变了原个人预约")
            ctx.audit(uid, "m2.application.conflict")
    finally:
        cancelled = ctx.call("m1", "POST", f"{path}/cancel", STUDENT)
        check(cancelled["status"] == "CANCELLED", "本次个人预约未成功清理")
    check(ctx.seats(room, slot) == seats, "取消个人预约后存在额外阻断")
    ctx.audit(booking["id"], "m1.reservation.create", "m1.reservation.cancel")
