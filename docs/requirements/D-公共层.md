# D 公共层需求（v1.0 草案）

> 公共层是所有业务模块的地基，**必须在阶段 1（12/16–12/22）先于业务功能合并并部署到 staging**。
>
> | 子域 | 主责（DP-01，12/11 开场会确认） | 评审 | 现状 |
> | --- | --- | --- | --- |
> | D-01 身份与权限 | M3 组（M3-A） | 架构负责人、M2-A | 未实现正式版；`services/d/test_accounts` 已有密码登录/会话/限速，可升级 |
> | D-02 空间与座位主数据 | M1 组（M1-A） | M2-A、M3-B | 已实现基础 CRUD，需扩展字段 |
> | D-03 通知 | M3 组（M3-B：接收接口与站内信；M3-A：邮件渠道与投递管理；前端铃铛与列表页由 Web 公共壳负责人 M1-A 做） | M1-B、M2-B | 未实现 |
> | D-04 操作审计 | M2 组（M2-B） | M1-B、M3-B | 未实现 |
> | D-05 统一配置 | M1 组（M1-A） | 全体 | 各模块分散，未聚合 |
>
> 部署形态：D 仍是一个 `d-api` 服务（独立 ASGI 入口），外加一个 `d-worker` 进程（发邮件、清理审计）。各子域代码放在 `services/d/<子域>/` 下互不交叉，数据都在 `d` schema 中，表名以子域区分。

---

## D-01 身份认证与权限（RBAC）

数据：`d.departments`、`d.users`、`d.roles`、`d.role_permissions`、`d.user_roles`、`d.sessions`、`d.login_limits`。

升级路线：把 `test_accounts` 的密码哈希、会话、限速代码迁到正式表；删除"测试账号开关、7 天有效期、`testAccount` 标记"；之后删除 M1、M3、Web 中全部"开发身份替身"及 `DEPENDENCIES.json` 登记（见 E-14）。

### D-01-01 登录　`P0`

- 用户故事：作为任一用户，我用学号/工号和密码登录，以便使用与我角色相符的功能。
- 主流程：
  1. 用户访问需登录的页面 → 前端跳转 `/login?returnTo=<原路径>`。
  2. 输入用户名、密码，点击「登录」。
  3. 前端 `POST /api/v1/auth/login {username, password}`。
  4. D 按 R1–R4 校验，创建会话。
  5. 返回 200 `{accessToken, expiresAt, user}`（`user` 结构同 D-01-02）。
  6. 前端把令牌存入 `sessionStorage`，跳转 `returnTo`；无 `returnTo` 时按角色进入默认首页：学生 `/m1`，审批人 `/m2/tasks`，调度员/维修工 `/m3`，管理员 `/admin`。
- 异常：
  - E1 用户名或密码错误、账号停用 → 401 `AUTH_INVALID_CREDENTIALS`「用户名或密码错误」（三种情形响应完全相同，防止枚举账号）。
  - E2 触发限速 → 429 `AUTH_RATE_LIMITED`「尝试次数过多，请 15 分钟后再试」，带 `Retry-After` 头。
  - E3 D 不可用 → 前端显示「登录服务暂不可用，请稍后再试」；**不得进入任何演示身份**。
- 业务规则：

| 编号 | 规则 | 违反时 |
| --- | --- | --- |
| D-01-01-R1 | 用户名 3–32 位，字母/数字/下划线/连字符，大小写不敏感（统一小写存储与比较） | 422 `VALIDATION_FAILED` |
| D-01-01-R2 | 密码以 PBKDF2-HMAC-SHA256、600 000 次迭代、32 字节独立随机盐存储；比较使用常量时间 | — |
| D-01-01-R3 | 同一用户名 15 分钟内失败 5 次 → 锁定 15 分钟（锁定期间正确密码也拒绝）；同一来源 IP 每分钟最多 20 次登录请求；**未知用户名同样计数** | 429 `AUTH_RATE_LIMITED` |
| D-01-01-R4 | 令牌为 32 字节随机数的 base64url；库中只存 SHA-256 摘要；绝对有效期 120 分钟（不随使用延长）；同一用户可同时有多个会话 | — |
| D-01-01-R5 | 登录成功、失败都写审计 `d.auth.login`（失败时 `detail.reason` 为 `BAD_PASSWORD`/`UNKNOWN_USER`/`DISABLED`/`RATE_LIMITED`，不记录密码） | — |
| D-01-01-R6 | `returnTo` 只接受以 `/` 开头且不以 `//` 开头的站内路径，否则忽略 | — |

- 验收标准：

