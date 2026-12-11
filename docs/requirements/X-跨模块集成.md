# X 跨模块集成需求（v1.0 草案）

> 任务书第 2 页给出两条写回链路和一条来源追溯要求，并要求"各组讨论是否需要补充其他跨模块集成点"。本文件列出**全部**跨模块调用（含新增的 X-08、X-09），每条写明：触发、调用方、提供方、接口、幂等与重试、失败处理、集成测试场景，以及"提供方 + 消费方"共同负责人。
>
> 统一原则：**只通过网络接口集成**；不读对方数据库、不 import 对方代码；内部接口用服务令牌；调用方对"已应用但响应丢失"负责重放同一请求；提供方对重复请求保证幂等。契约文件放在 `contracts/`，契约变更先于实现合并（见 design/02 §14）。

## 集成点总表

| 编号 | 链路 | 调用方 → 提供方 | 接口 | 优先级 | 负责人（消费方 / 提供方） | 测试场景 |
| --- | --- | --- | --- | --- | --- | --- |
| X-01 | 报修维修中 → 座位下架；验收 → 恢复 | M3 → M1 | `PUT /internal/v1/room-blocks/m3/{workOrderId}` | P0 | M3-B / M1-A | IT-01、IT-02、IT-03 |
| X-02 | 整室申请提交 → 预占；驳回/撤回/超时/取消 → 释放 | M2 → M1 | `PUT /internal/v1/room-blocks/m2/{applicationId}` | P0 | M2-A / M1-A | IT-04～IT-08 |
| X-03 | 座位状态来源追溯 | M1 内部 + 查询 | `GET /api/v1/rooms/{id}/provenance` | P0 | M1-A | IT-09 及以上全部 |
| X-04 | 身份校验 | M1/M2/M3/D 各子域 → D-01 | `GET /api/v1/auth/me` | P0 | 各模块 / M3-A | IT-10 |
| X-05 | 通知投递 | M1/M2/M3 → D-03 | `POST /internal/v1/notifications` | P0 | 各模块 / M3-B | IT-11 |
| X-06 | 审计写入 | M1/M2/M3 → D-04 | `POST /internal/v1/audit-events` | P0 | 各模块 / M2-B | IT-12 |
| X-07 | 房间/座位主数据查询 | M1/M2/M3 → D-02 | `GET /internal/v1/rooms[/{id}]` | P0 | 各模块 / M1-A | 各模块业务测试 |
| X-08 | 房间/座位停用 → 取消受影响预约 | D-02 → M1 | `POST /internal/v1/room-closures` | P1（新增） | M1-A（两端同组） | IT-13 |
| X-09 | 占用预查 | M2、D-02 → M1 | `GET /internal/v1/rooms/{id}/occupancy` | P1（新增） | M2-A、M1-A / M1-A | M2-02-AC3 |
| X-10 | 自然语言代理调用业务 | Agent → M1/M2/M3 公开接口 | 各模块 `/api/...`（用户令牌） | 附加 | M3-B / 各模块 | IT-14 |

---

## X-01 M3 → M1 维修下架与恢复　`P0`

- 触发：工单进入"开始维修"（ACTIVE）与"验收通过/自动验收"（RELEASED），见 M3-03、M3-05、M3-06。
- 请求：

```http
PUT /internal/v1/room-blocks/m3/7c1e...  HTTP/1.1
Authorization: Bearer <M3_M1_TOKEN>
X-Correlation-Id: m3:7c1e...:r1
Content-Type: application/json

{"roomId": "rm_h3101", "revision": 1, "status": "ACTIVE", "startsAt": "2026-12-20T02:00:00Z"}
```

- 响应 200（`AppliedBlockState`）：`{sourceSystem:"M3", sourceId, roomId, revision, status, startsAt, endsAt:null, appliedAt}`；M3 必须校验回执与请求一致后才推进工单状态。
- 规则：M3 的 ACTIVE 总被接受（M1-13-R7）；已有个人预约保留，M1 向持有人发维修通知并在违约时免责（M1-14，P1）。

```mermaid
sequenceDiagram
    actor T as 维修工
    actor R as 报修人
    participant M3 as m3-api / m3-worker
    participant M1 as m1-api
    participant D as d-api
    T->>M3: 开始维修 start
    M3->>M3: 状态 BLOCK_PENDING，发件箱写 ACTIVE r1
    M3->>M1: PUT room-blocks/m3/{id} ACTIVE r1
    M1->>M1: 记录阻断与来源 M3
    M1-->>M3: 200 回执
    M3->>M3: 状态 IN_PROGRESS 维修中
    M3-)D: 通知报修人、写审计（发件箱）
    Note over M1: 该室全部座位从搜索结果中消失
    T->>M3: 完工 complete（仍下架）
    R->>M3: 验收通过 accept
    M3->>M3: 状态 RELEASE_PENDING，发件箱写 RELEASED r2
    M3->>M1: PUT room-blocks/m3/{id} RELEASED r2
    M1-->>M3: 200 回执
    M3->>M3: 状态 CLOSED
    Note over M1: 若无其他阻断，座位恢复可约
```

