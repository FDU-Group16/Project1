"""D-01 fixed permission catalogue and initial role defaults (requirements §6)."""

PERMISSIONS = {
    "user:manage": "管理用户、院系和重置密码",
    "role:manage": "管理角色及其权限",
    "config:manage": "修改各模块业务参数",
    "audit:read": "查询操作审计",
    "notification:admin": "查看全站通知投递记录",
    "room:manage": "管理房间与座位、打开签到屏和代签到",
    "seat:reserve": "搜索、预约、取消、签到座位，查看本人历史与违约",
    "operations:read": "查看运营统计、房间座位状态及来源",
    "application:create": "提交、撤回、取消本人的整教室申请",
    "approval:dept": "一级院系审批，仅限本院系申请人的申请",
    "approval:venue": "二级场地审批，重试 M1 同步",
    "repair:report": "报修，验收、评价和取消本人工单",
    "repair:dispatch": "查看全部工单、派单、改派、代验收、关闭无效工单和重试同步",
    "repair:work": "处理指派给本人的工单，包括开始维修和完工",
}

BUILTIN_ROLES = {
    "STUDENT": ("学生", ("seat:reserve", "repair:report")),
    "STUDENT_LEADER": ("学生组织负责人", ("seat:reserve", "repair:report", "application:create")),
    "TEACHER": ("教职工", ("repair:report", "application:create")),
    "DEPT_APPROVER": ("院系审批人", ("approval:dept",)),
    "VENUE_ADMIN": ("场地管理员", ("approval:venue", "operations:read")),
    "ROOM_ADMIN": ("教室管理员", ("room:manage",)),
    "OPS_ADMIN": ("运营管理员", ("operations:read",)),
    "DISPATCHER": ("物业调度员", ("repair:dispatch", "repair:report")),
    "TECHNICIAN": ("维修工", ("repair:work", "repair:report")),
    "SYS_ADMIN": ("系统管理员", (
        "user:manage", "role:manage", "config:manage", "audit:read",
        "notification:admin", "room:manage", "operations:read",
    )),
}