| 编号 | Given / When / Then | 测试层级 |
| --- | --- | --- |
| D-01-01-AC1 | Given 启用账号 stu-cs-01 与正确密码 When 登录 Then 200，`user.permissions` 含 `seat:reserve`；用该令牌 `GET /auth/me` 返回同一 `id` | API（真 PG） |
| D-01-01-AC2 | Given 正确用户名 + 错误密码 When 登录 Then 401，响应体与"用户名不存在"情形除 `traceId` 外逐字节相同 | API |
| D-01-01-AC3 | Given 同一用户名 15 分钟内已失败 5 次 When 第 6 次用正确密码登录 Then 429；When 冻结时钟前进 15 分钟后再登录 Then 200 | API（冻结时钟） |
| D-01-01-AC4 | Given 账号已停用 When 登录 Then 401，审计中有 `result=FAILURE, detail.reason=DISABLED` | API |
| D-01-01-AC5 | 登录后直接查询 `d.users`、`d.sessions` 表，不存在明文密码和明文令牌 | API |
| D-01-01-AC6 | Given `returnTo=//evil.example` When 登录成功 Then 前端跳转默认首页而非外站 | 浏览器 |
| D-01-01-AC7 | 变异检查：把迭代次数改为 1、去掉盐或去掉限速计数，至少一个测试失败 | 变异 |

- 接口：`POST /api/v1/auth/login`　页面：`/login`

### D-01-02 令牌校验与当前身份　`P0`

- 主流程：任一前端页面或后端服务携带 `Authorization: Bearer <用户令牌>` 调用 `GET /api/v1/auth/me`；返回：

```json
{
  "id": "u_7f3c…", "username": "stu-cs-01", "displayName": "张同学",
  "userType": "STUDENT", "departmentId": "CS", "departmentName": "计算机学院",
  "roles": [{"code": "STUDENT", "name": "学生"}],
  "permissions": ["repair:report", "seat:reserve"],
  "sessionExpiresAt": "2026-12-16T08:00:00Z"
}
```

- 业务规则：

| 编号 | 规则 | 违反时 |
| --- | --- | --- |
| D-01-02-R1 | 缺失、格式错误、过期、已撤销、伪造的令牌，或用户已停用 | 401 `AUTH_TOKEN_INVALID` |
| D-01-02-R2 | `permissions` = 用户所有角色权限的并集，去重并按字母排序 | — |
| D-01-02-R3 | 角色、权限、用户状态变更在**下一次**调用即生效；D 端不缓存 | — |
| D-01-02-R4 | 业务服务（M1/M2/M3 及 D 其他子域）对每个公开请求都校验身份，**缓存时间不得超过单个请求**；D 不可用时返回 503 `DEPENDENCY_UNAVAILABLE`，**不得放行** | 503 |
| D-01-02-R5 | 响应不包含密码哈希、盐、其他会话信息 | — |

- 验收标准：

| 编号 | Given / When / Then | 测试层级 |
| --- | --- | --- |
| D-01-02-AC1 | Given 令牌已过期（冻结时钟 +121 分钟） When `GET /auth/me` Then 401 | API |
| D-01-02-AC2 | Given 用户已退出 When 用旧令牌调用 Then 401 | API |
| D-01-02-AC3 | Given 管理员停用用户 X When X 用原令牌调用 M1 任一接口 Then 401 | 跨服务集成（IT-10） |
| D-01-02-AC4 | Given 给用户新增 `OPS_ADMIN` 角色 When 不重新登录直接 `GET /auth/me` Then 含 `operations:read` | API |
| D-01-02-AC5 | Given D 服务停止 When 调用 M1 `GET /api/v1/seats` Then 503，不是 200 也不是 401 | 跨服务集成（IT-10） |

### D-01-03 退出　`P0`

- `POST /api/v1/auth/logout` → 204，令牌立即作废；对已作废令牌再次退出仍返回 204（幂等）。
- 前端退出时：清除 `sessionStorage`、内存中的身份与各模块页面数据，跳转 `/login`。
- 验收：D-01-03-AC1 退出后 `GET /auth/me` 返回 401；D-01-03-AC2 退出后点浏览器"后退"，页面不显示上一用户的数据（重新请求得到 401 → 跳登录）；D-01-03-AC3 切换为另一账号登录后，看不到上一账号的预约/申请/工单（浏览器测试）。

### D-01-04 用户管理　`P0`（`user:manage`）

- 功能：用户列表（分页 20 条，按用户名/姓名模糊搜索，按院系、角色、状态筛选）、新建、编辑、停用、启用、重置密码。
- 字段：