## X-02 M2 → M1 整室预占与释放　`P0`

- 触发：提交成功（ACTIVE revision 1，同步调用）；进入 REJECTED / WITHDRAWN / EXPIRED / CANCELLED / SUBMIT_FAILED（RELEASED revision 2，发件箱）。
- 冲突：M1 发现与已有个人预约重叠 → 409 `ROOM_HAS_RESERVATIONS {count}`，状态不变；M2 将申请记为 CONFLICT（DP-03）。
- M2 之间的时间重叠由 M2 自己保证（M2-03-R6），M1 不判断 M2 申请之间的冲突。

```mermaid
sequenceDiagram
    actor A as 申请人
    participant M2 as m2-api / m2-worker
    participant M1 as m1-api
    participant D as d-api
    A->>M2: POST applications
    M2->>D: GET /auth/me 校验身份，查询审批人目录
    M2->>M2: 校验规则，保存 SUBMITTING
    M2->>M1: PUT room-blocks/m2/{id} ACTIVE r1
    alt 预占成功
        M1-->>M2: 200 回执
        M2->>M2: PENDING_DEPT，创建一级任务
        M2-)D: 通知审批人与申请人
        M2-->>A: 201
    else 已有个人预约
        M1-->>M2: 409 ROOM_HAS_RESERVATIONS
        M2->>M2: CONFLICT
        M2-->>A: 409 请改期
    else M1 不可用
        M2-->>A: 202 SUBMITTING
        M2->>M1: worker 重放同一请求，最多 5 次
    end
    Note over M2,M1: 驳回 / 撤回 / 超时 / 取消 / 提交失败 时，发件箱发送 RELEASED r2，座位回滚为可约
```

## X-03 座位状态来源追溯　`P0`

- M1 对每次影响可约性的变化写来源记录（M1-13-R9），提供查询接口与房间状态视图。
- 来源记录字段：`id, roomId, seatId(可空), sourceSystem(M1|M2|M3|D), sourceId, sourceCode(可空，如 RA-/WO- 编号), action, startsAt, endsAt, revision, createdAt, actor`。
- M2/M3 在写回请求中可附带 `sourceCode`（新增可选字段，契约 v1.0 增补，向后兼容），用于界面显示可读编号。

## X-04 身份校验　`P0`

- 每个公开请求：业务服务从请求头取用户令牌 → 调 D-01 `/auth/me` → 得到 `{id, departmentId, permissions}` → 自行做资源级权限判断。
- 失败映射：D 返回 401 → 业务服务 401；D 超时/5xx/响应格式非法 → 503 `DEPENDENCY_UNAVAILABLE`；**禁止**回退到任何开发身份。
- 实现：各服务沿用现有身份客户端（M1 `dependencies.py`、M3 `http_directory.py`、D `dependencies.py`，均为超时 2 秒、不跟随重定向、严格校验字段），M2 按同样要求新建；统一身份客户端为 v1.1 重构项。

## X-05 通知投递　`P0`

- 业务事务内写本服务发件箱 → worker 调用 D-03 → 202/200 视为"已交付给 D-03"；409/422 记为永久失败（可见、不重试）；网络错误与 5xx 按 1/5/30/120/600 秒重试。
- `eventId` 规则：`<模块小写>:<对象ID>:<事件>`，例如 `m1:9b2e…:REMINDER_CHECKIN`、`m3:7c1e…:ESCALATED:REPAIR:2`（返工后第 2 个维修阶段）。

## X-06 审计写入　`P0`

- 与 X-05 相同的发件箱机制；`eventId` = `<模块小写>:<对象ID>:<action>:<序号或版本>`。
- 每个模块的测试必须断言 D-04-02 清单中本模块的动作都会产生审计事件（可以在测试中启动真实 D，或对发件箱表断言 + 一条端到端用例）。

## X-07 主数据查询　`P0`

- M1 在搜索、预约、签到时按需查询 D-02 内部接口；M2 在申请、审批时校验房间；M3 在报修时校验房间。
- 不在本地长期缓存主数据（P1 可加 ≤ 30 秒的进程内缓存，须在契约中声明）；D-02 不可用 → 503。

## X-08 房间/座位停用 → M1 处理受影响预约　`P1`（新增集成点）

- 触发：管理员确认停用/注销房间或座位、缩短开放时间、关闭 `seatReservable`（D-02-02-R2/R3）。
- 请求：`POST /internal/v1/room-closures {eventId, roomId, seatId?, effectiveFrom, reason: ROOM_DEACTIVATED|ROOM_RETIRED|SEAT_DEACTIVATED|SEAT_RETIRED|HOURS_CHANGED}`；M1 将 `startsAt ≥ effectiveFrom` 的受影响有效预约改为 `CANCELLED_BY_SYSTEM`，发送 `M1_CANCELLED_BY_SYSTEM`，不计违约，来源记录 `D`。
- 幂等：同一 `eventId` 重复 → 200 返回相同结果（取消数量）。
- 选择理由：任务书只要求 M2/M3 写回，但"房间停用而学生仍持有预约"会让学生白跑一趟，是真实存在的跨模块一致性问题。

