# M2-A 今日任务卡（建议：kswyf426）

今天两张卡：M2A-1 M2 骨架与数据库 → M2A-2 申请侧。
横向职责（数据库与迁移）：今天所有带迁移文件的 PR（D 的 003～006、M1 的 005、M2 的 0004、M3 的 0002）都要你批准；重点看编号是否按 `00-总控.md` §7、是否改了已合并的迁移、能否从空库重放。

M2 是今天唯一从零开始的模块，也是关键路径之一。M2A-1 要在 16:00 前推送，让 M2-B 能在骨架上开工。

---

## M2A-1 M2 骨架与数据库

- 时间：14:55 出方案，15:25–15:55 实现，窗口 ② 第一个合并
- 分支：`feat/m2-skeleton`　评审：M1 组 1 人
- 依赖：无（脚手架合入后 rebase 即可）

~~~text
通用约束（必须遵守）：
1. 仓库 FDU-Group16/Project1。在你自己的工作区，从最新 develop 新建本卡指定的分支；只修改本卡「允许修改」列出的路径；不改其他模块目录；跨服务只通过 HTTP 调用，不 import 其他服务的内部代码。
2. 不新增依赖：不改 pyproject.toml、uv.lock、apps/web/package.json、apps/web/package-lock.json。确实需要时先停下来问我。
3. 接口路径保持现有风格：D 与 M1 的公开接口是 /api/v1/…、内部接口是 /internal/v1/…；M2 是 /api/m2/v1/…；M3 是 /api/m3/v1/…。新接口的错误用 services/platform.py 的 Problem 与 install_errors（Problem Details：type、title、status、code、detail）。
4. 时间一律 UTC（RFC 3339，带 Z），时段半开 [开始, 结束)；"日期""开放时间"按 Asia/Shanghai 计算。
5. 需求以 docs/requirements/ 为准，错误码和中文提示语照抄需求文件；今天的接口约定见 docs/sprint/2026-12-11/00-总控.md §8。需求没写清的地方不要自行决定，列出来问我。
6. 测试用真实 PostgreSQL（bash scripts/check.sh 通过 scripts/test-business.py 启动 Docker 数据库），测试名包含验收编号（如 test_D_01_01_AC3_...）；不要 mock 被测逻辑；标「变异」的规则，临时破坏实现确认测试会失败，再恢复，并在总结中写明结果。
7. 不在代码、日志、测试数据中写入真实密码或令牌；令牌只从环境变量读取。
8. 先用不超过 10 行给出方案（改哪些文件、表或接口、测试清单），等我回复「可以」后再写代码。
9. 小步提交，提交信息格式「<type>(<scope>): <中文说明> [<需求号>]」，最后一行「AI-Assisted: <你的工具名>」。完成后运行 bash scripts/check.sh 并推送分支；不要合并，不要 force push；与他人分支冲突时停下来告诉我，由我手工解决。
10. 结束时给我：改动摘要、测试结果（含变异检查）、没完成或有疑问的地方。

任务卡 M2A-1：M2 骨架与全部数据库表（需求 M2-03-R6/R9、M2-08-R1、M2-11-R1/R2、E-07）。目的是让 M2-A（申请侧）与 M2-B（审批侧）之后只改各自的文件。先读 services/m2/ 现有代码（db.py、uow.py、models.py、applications.py、application_creation.py、idempotency.py、migrations/）和 docs/requirements/M2-整教室预约与审批.md。

请完成：
1. Alembic 迁移 0004_m2_workflow（down_revision 指向当前唯一 head），一次建好今天需要的全部表和列，保持单一 head：
   - applications：补充 code（RA-YYYYMMDD-NNNN，唯一）、activity_type（LECTURE/MEETING/CLASS/STUDENT_ACTIVITY/OTHER）、title、attendee_count、description、room_name 快照、applicant_department_id、status（SUBMITTING/PENDING_DEPT/PENDING_VENUE/APPROVED/REJECTED/WITHDRAWN/EXPIRED/CANCELLED/CONFLICT/SUBMIT_FAILED）、version、m1_sync_state（HELD/RELEASING/RELEASED/RELEASE_FAILED，可空）、m1_revision、submit_attempts、created_at、updated_at（已有字段复用，名称以现有模型为准）。
   - approval_tasks：id、application_id、level（DEPT/VENUE）、department_id（DEPT 级用）、status（PENDING/APPROVED/REJECTED/EXPIRED/CLOSED）、deadline_at、version、handled_by、handled_by_name、handled_at、comment、created_at。
   - application_events（详情页时间线）：id、application_id、type、actor_id、actor_name、detail（jsonb）、created_at。
   - outbox：id、kind（M1_BLOCK/NOTIFICATION/AUDIT）、payload（jsonb）、idempotency_key（唯一）、status（PENDING/DONE/FAILED）、attempts、next_attempt_at、last_error、created_at。
   - code_counters：day（date 主键）、last_value。
   - 不要使用需要超级用户才能创建的扩展（如 btree_gist）；同一房间时段互斥今天用房间级 advisory lock 加事务内查询实现。