| 字段 | 规则 |
| --- | --- |
| username | 同 D-01-01-R1；全局唯一（含已停用用户）；**创建后不可修改** |
| displayName | 1–40 字符 |
| userType | `STUDENT` / `STAFF` |
| departmentId | 必填，必须是已存在院系 |
| email | 可选；合法邮箱格式；唯一；用于邮件通知（演示数据用 `@example.edu`） |
| roles | 至少 1 个 |
| status | `ACTIVE` / `DISABLED` |

- 业务规则：

| 编号 | 规则 | 违反时 |
| --- | --- | --- |
| D-01-04-R1 | 用户名重复 | 409 `USERNAME_TAKEN`「用户名已存在」 |
| D-01-04-R2 | 新建时系统生成 12 位随机初始密码，**只在创建响应中返回一次**，界面提示管理员抄送给用户 | — |
| D-01-04-R3 | 不提供删除。停用后不能登录、已有会话立即失效；历史记录中仍显示其姓名 | — |
| D-01-04-R4 | 不能停用自己；系统中至少保留 1 个启用且拥有 `user:manage` 的账号 | 409 `LAST_ADMIN`「至少保留一名可用的系统管理员」 |
| D-01-04-R5 | 重置密码：生成新的 12 位随机密码（只显示一次），并撤销该用户全部会话 | — |
| D-01-04-R6 | 所有变更写审计（`d.user.create/update/disable/enable/reset_password`），detail 记录变更字段名与新旧角色，**不记录密码** | — |

- 验收标准：D-01-04-AC1 新建用户后用初始密码可登录；AC2 重复用户名 409；AC3 停用自己 409；AC4 停用最后一个管理员 409；AC5 重置密码后旧会话 401、新密码可登录；AC6 无 `user:manage` 的用户调用任一管理接口 403；AC7 审计中有对应记录且不含密码。
- 接口：`GET/POST /api/v1/users`、`GET/PATCH /api/v1/users/{id}`、`POST /api/v1/users/{id}/disable|enable|reset-password`　页面：`/admin/users`

### D-01-05 修改本人密码　`P1`

- `POST /api/v1/auth/password {oldPassword, newPassword}`：旧密码错误 → 422 `PASSWORD_MISMATCH`；新密码 8–64 位且同时含字母和数字，否则 422 `PASSWORD_WEAK`；成功后撤销本人**其他**会话，当前会话保留。
- 页面：顶栏用户菜单 →「修改密码」。

### D-01-06 角色与权限管理　`P0`（`role:manage`）

- 权限清单只读：`GET /api/v1/permissions` 返回 6.1 节全部权限及中文说明。
- 业务规则：

| 编号 | 规则 | 违反时 |
| --- | --- | --- |
| D-01-06-R1 | 10 个预置角色可调整权限集合，**不可删除** | 409 `ROLE_BUILTIN` |
| D-01-06-R2 | `SYS_ADMIN` 的 `user:manage`、`role:manage` 不可移除 | 409 `ROLE_LOCKOUT` |
| D-01-06-R3 | 自定义角色：编码 2–32 位大写字母/下划线且唯一，名称 1–20 字，说明 ≤ 100 字，权限 ≥ 1 个且必须来自权限清单 | 422 / 409 `ROLE_CODE_TAKEN` |
| D-01-06-R4 | 删除自定义角色前必须没有用户持有 | 409 `ROLE_IN_USE`「仍有 N 名用户持有该角色」 |
| D-01-06-R5 | 权限变更在持有者下一次请求即生效 | — |
| D-01-06-R6 | 变更写审计 `d.role.create/update/delete`，detail 含新增/移除的权限 | — |

- 验收标准：D-01-06-AC1 新建角色「统计查看员」（`operations:read`）并分配给 stu-cs-02 → 该用户能访问 M1 运营统计；AC2 移除该权限 → 下一次请求 403；AC3 删除仍被持有的角色 → 409；AC4 移除 SYS_ADMIN 的 `role:manage` → 409；AC5 提交不存在的权限字符串 → 422。
- 接口：`GET /api/v1/permissions`、`GET/POST /api/v1/roles`、`PATCH/DELETE /api/v1/roles/{code}`　页面：`/admin/roles`

### D-01-07 院系管理　`P1`（`user:manage`）

- 列表、新增、改名；院系编码（2–10 位大写字母）创建后不可修改、不可删除。种子见 00 §6.4。

### D-01-08 用户目录（内部）　`P0`