## X-09 占用预查　`P1`（新增集成点）

- `GET /internal/v1/rooms/{roomId}/occupancy?startsAt=&endsAt=` → `{activeReservationCount, blocks:[{sourceSystem, sourceId, sourceCode, startsAt, endsAt}]}`。
- 用途：M2 申请前显示可申请状态、审批时显示维修警告；D-02 停用前统计受影响预约数。只读，不改变任何状态。

## X-10 自然语言代理　附加项

- 代理用**当前登录用户的令牌**调用各模块公开接口，不持有服务令牌、不直连数据库、不重写业务校验；详见 `E-工程与过程.md` AG-01～AG-09。

---

## 集成测试场景（在 staging 部署后由流水线自动运行，部署锁内执行）

| 编号 | 场景与步骤 | 期望结果 | 负责人 |
| --- | --- | --- | --- |
| IT-01 | stu-cs-01 报修 H3-101 → dispatcher 派给 tech-01 → tech-01 开始维修 → 查 M1 → tech-01 完工 → 查 M1 → 报修人验收 → 查 M1 | 维修中：H3-101 全部座位不在搜索结果、来源显示 M3/WO 编号；完工后仍不可约；验收后恢复可约，来源记录 RELEASED | M3-A |
| IT-02 | H3-101 两张工单都进入维修中 → 验收第一张 → 查 M1 → 验收第二张 → 查 M1 | 第一张验收后**仍不可约**；第二张验收后恢复 | M3-A |
| IT-03 | H2-301 先有已批准的 M2 申请（3 天后 14–16 点），再有 M3 维修中 → 验收 M3 工单 | M3 释放后：14–16 点仍不可约（M2 阻断仍在），其他时段恢复可约 | M3-A |
| IT-04 | leader-cs 提交 H2-301 申请 → 查 M1 → approver-cs 驳回 → 查 M1 | 提交后该时段不可约、相邻时段可约；驳回后恢复；来源记录 ACTIVE、RELEASED 各一条 | M2-A |
| IT-05 | 提交申请 → 冻结时钟（或测试配置 `approvalTimeoutHours=1` 并等待）到一级截止 → worker 运行 | 申请 EXPIRED，M1 恢复可约，申请人收到 `M2_EXPIRED` | M2-B |
| IT-06 | 提交 → 两级通过 → stu-cs-01 预约该时段 H2-301 座位 | 申请 APPROVED；学生预约 409 `ROOM_BLOCKED` | M2-B |
| IT-07 | stu-cs-01 先预约 H2-301 后天 15–16 点 → leader-cs 申请后天 14–17 点 | 申请返回 409，状态 CONFLICT；学生预约不受影响 | M2-A |
| IT-08 | 停止 m1-api → 提交申请 → 启动 m1-api | 先 202 SUBMITTING，1 分钟内变 PENDING_DEPT，M1 只有 1 个 ACTIVE | M2-A |
| IT-09 | 直接调用 M1 内部接口：同一 revision 重放两次；发送旧 revision；先 RELEASED r2 再 ACTIVE r1 | 重放 200 且只生效一次；旧 revision 409；迟到 ACTIVE 409，房间保持可约 | M1-A |
| IT-10 | 管理员停用 stu-cs-02 → 用其旧令牌调用 M1/M2/M3；停止 d-api → 用有效令牌调用 M1 | 停用后三个模块均 401；D 停止时 503 | 测试与质量负责人（M3-A） |
| IT-11 | 构造 15 分钟后开始的预约 → 调度器运行 → 重复运行 | 站内信 1 条、Mailpit 邮件 1 封，重复运行不增加 | 测试与质量负责人 |
| IT-12 | 依次执行预约、申请提交与审批、报修全流程 | 在 `/admin/audit` 可按对象 ID 查到每一步对应 action | M2-B |
| IT-13 | stu-cs-01 预约 H3-101 明天 → room-admin 停用 H3-101 并确认 | 预约变 CANCELLED_BY_SYSTEM，学生收到通知，无违约记录（P1） | M1-A |
| IT-14 | 代理对话"帮我约明天下午有插座的座位" → 代理追问时长 → 用户答"2 小时" → 代理复述并请求确认 → 用户确认 | M1 真实产生预约；审计 actor 为该用户，`detail.channel=AGENT`（附加项） | M3-B |

集成测试代码放在 `tests/integration/`，用真实 HTTP 调用部署后的服务，不 mock 任何模块；每个场景开始前用演示种子账号创建独立测试数据（房间时段错开，避免互相干扰）。