2. services/m2/main.py：create_app("m2-api") + services.platform.install_errors；include 两个 router，前缀 /api/m2/v1：services/m2/api_applications.py（申请侧，归你）与 services/m2/api_approvals.py（审批侧，归 M2-B，先建空 router）。
3. services/m2/clients.py（只走 HTTP，超时 2 秒，不跟随重定向，严格校验响应字段）：
   - 身份：GET {D_BASE_URL}/api/v1/auth/me，转发用户令牌；D 返回 401 → 401，其余失败 → 503 DEPENDENCY_UNAVAILABLE，绝不回退任何演示身份；
   - 房间：GET {D_BASE_URL}/internal/v1/rooms/{id}，令牌 D_M2_TOKEN；
   - 用户目录：GET {D_BASE_URL}/internal/v1/users?permission=&departmentId=，令牌 D_M2_TOKEN；
   - M1 写回：PUT {M1_BASE_URL}/internal/v1/room-blocks/m2/{applicationId}，令牌 M1_M2_TOKEN，请求与回执按 contracts/m1-room-blocks.openapi.json。
4. services/m2/tasks.py（你维护，M2-B 调用；写清楚函数文档）：deadline_for(created_at, starts_at) = min(created_at + 24h, starts_at − 2h)；open_task(conn, application, level, now)；close_open_tasks(conn, application_id, status, now)；enqueue_release(conn, application, now)（往发件箱写 M1 RELEASED revision 2，m1_sync_state 改为 RELEASING）；enqueue_notification(conn, ...) 与 enqueue_audit(conn, ...)（格式见 00-总控.md §8，令牌 D_M2_TOKEN）；add_event(conn, ...)；next_code(conn, now)。
5. services/m2/worker.py：每 M2_WORKER_INTERVAL_SECONDS 秒（默认 60）循环调用 retry_submitting()、dispatch_outbox()（这两个由你在 M2A-2 实现，先放空函数）和 services.m2.approvals.expire_due_tasks(now)（M2-B 实现，先在 services/m2/approvals.py 放一个空函数）。
6. services/m2/migrate.py：python -m services.m2.migrate 执行 alembic upgrade head。
7. 让根检查运行 M2 测试：在 scripts/test-business.py 中按 D、M1、M3 的方式为 M2 准备数据库，并运行 services/m2/tests；现有 68 项测试继续通过（需要的环境变量在脚本里设置）。
8. 前端：apps/web/src/modules/m2/routes.ts 改为汇总 apply.routes.ts（你）与 approval.routes.ts（M2-B，先导出空数组）。
9. 更新 contracts/m2.openapi.json：路径统一为 /api/m2/v1/…，按需求 M2-01～M2-11 列出今天的接口（字段与错误码以需求为准）。

验收：从空库 alembic upgrade head 成功且只有一个 head；uvicorn services.m2.main:app 能启动，/healthz、/version 正常；bash scripts/check.sh 通过，且确实运行了 M2 测试。
允许修改：services/m2/、apps/web/src/modules/m2/routes.ts 与两个新路由文件、scripts/test-business.py（M2 部分）、contracts/m2.openapi.json。
~~~

---

## M2A-2 申请侧（含 M1 预占）

- 时间：16:00–17:35，窗口 ④ 第一个合并
- 分支：`feat/m2-applications`　评审：M1-A（调用 M1 的代码必须他批准）
- 依赖：M2A-1；与 D-01、D-02 的真实联调在窗口 ③ 之后

~~~text
通用约束（必须遵守）：
1. 仓库 FDU-Group16/Project1。在你自己的工作区，从最新 develop 新建本卡指定的分支；只修改本卡「允许修改」列出的路径；不改其他模块目录；跨服务只通过 HTTP 调用，不 import 其他服务的内部代码。
2. 不新增依赖：不改 pyproject.toml、uv.lock、apps/web/package.json、apps/web/package-lock.json。确实需要时先停下来问我。
3. 接口路径保持现有风格：D 与 M1 的公开接口是 /api/v1/…、内部接口是 /internal/v1/…；M2 是 /api/m2/v1/…；M3 是 /api/m3/v1/…。新接口的错误用 services/platform.py 的 Problem 与 install_errors（Problem Details：type、title、status、code、detail）。
4. 时间一律 UTC（RFC 3339，带 Z），时段半开 [开始, 结束)；"日期""开放时间"按 Asia/Shanghai 计算。
5. 需求以 docs/requirements/ 为准，错误码和中文提示语照抄需求文件；今天的接口约定见 docs/sprint/2026-12-11/00-总控.md §8。需求没写清的地方不要自行决定，列出来问我。
6. 测试用真实 PostgreSQL（bash scripts/check.sh 通过 scripts/test-business.py 启动 Docker 数据库），测试名包含验收编号（如 test_D_01_01_AC3_...）；不要 mock 被测逻辑；标「变异」的规则，临时破坏实现确认测试会失败，再恢复，并在总结中写明结果。
7. 不在代码、日志、测试数据中写入真实密码或令牌；令牌只从环境变量读取。
8. 先用不超过 10 行给出方案（改哪些文件、表或接口、测试清单），等我回复「可以」后再写代码。
9. 小步提交，提交信息格式「<type>(<scope>): <中文说明> [<需求号>]」，最后一行「AI-Assisted: <你的工具名>」。完成后运行 bash scripts/check.sh 并推送分支；不要合并，不要 force push；与他人分支冲突时停下来告诉我，由我手工解决。
10. 结束时给我：改动摘要、测试结果（含变异检查）、没完成或有疑问的地方。