- `GET /internal/v1/users?permission=<p>&departmentId=<d>`（服务令牌）→ `{items:[{id, displayName, departmentId, permissions}]}`，只返回启用用户。
- `GET /internal/v1/users/{id}` → `{id, displayName, departmentId, email, status}`。
- 用途：M3 派单列出维修工（`permission=repair:work`）；M2 计算一级审批人池（`permission=approval:dept&departmentId=X`）和二级审批人池；D-03 查收件人邮箱。
- 现有 `GET /api/v1/repair-technicians`（用户令牌、需 `repair:dispatch`）由正式 D-01 继续提供，保证 M3 不改代码即可接入；M3 改用内部目录后再删除。
- 验收：D-01-08-AC1 无服务令牌 401；AC2 停用用户不出现；AC3 响应不含任何密码/会话字段。

### D-01-09 服务间认证　`P0`

| 编号 | 规则 |
| --- | --- |
| D-01-09-R1 | 令牌 ≥ 32 字节随机，沿用现有命名 `<被调用方>_<调用方>_TOKEN`：D 接受 `D_M1_TOKEN`、`D_M2_TOKEN`、`D_M3_TOKEN`，M1 接受 `M1_M2_TOKEN`、`M1_M3_TOKEN`；被调用方用 `require_service_caller()` 校验并识别调用方 |
| D-01-09-R2 | `/internal/...` 只接受服务令牌；`/api/...` 只接受用户令牌；混用返回 401 |
| D-01-09-R3 | 服务令牌只存在于后端环境变量和 GitHub/服务器机密中，不进前端产物、日志、仓库 |
| D-01-09-R4 | 调用关系白名单：M1/M2/M3 → D（目录、房间、通知、审计）；M2、M3 → M1（room-blocks、occupancy）；D → M1（room-closures，P1）；Agent 不持有服务令牌 |

- 验收：D-01-09-AC1 用户令牌访问 `/internal/...` 返回 401；AC2 服务令牌访问 `/api/...` 返回 401；AC3 CI 在前端构建产物中 grep 不到任何服务令牌变量名或值。

### D-01-10 初始化与种子　`P0`

- `python -m services.d.seed --profile prod|demo`，**幂等**：
  - `prod`：权限、10 个预置角色、院系、初始管理员 `admin`（密码取自部署机密 `D_BOOTSTRAP_ADMIN_PASSWORD`；账号已存在则不改密码）。
  - `demo`（dev、staging）：在 `prod` 基础上创建 00 §6.4 的 14 个合成账号。
- 验收：D-01-10-AC1 连续执行两次，各表行数不变、已修改过的密码不被覆盖；AC2 `prod` 不创建演示账号；AC3 种子与迁移分离，迁移脚本中没有业务数据插入。

---

## D-02 空间与座位主数据

数据：`d.rooms`、`d.seats`（现有表扩展，迁移须保留现有数据）。

### D-02-01 房间登记　`P0`（`room:manage`）

| 字段 | 规则 | 现状 |
| --- | --- | --- |
| code | 必填，2–20 位大写字母/数字/连字符，全局唯一，注销后不复用，创建后不可改 | **新增** |
| name | 1–60 字符 | 已有（现上限 120，收紧为 60 需迁移校验） |
| building | 1–30 字符 | **新增** |
| floor | -2 至 30 的整数 | **新增** |
| roomType | `STUDY_ROOM` 自习室 / `CLASSROOM` 教室 / `LECTURE_HALL` 报告厅 / `OTHER` 其他 | **新增** |
| capacity | 1–500 的整数（整室容纳人数，M2 校验人数用） | **新增** |
| departmentId | `null` = 全校开放；否则须为已存在院系 | 已有 |
| openHour / closeHour | 整数，`0 ≤ openHour < closeHour ≤ 24`，北京时间 | 已有 |
| weekdays | 0（周一）–6（周日）的非空无重复数组 | 已有 |
| seatReservable | 是否开放个人座位预约（M1） | **新增** |
| roomReservable | 是否开放整室申请（M2） | **新增** |
| facilities | 可选标签：`PROJECTOR` `AIR_CONDITIONER` `WHITEBOARD` `MICROPHONE` `COMPUTER` | **新增** |
| active / retired | 启用、注销标记 | 已有 |

- 迁移要求：已有房间 `code` 用 `R-<id 前 8 位>` 回填，`roomType=STUDY_ROOM`，`seatReservable=true`，`roomReservable=false`，`capacity`=座位数（最小 1）。这是阶段 3「schema 变更演示」的候选迁移。
- 验收：D-02-01-AC1 重复 code → 409 `ROOM_CODE_TAKEN`；AC2 `openHour ≥ closeHour` → 422；AC3 无 `room:manage` → 403；AC4 新建 `seatReservable=true` 且有启用座位的房间后，学生在 M1 搜索中能看到；AC5 迁移在含旧数据的库上执行后，旧房间可正常搜索预约（迁移测试）。

