"""X-04 and X-06 through the Web gateway in an isolated demo stack."""

from collections import defaultdict

from client import check, eventually


STUDENT = "stu-cs-02"
ADMIN = "sysadmin"
SEATS = "/api/v1/seats"
AUDIT = "/api/v1/audit-events"


def test_IT_10(ctx):  # X-04
    """Revocation must affect the next request, even if the same token worked just before."""
    user = ctx.user(STUDENT)
    check(user["username"] == STUDENT, "会话与指定演示学生不符，停止停用测试")
    path = f"/api/v1/users/{user['id']}"
    account = ctx.call("d", "GET", path, ADMIN)
    check(account["id"] == user["id"] and account["username"] == STUDENT and account["status"] == "ACTIVE",
          "仅可停用原本启用的 stu-cs-02")

    slot = ctx.slot(1, 10)
    reads = (
        ("m1", SEATS, slot),
        ("m2", "/api/m2/v1/applications", {}),
        ("m3", "/api/m3/v1/work-orders", {"view": "mine"}),
    )
    for service, endpoint, params in reads:
        ctx.call(service, "GET", endpoint, STUDENT, params=params)
    try:
        disabled = ctx.call("d", "POST", f"{path}/disable", ADMIN)
        check(disabled["status"] == "DISABLED", "管理员未能停用演示学生")
        for service, endpoint, params in reads:
            ctx.call(service, "GET", endpoint, STUDENT, expected=401, params=params)
    finally:
        restored = ctx.call("d", "POST", f"{path}/enable", ADMIN)
        check(restored["status"] == "ACTIVE" and restored["id"] == user["id"], "演示学生未恢复启用")

    ctx.audit(user["id"], "d.user.disable", "d.user.enable")
    ctx.call("d", "GET", "/api/v1/auth/me", STUDENT, expected=401)
    check(ctx.refresh(STUDENT)["id"] == user["id"], "恢复后的会话与原学生不一致")
    ctx.call("m1", "GET", SEATS, STUDENT, params=slot)
    with ctx.outage("d-api"):
        # Reservations need D-01 but no D-02 room lookup, so a failed room lookup cannot hide auth fallback.
        for endpoint, params in ((SEATS, slot), ("/api/v1/reservations", {})):
            failure = ctx.call("m1", "GET", endpoint, STUDENT, expected=503, params=params)
            check(failure["code"] == "DEPENDENCY_UNAVAILABLE", "D 停止时 M1 应报告依赖不可用")
    ctx.call("m1", "GET", SEATS, STUDENT, params=slot)


def _audit_ready(ctx, target, expected):
    page = ctx.call("d", "GET", AUDIT, ADMIN, params={"targetId": target, "limit": 100})
    found = defaultdict(set)
    for row in page["items"]:
        check(row["target"]["id"] == target, "审计按对象 ID 查询返回了其他对象")
        action = row["action"]
        if action not in expected:
            continue
        check(row["sourceSystem"] == action.split(".", 1)[0].upper(), f"{action} 的审计来源不符")
        result = "FAILURE" if action == "m2.application.conflict" else "SUCCESS"
        check(row["result"] == result, f"{action} 的审计结果应为 {result}")
        detail = row["detail"]
        found[action].add(detail.get("level") if action == "m2.approval.approve" else detail.get("operation"))

    if not expected.issubset(found):
        return False
    # Each pair uses a single action name. Check the individual steps as well.
    if "m2.approval.approve" in expected and not {"DEPT", "VENUE"} <= found["m2.approval.approve"]:
        return False
    if "m1.room_block.apply" in expected:
        operations = {"ACTIVE"}
        if expected & {"m2.sync.release", "m3.work_order.accept"}:
            operations.add("RELEASED")
        if not operations <= found["m1.room_block.apply"]:
            return False
    return True


def test_IT_12(ctx):  # X-06
    """Check the /admin/audit data source for the actual IDs produced by the preceding flows."""
    by_target = defaultdict(set)
    for target, action in ctx.expected_audits:
        by_target[target].add(action)
    required = {"m1.reservation.create", "m2.application.submit", "m2.approval.approve",
                "m3.work_order.create", "m3.work_order.accept"}
    check(required <= {action for _, action in ctx.expected_audits}, "缺少本轮预约、两级审批或工单的审计前置场景")
    ctx.call("d", "GET", AUDIT, STUDENT, expected=403)
    for target, expected in sorted(by_target.items()):
        eventually(lambda: _audit_ready(ctx, target, expected), f"对象 {target} 的审计步骤未齐全 {sorted(expected)}")