任务卡 M2A-2：M2 申请侧（需求 M2-01、M2-02 基础列表、M2-03、M2-06、M2-09、M2-11，规则、状态机与错误码见 docs/requirements/M2-整教室预约与审批.md）。基于已合并的 M2 骨架（services/m2/tasks.py、clients.py、worker.py）。

请完成：
1. GET /api/m2/v1/rooms：返回本人可申请的房间（M2-01-R2），数据来自 D-02（可用用户令牌调 D 的 /api/v1/rooms?roomReservable=true），不在 M2 保存房间副本。
2. POST /api/m2/v1/applications（必须带 Idempotency-Key，尽量复用现有 application_creation 的幂等存储）：
   - 校验 M2-01-R1～R4（审批人从 D-01 目录查：一级 permission=approval:dept&departmentId=申请人院系，二级 permission=approval:venue，都排除申请人本人）与 M2-03-R1～R8；在房间级 advisory lock 下检查重叠申请（R6）；事务内创建申请（SUBMITTING，生成编号）。
   - 事务提交后同步调用 M1 PUT room-blocks/m2/{id}，ACTIVE、revision 1，超时 3 秒：
     · 200 且回执与请求一致 → PENDING_DEPT、m1_sync_state = HELD、tasks.open_task(DEPT)，发件箱写通知（申请人 M2_SUBMITTED，一级审批人池每人一条 M2_TASK_ASSIGNED）与审计 → 返回 201；
     · 409 且属于「已有个人预约冲突」（错误码以 services/m1/blocks.py 实际返回为准，注意和版本冲突区分）→ CONFLICT，审计 → 返回 409 ROOM_HAS_PERSONAL_RESERVATIONS「该时段已有 N 个个人座位预约，无法整室申请，请选择 7 天以后或其他时段」；
     · 超时、502、503、504 → 保持 SUBMITTING，返回 202；worker 的 retry_submitting 用同一请求体与 revision 按 1/5/30/120/600 秒重试，5 次仍失败 → SUBMIT_FAILED、tasks.enqueue_release、通知申请人；
     · 401、403、422 → SUBMIT_FAILED，通知场地管理员 M2_SYNC_FAILED，返回 502 UPSTREAM_REJECTED。
3. GET /api/m2/v1/applications（本人，按状态筛选，offset/limit）与 GET /api/m2/v1/applications/{id}（含 timeline、m1Sync、allowedActions；他人访问 404）。
4. POST /api/m2/v1/applications/{id}/withdraw {version, reason?}：仅本人、仅 PENDING_DEPT/PENDING_VENUE → WITHDRAWN、tasks.close_open_tasks(CLOSED)、tasks.enqueue_release、审计；版本不一致 409。
5. POST /api/m2/v1/applications/{id}/retry-sync：需要 approval:venue 或 config:manage；用相同 revision 与载荷重新投递；审计 m2.sync.retry。
6. dispatch_outbox：投递 M1_BLOCK、NOTIFICATION、AUDIT 三类；网络错误与 502/503/504 按 1/5/30/120/600 秒重试，5 次后 FAILED（M1 释放失败时 m1_sync_state = RELEASE_FAILED，并通知场地管理员）；401/403/404/409/422 不重试，直接 FAILED 并记录错误码；M1 释放成功后 m1_sync_state = RELEASED。
7. 页面（apps/web/src/modules/m2/，路由写在 apply.routes.ts，meta 权限 application:create）：/m2 可申请教室列表；/m2/apply 申请表（把现有草稿页接到真实接口，分别处理 201、202、409、422）；/m2/applications 我的申请；/m2/applications/:id 详情与时间线（「撤回」「重试同步」按 allowedActions 显示）。

测试（真实 PG；D 与 M1 用测试代码里的 HTTP 夹具服务器模拟 200、409、503）：M2-01-AC1、AC2、AC4、AC5，M2-03-AC2～AC8，M2-06-AC1～AC3，M2-11-AC1、AC2。变异：去掉同房间重叠校验（MUT-07），M2-03-AC4 必须失败。
允许修改：services/m2/（api_approvals.py、approvals.py 除外）、apps/web/src/modules/m2/（审批页面与 approval.routes.ts 除外）、contracts/m2.openapi.json、services/m2/STATUS.md（重写为 ≤ 60 行）。
~~~