### D-02-02 房间维护　`P0`

- 修改（除 `id`、`code`）、停用（`active=false`，可恢复）、启用、注销（不可逆，级联注销该房间全部座位）。
- 业务规则：

| 编号 | 规则 | 违反时 |
| --- | --- | --- |
| D-02-02-R1 | 已注销房间不可修改、不可启用、不可新增座位 | 409 `ROOM_RETIRED` |
| D-02-02-R2 | 停用、注销、缩短开放时间、关闭 `seatReservable` 前，D 调用 M1 占用查询（X-09）；若该房间存在未来有效个人预约，返回 409 `ROOM_HAS_UPCOMING_RESERVATIONS {count}`，前端弹窗「该房间有 N 个未来预约，确认后将由系统取消并通知学生」；管理员勾选确认后带 `confirm=true` 重试 | 409 |
| D-02-02-R3 | 带 `confirm=true` 提交后，D 通过发件箱调用 M1 `room-closures`（X-08，P1）取消受影响预约；P0 阶段若 X-08 未完成，至少做到 R2 的提示与确认 | — |
| D-02-02-R4 | 重复注销返回同一注销结果（幂等） | — |
| D-02-02-R5 | 全部变更写审计 `d.room.update/deactivate/activate/retire`，detail 含变更字段新旧值 | — |

- 验收：D-02-02-AC1 停用无预约的房间 → 200，M1 搜索中消失；AC2 停用有 2 个未来预约的房间（未确认）→ 409 且 `count=2`、房间仍启用；AC3 确认后停用成功（P1：两个预约变为 `CANCELLED_BY_SYSTEM`，学生收到通知）；AC4 注销后其座位全部 `retired=true`。

### D-02-03 座位登记　`P0`

- 单个新增：`number` 1–10 字符，房间内唯一（注销后也不复用）；`socketType` 为 `NONE` / `FIXED`（靠近固定插座）/ `RAIL`（靠近移动导轨插座），默认 `NONE`；`active` 默认 true。
- 现有 `hasSocket` 布尔字段：迁移时 `true → FIXED`、`false → NONE`；接口继续返回只读派生字段 `hasSocket = socketType != NONE` 一个版本周期以兼容旧前端。
- 批量新增　`P1`：输入「前缀、起始序号、结束序号、补零位数、插座类型」，如 `A, 1, 40, 2, NONE` 生成 A-01～A-40；单次最多 200 个；**任一编号冲突则整批失败**（409 `SEAT_NUMBER_TAKEN`，列出冲突编号）。
- 验收：D-02-03-AC1 同房间重复编号 → 409；AC2 不同房间同编号 → 允许；AC3 批量 40 个成功后列表按自然顺序（A-2 在 A-10 前）；AC4 批量中有 1 个冲突 → 整批不创建。

### D-02-04 座位维护　`P0`

- 修改编号、插座类型；停用、启用、注销。停用/注销前同 D-02-02-R2（只统计该座位的未来预约）。
- 验收：D-02-04-AC1 停用座位后 M1 搜索不再返回该座位；AC2 修改插座类型后 M1 插座筛选立即反映。

### D-02-05 查询与可见范围　`P0`

| 调用者权限 | 可见房间 | 可见座位 |
| --- | --- | --- |
| `seat:reserve` | `active && !retired && seatReservable && (departmentId = null 或 = 本人院系)` | 上述房间中 `active` 的座位 |
| `application:create` | `active && !retired && roomReservable && (departmentId = null 或 = 本人院系)` | 不需要 |
| `repair:report` | 全部 `active && !retired` 房间 | 不需要 |
| `room:manage` / `operations:read` / `approval:venue` / `repair:dispatch` | 全部（含停用、注销，用于管理与历史） | 全部 |

- 访问他院系房间 → 403 `ROOM_FORBIDDEN`「该自习室仅对本院系开放」；访问停用/注销/不存在房间（非管理角色）→ 404 `ROOM_NOT_FOUND`。
- 列表筛选：`building`、`roomType`、`seatReservable`、`roomReservable`、`minCapacity`、`facility`；按 `building`、`code` 排序。
- 验收：D-02-05-AC1 stu-cs-01 列表含 H3-205，stu-ee-01 列表不含；AC2 stu-ee-01 直接 GET H3-205 → 403；AC3 teacher-cs 用 `roomReservable=true` 筛选只得到 H2-301、H6-110（H2-302 属 EE 不可见）。

