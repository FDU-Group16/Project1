"""IT-01/02/03: M3 work orders and independent M1 blocks from M3 and M2."""
import re
from datetime import datetime

from client import check, eventually


ORDERS = "/api/m3/v1/work-orders"
REPORTER = "stu-cs-01"
TECH = "tech-01"


def _get(ctx, order_id):
    return ctx.call("m3", "GET", f"{ORDERS}/{order_id}", REPORTER)


def _act(ctx, order, action, username, expected_status, **extra):
    result = ctx.call("m3", "POST", f"{ORDERS}/{order['id']}/{action}", username,
                      json={"version": order["version"], **extra})
    check(result["id"] == order["id"] and result["status"] == expected_status,
          f"{order['code']} {action} 应进入 {expected_status}，实际为 {result['status']}")
    return result


def _wait(ctx, order, status, timeout=60):
    def confirmed():
        current = _get(ctx, order["id"])
        check(current["id"] == order["id"] and current["code"] == order["code"],
              f"{order['code']} 工单 ID 与编号不匹配")
        sync = (current.get("sync") or {}).get("status")
        check(sync != "failed", f"{order['code']} 写回 M1 失败")
        return current if current["status"] == status and sync == "succeeded" else None

    return eventually(confirmed, f"{order['code']} 等待 M1 确认并进入 {status}", timeout=timeout)


def _check_source(ctx, order, released=False):
    # M1 以工单 ID 关联来源，WO 编号来自同一张 M3 工单。
    rows = ctx.provenance(order["roomId"], "M3", order["id"])
    revisions = sorted((row["detail"]["revision"], row["action"]) for row in rows)
    expected = [(1, "ACTIVE"), (2, "RELEASED")] if released else [(1, "ACTIVE")]
    check(revisions == expected, f"M3 / {order['code']} 来源应为 {expected}，实际为 {revisions}")
    check(len({row["detail"]["startsAt"] for row in rows}) == 1,
          f"{order['code']} 写回的维修开始时间不一致")


def _cleanup(ctx, created):
    # Use only the reporter's own newly created orders and normal M3 transitions.
    order = _get(ctx, created["id"])
    check(order["reporterId"] == ctx.user(REPORTER)["id"] and order["title"] == created["title"],
          "报修人或标题不符，停止清理")
    if order["status"] in {"SUBMITTED", "ASSIGNED"}:
        _act(ctx, order, "cancel", REPORTER, "CANCELLED", note="集成测试中断")
        return
    if order["status"] == "BLOCK_PENDING":
        order = _wait(ctx, order, "IN_PROGRESS", timeout=15)
    if order["status"] == "IN_PROGRESS":
        order = _act(ctx, order, "complete", TECH, "PENDING_ACCEPTANCE", note="集成测试清理")
    if order["status"] == "PENDING_ACCEPTANCE":
        order = _act(ctx, order, "accept", REPORTER, "RELEASE_PENDING")
    if order["status"] == "RELEASE_PENDING":
        _wait(ctx, order, "CLOSED", timeout=15)


def _check_hold(ctx, room_id, slot):
    uid = getattr(ctx, "approved_id", None)
    check(uid, "IT-03 需要同轮 IT-06 的已批准申请")
    app = ctx.call("m2", "GET", f"/api/m2/v1/applications/{uid}", "leader-cs")
    check(app["id"] == uid and app["roomId"] == room_id
          and app["status"] == "APPROVED" and app["m1Sync"] == "HELD",
          "IT-03 原整室申请应维持已批准和预占状态")
    rows = ctx.provenance(room_id, "M2", uid)
    check(len(rows) == 1 and rows[0]["action"] == "ACTIVE" and rows[0]["detail"]["revision"] == 1,
          "IT-03 M2 应只保留原始 ACTIVE 来源")
    for field in ("startsAt", "endsAt"):
        check(datetime.fromisoformat(app[field].replace("Z", "+00:00")) == datetime.fromisoformat(slot[field].replace("Z", "+00:00"))
              == datetime.fromisoformat(rows[0]["detail"][field].replace("Z", "+00:00")),
              f"IT-03 M2 与 M1 中的预占时间 {field} 应匹配第 4 天 14–16 点")
    check(ctx.seats(room_id, slot) == [], "IT-03 整室申请时段不应出现可约座位")