### D-02-06 内部查询接口　`P0`

- `GET /internal/v1/rooms`、`GET /internal/v1/rooms/{id}`（服务令牌），返回全部状态的房间及座位，供 M1/M2/M3 在业务操作时重新校验。路径不变；除 `D_M1_TOKEN` 外，今天起也接受 `D_M2_TOKEN`、`D_M3_TOKEN`。

---

## D-03 通知服务

数据：`d.notifications`（站内信）、`d.notification_deliveries`（各渠道投递）。渠道：站内信 + 邮件。dev/staging/生产的邮件都发到 **Mailpit** 容器（自带网页，演示时可直接看到收到的邮件；不向真实邮箱发送，避免打扰与隐私风险）。

### D-03-01 接收通知请求　`P0`

- `POST /internal/v1/notifications`（服务令牌）：

```json
{
  "eventId": "m1:9b2e…:REMINDER_BEFORE_START",
  "recipientId": "u_7f3c…",
  "category": "M1_REMINDER_BEFORE_START",
  "title": "预约即将开始",
  "body": "您预约的三教 101 A-07 座位将于 14:00 开始，请按时签到。",
  "link": "/m1/reservations/9b2e…",
  "channels": ["IN_APP", "EMAIL"],
  "sourceSystem": "M1",
  "sourceRef": "9b2e…"
}
```

| 编号 | 规则 | 违反时 |
| --- | --- | --- |
| D-03-01-R1 | `eventId` 1–128 字符，由调用方按"来源:对象 ID:事件"稳定生成，重试时不变 | 422 |
| D-03-01-R2 | 同一 `eventId`、相同内容重复提交 → 200 返回原结果，不再生成站内信或邮件 | — |
| D-03-01-R3 | 同一 `eventId`、不同内容 | 409 `NOTIFICATION_EVENT_CONFLICT` |
| D-03-01-R4 | 收件人不存在或已停用 → 调用方应停止重试 | 422 `RECIPIENT_INVALID` |
| D-03-01-R5 | `category` 必须在 D-03-05 目录中（否则 `NOTIFICATION_CATEGORY_UNKNOWN`，CR-001）；`title` 1–60 字；`body` 1–500 字；`link` 只能是站内相对路径；`channels` 默认两个都发 | 422 |
| D-03-01-R6 | 首次接收返回 202 `{eventId, notificationId, status: "accepted"}`（小写，与 M1 现有确认解析一致）；"已接收"不等于"已送达" | — |
| D-03-01-R7 | 调用方不得在 `body` 中放签到码、密码、令牌 | 评审检查 |
| D-03-01-R8 | `sourceSystem` 必须与服务令牌对应的调用方一致，防止一个模块冒充另一个模块发通知（CR-001 增补，2026-12-11） | 403 `SOURCE_SYSTEM_MISMATCH` |

- 验收：D-03-01-AC1 同一 eventId 提交 3 次 → 站内信 1 条、Mailpit 邮件 1 封；AC2 内容不同 → 409；AC3 收件人停用 → 422；AC4 用户令牌调用 → 401。

### D-03-02 站内信　`P0`

- 接口：`GET /api/v1/notifications?unreadOnly=&offset=&limit=`（本人，时间倒序）、`GET /api/v1/notifications/unread-count`、`POST /api/v1/notifications/{id}/read`、`POST /api/v1/notifications/read-all`。
- 前端：顶栏铃铛显示未读数（每 30 秒轮询，页面不可见时暂停）；`/notifications` 列表页；点击通知标记已读并跳转 `link`。
- 规则：只能读写本人通知，访问他人通知 → 404。
- 验收：D-03-02-AC1 A 看不到 B 的通知；AC2 全部已读后未读数为 0；AC3 点击通知后该条变为已读并跳转到对应预约/申请/工单详情（浏览器）。

### D-03-03 邮件渠道　`P0`

| 编号 | 规则 |
| --- | --- |
| D-03-03-R1 | `d-worker` 每 10 秒扫描待发邮件，经 SMTP 发到用户 `email`；用户无邮箱则该渠道状态为 `SKIPPED` |
| D-03-03-R2 | 首次发送失败后最多重试 5 次，间隔依次为 1、5、15、60、240 分钟，仍失败则 `FAILED`（CR-001 澄清，2026-12-11） |
| D-03-03-R3 | 状态：`PENDING → SENT / FAILED / SKIPPED`；记录尝试次数和最后错误摘要（不含 SMTP 凭据） |
| D-03-03-R4 | worker 重启不重复发送已 `SENT` 的邮件；多个 worker 并行时同一封邮件只发一次（行锁领取加 2 分钟租约）。投递为「至少一次」：进程恰好在发出邮件、写回状态之前退出时，租约到期后会再发一次（CR-001 澄清） |