def _scenario(ctx, case, room, free_slots, count=1, held_slot=None):
    room_id = ctx.room(room)["id"]
    baseline = [(slot, ctx.seats(room_id, slot)) for slot in free_slots]
    check(all(seats for _, seats in baseline), f"{case} 维修前 {room} 预占以外的测试时段应有空座")
    if held_slot:
        _check_hold(ctx, room_id, held_slot)

    def check_availability(blocked, stage):
        for slot, seats in baseline:
            check(ctx.seats(room_id, slot) == ([] if blocked else seats),
                  f"{case} {stage} 座位状态不符，时段起点 {slot['startsAt']}")
        if held_slot:
            _check_hold(ctx, room_id, held_slot)

    created, active = [], []
    try:
        for index in range(count):
            title = f"{case} {ctx.run_id} 网络检修 {index + 1}"
            order = ctx.call("m3", "POST", ORDERS, REPORTER, expected=201, json={
                "roomId": room_id, "category": "NETWORK", "title": title,
                "description": "集成测试，检查网络维修期间自习座位的可约状态。",
            })
            check(order["title"] == title and order["roomId"] == room_id
                  and order["reporterId"] == ctx.user(REPORTER)["id"], "新工单归属错误")
            created.append(order)
            check(order["status"] == "SUBMITTED" and re.fullmatch(r"WO-[0-9]{8}-[0-9]{4}", order["code"]) is not None,
                  f"{case} 报修后应生成带 WO 编号的 SUBMITTED 工单")
            check(all(order["id"] != old["id"] and order["code"] != old["code"] for old in active),
                  f"{case} 同一教室的多张工单应有各自独立的 ID 与编号")
            tech_id = ctx.user(TECH)["id"]
            order = _act(ctx, order, "assign", "dispatcher", "ASSIGNED", assigneeId=tech_id)
            check(order["assigneeId"] == tech_id, "工单未派给 tech-01")
            order = _act(ctx, order, "start", TECH, "BLOCK_PENDING")
            order = _wait(ctx, order, "IN_PROGRESS")
            active.append(order)
            _check_source(ctx, order)
            check_availability(True, f"{order['code']} 维修中")

        for index, order in enumerate(active):
            order = _act(ctx, order, "complete", TECH, "PENDING_ACCEPTANCE", note="网络检修完成")
            _check_source(ctx, order)
            check_availability(True, f"{order['code']} 完工待验收")
            order = _act(ctx, order, "accept", REPORTER, "RELEASE_PENDING")
            order = _wait(ctx, order, "CLOSED")
            _check_source(ctx, order, released=True)
            remaining = active[index + 1:]
            for other in remaining:
                _check_source(ctx, other)
            check_availability(bool(remaining), f"{order['code']} 验收后剩余 {len(remaining)} 张维修工单")
            ctx.audit(order["id"], "m3.work_order.create", "m3.work_order.assign",
                      "m3.work_order.start", "m3.work_order.complete", "m3.work_order.accept",
                      "m1.room_block.apply")
    except Exception:
        for order in created:
            try:
                _cleanup(ctx, order)
            except Exception as cleanup_error:
                print(f"{case} 工单 {order['id']} 清理未完成 ({type(cleanup_error).__name__})")
        raise


def test_IT_01(ctx):  # X-01 X-03 X-07
    _scenario(ctx, "IT-01", "H3-101", [ctx.slot(1, 10)])


def test_IT_02(ctx):  # X-01 X-03
    _scenario(ctx, "IT-02", "H3-101", [ctx.slot(2, 14)], count=2)


def test_IT_03(ctx):  # X-01 X-02 X-03
    """Reuse this run's IT-06 approval. M3 release must preserve M2's [14:00,16:00) hold."""
    _scenario(ctx, "IT-03", "H2-301", [ctx.slot(4, 12), ctx.slot(4, 16)], held_slot=ctx.slot(4, 14))