- 验收：D-03-03-AC1 Mailpit 收到正确的收件人、标题、正文；AC2 停掉 Mailpit → 状态保持 PENDING 并累计重试，恢复后发出；AC3 超过 5 次 → FAILED，可在 D-03-04 页面看到；AC4 已 `SENT` 的邮件在 worker 重启后不重发，两个 worker 并行时只发一次。

### D-03-04 通知投递管理　`P1`（`notification:admin`）

- `GET /api/v1/admin/notifications?status=&category=&sourceSystem=&from=&to=`；页面 `/admin/notifications`，可看到每条通知各渠道的状态、次数、错误。手动重试 `FAILED`　`P2`。

### D-03-05 通知目录　`P0`

各模块只能发送目录中的类别；标题与正文由发送方生成，以下为推荐文案。

| category | 触发方 | 收件人 | 推荐标题 |
| --- | --- | --- | --- |
| M1_RESERVATION_CREATED（P1） | M1 预约成功 | 学生 | 预约成功 |
| M1_REMINDER_BEFORE_START | M1 开始前 15 分钟 | 学生 | 预约即将开始 |
| M1_REMINDER_CHECKIN | M1 开始后 10 分钟未签到 | 学生 | 请尽快签到 |
| M1_NO_SHOW | M1 开始后 15 分钟未签到 | 学生 | 预约已取消并记违约 |
| M1_CANCELLED_BY_SYSTEM（P1） | M1 房间/座位停用 | 学生 | 预约已被系统取消 |
| M1_ROOM_UNDER_REPAIR（P1） | M1 收到 M3 下架 | 持有该房间未来预约的学生 | 自习室维修通知 |
| M1_BREACH_WARNING（P1） | M1 30 天内第 3 次违约 | 学生 | 违约提醒 |
| M2_SUBMITTED | M2 提交成功 | 申请人 | 申请已提交 |
| M2_TASK_ASSIGNED | M2 产生审批任务 | 该级审批人池 | 有新的审批待办 |
| M2_TASK_DUE_SOON（P1） | M2 任务剩 4 小时 | 该级审批人池 | 审批即将超时 |
| M2_DEPT_APPROVED（CR-001 增补） | M2 一级（院系）审批通过 | 申请人 | 已通过院系审批 |
| M2_APPROVED | M2 终审通过 | 申请人 | 申请已批准 |
| M2_REJECTED | M2 驳回 | 申请人 | 申请被驳回 |
| M2_EXPIRED | M2 超时撤销 | 申请人 | 申请因超时已撤销 |
| M2_SYNC_FAILED | M2 释放同步失败 | 场地管理员 | 教室占用同步失败 |
| M3_SUBMITTED | M3 新工单 | 全部调度员 | 新的报修工单 |
| M3_ASSIGNED | M3 派单/改派 | 维修工、报修人 | 工单已派单 |
| M3_IN_PROGRESS | M3 维修中 | 报修人 | 开始维修 |
| M3_COMPLETED | M3 完工 | 报修人 | 维修完成，请验收 |
| M3_REWORK | M3 验收不通过 | 维修工 | 工单需返工 |
| M3_CLOSED | M3 关闭 | 报修人、维修工 | 工单已关闭 |
| M3_ESCALATED | M3 超时升级 | 调度员（维修阶段另含维修工） | 工单已超时 |
| M3_AUTO_ACCEPTED（P1） | M3 自动验收 | 报修人 | 工单已自动验收 |
| M3_SYNC_FAILED | M3 写回失败 | 调度员 | 座位下架/恢复同步失败 |

### D-03-06 用户通知偏好　`P2`

- 用户可关闭邮件渠道；站内信不可关闭。

---

## D-04 操作审计

数据：`d.audit_events`（只追加）。

### D-04-01 审计写入　`P0`

- `POST /internal/v1/audit-events`（服务令牌）：

```json
{
  "eventId": "m2:ra_1a2b…:approval.approve:L1",
  "occurredAt": "2026-12-20T06:10:00Z",
  "sourceSystem": "M2",
  "actor": {"type": "USER", "id": "u_3c9d…", "displayName": "刘老师"},
  "action": "m2.approval.approve",
  "target": {"type": "application", "id": "ra_1a2b…", "code": "RA-20261220-0003"},
  "result": "SUCCESS",
  "detail": {"level": "DEPT", "comment": "同意"},
  "traceId": "4f1c…"
}
```

| 编号 | 规则 | 违反时 |
| --- | --- | --- |
| D-04-01-R1 | `actor.type` 为 `USER` / `SYSTEM`（如 `system:m1-scheduler`）/ `SERVICE` | 422 |
| D-04-01-R2 | 首次写入返回 202 `{eventId, status: "accepted"}`；`eventId` 幂等：同内容重复 → 200 同一结果；不同内容 → 409 `AUDIT_EVENT_CONFLICT` | 409 |
| D-04-01-R3 | `detail` 为 JSON，≤ 4 KB；不得含密码、令牌、签到码 | 422 `AUDIT_DETAIL_TOO_LARGE` |
| D-04-01-R4 | D 自身的审计（登录、用户、角色、房间、配置）在同一数据库事务内直接写入，不走 HTTP | — |
| D-04-01-R5 | **只追加**：不提供修改、删除接口；应用数据库账号对该表只有 INSERT/SELECT 权限（清理任务另用受限函数，P1） | PUT/DELETE → 405 |

- 业务模块通过各自发件箱调用本接口：业务成功不因审计暂时失败而回滚，但发件箱会持续重试，失败可见。

### D-04-02 必须审计的动作清单　`P0`

每个模块负责在自己的测试中断言"做了这个操作就有这条审计"。

| 模块 | action |
| --- | --- |
| D | `d.auth.login`、`d.auth.logout`、`d.user.create/update/disable/enable/reset_password`、`d.role.create/update/delete`、`d.room.create/update/deactivate/activate/retire`、`d.seat.create/update/deactivate/activate/retire`、`d.config.update` |
| M1 | `m1.reservation.create/cancel/checkin/checkin_manual/no_show/cancel_by_system`、`m1.checkin_code.view`、`m1.settings.update`、`m1.room_block.apply`（M2/M3 写入，actor 为对方服务） |
| M2 | `m2.application.submit/conflict/withdraw/cancel/expire/submit_failed`、`m2.approval.approve/reject`、`m2.sync.retry`、`m2.settings.update` |
| M3 | `m3.work_order.create/assign/reassign/start/complete/accept/accept_on_behalf/auto_accept/reject/cancel/rate/escalate`、`m3.sync.retry`、`m3.settings.update` |

### D-04-03 审计查询　`P0`（`audit:read`）

- `GET /api/v1/audit-events?sourceSystem=&action=&actorId=&targetType=&targetId=&result=&from=&to=&offset=&limit=`，按时间倒序；单次时间范围 ≤ 90 天，否则 422。
- 页面 `/admin/audit`：筛选栏 + 表格（时间、来源、操作者、动作、对象、结果）+ 详情抽屉（格式化 JSON）。
- 验收：D-04-03-AC1 学生在 M1 预约后，管理员按 `targetId=预约ID` 能查到 `m1.reservation.create`；AC2 无 `audit:read` → 403；AC3 `PUT/DELETE /api/v1/audit-events/{id}` → 405；AC4 同一 eventId 写入两次只有一条。

### D-04-04 保留与清理　`P1`

- `d-worker` 每天 03:00（北京时间）删除 `occurredAt` 早于 `auditRetentionDays`（默认 180 天）的记录；清理本身写一条 `d.audit.purge` 审计（含删除条数）。

### D-04-05 导出　`P2`

- 按当前筛选条件导出 CSV（最多 10 000 行）。

---

## D-05 统一配置　`P0`

- 各模块提供 `GET …/settings`（已登录即可读）与 `PUT …/settings`（需 `config:manage`），路径为 D、M1 的 `/api/v1/settings`，M2 的 `/api/m2/v1/settings`，M3 的 `/api/m3/v1/settings`，参数定义以 00 §7 为准。
- 前端 `/admin/settings` 页面按模块分组聚合显示：参数名、当前值、默认值、允许范围、说明；保存时只提交改动的模块。
- 规则：越界 → 422 `SETTING_OUT_OF_RANGE`（指出参数名与范围）；修改写审计 `<svc>.settings.update`（含新旧值）；只影响之后的新操作。
- 验收：D-05-AC1 把 M1 `maxReservationHours` 改为 2 后，新预约 3 小时被拒、已有 4 小时预约不受影响；AC2 设为 9 → 422；AC3 学生调用 PUT → 403；AC4 审计记录新旧值。
