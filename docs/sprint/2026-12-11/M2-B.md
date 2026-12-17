# M2-B 今日任务卡（建议：STAMONI）

今天三张卡：M2B-1 D-04 操作审计 → M2B-2 审批侧与超时 → M2B-3 追踪矩阵。
横向职责（需求与追踪）：14:30 主持开场会；14:55–15:20 评审 BASE-0 基线 PR（只看是否完整、纪要与决策是否写清）；全天有人对需求有疑问时由你当场裁定，必要时在会后补变更单。

---

## M2B-1 D-04 操作审计

- 时间：14:55 出方案，15:25–16:30 实现，窗口 ③ 合并（排在 D-01、D-02 之后）
- 分支：`feat/d-D04-audit`　评审：M1-A（D 公共层）+ M2-A（迁移）
- 依赖：脚手架（`services/d/audit/` 已建好并注册）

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

任务卡 M2B-1：D-04 操作审计（需求 D-04-01、D-04-03，见 docs/requirements/D-公共层.md）。代码只放在 services/d/audit/（脚手架已建好并在 services/d/main.py 注册），沿用 D 现有的 psycopg + SQL 迁移写法。

请完成：
1. 迁移 services/d/migrations/005_audit.sql（编号已预留）：audit_events 表（event_id 唯一、occurred_at、source_system、actor_type、actor_id、actor_display_name、action、target_type、target_id、target_code、result、detail jsonb、trace_id、received_at），对 occurred_at、(target_type, target_id)、actor_id 建索引；加触发器禁止 UPDATE 和 DELETE（只追加）。
2. POST /internal/v1/audit-events：用 services.platform.require_service_caller(request, "D", ("M1", "M2", "M3")) 校验；按 D-04-01 校验字段（actor.type ∈ USER/SYSTEM/SERVICE，result ∈ SUCCESS/FAILURE，detail 序列化后超过 4 KB 返回 422 AUDIT_DETAIL_TOO_LARGE）；首次写入 202 {eventId, status: "accepted"}；同一 eventId 同内容 200 返回同一结果；不同内容 409 AUDIT_EVENT_CONFLICT。
3. 提供同进程函数 record(conn, event)，在 services/d/audit/__init__.py 导出，供 D 自己的代码在同一事务里写审计（D-01 登录与用户变更、D-02 房间变更稍后会调用），与 HTTP 接口共用同一套校验。
4. GET /api/v1/audit-events：需要 audit:read（身份用 D 现有的身份依赖）；筛选 sourceSystem、action、actorId、targetType、targetId、result、from、to，offset/limit；按时间倒序；时间范围超过 90 天返回 422。
5. 页面 /admin/audit（apps/web/src/modules/d/audit/，路由写在脚手架建好的 audit/routes.ts，meta 权限 audit:read）：筛选栏 + 表格（时间、来源、操作者、动作、对象、结果）+ 详情抽屉（格式化显示 detail JSON）。
6. 新建 contracts/d-audit.openapi.json（版本 1.0.0）。

测试（services/d/tests/test_audit.py）：D-04-03-AC2（无权限 403）、AC3（PUT/DELETE 返回 405）、AC4（同一 eventId 只有一条），以及冲突 409、4 KB 上限、筛选与 90 天限制、触发器阻止 UPDATE。变异：去掉 eventId 幂等判断，AC4 必须失败。
允许修改：services/d/audit/、services/d/migrations/005_audit.sql、services/d/tests/test_audit.py、apps/web/src/modules/d/audit/、contracts/d-audit.openapi.json。
~~~

---

## M2B-2 审批侧与超时撤销

- 时间：16:35–17:35，窗口 ④ 合并（排在 M2 申请侧之后）
- 分支：`feat/m2-approvals`　评审：M1 组 1 人
- 依赖：M2 骨架（窗口 ②）、D-01 用户目录（窗口 ③）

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

任务卡 M2B-2：M2 审批侧与超时自动撤销（需求 M2-04、M2-05、M2-08 的 R1～R5、M2-10，规则与错误码见 docs/requirements/M2-整教室预约与审批.md）。只改 services/m2/api_approvals.py、services/m2/approvals.py、审批相关测试与页面；通用操作一律用 M2-A 的 services/m2/tasks.py（open_task、close_open_tasks、enqueue_release、enqueue_notification、enqueue_audit、add_event、deadline_for），不要再写一套。

请完成：
1. GET /api/m2/v1/approval-tasks?status=PENDING：只返回当前用户有资格处理的任务——DEPT 级要求 approval:dept 且院系与申请人相同；VENUE 级要求 approval:venue；两级都排除本人提交的申请；按 deadline 升序。GET /api/m2/v1/approval-tasks/{id}；GET /api/m2/v1/approval-records（本人处理过的任务，分页）。
2. POST /api/m2/v1/approval-tasks/{id}/approve {version, comment?（≤ 500 字）} 与 /reject {version, reason（5～500 字）}：
   - 用条件更新 WHERE status = 'PENDING' AND version = :v AND deadline_at > now，保证并发审批、审批与超时竞争都只有一个结果生效；分别返回 409 TASK_ALREADY_HANDLED、409 TASK_EXPIRED；审批本人申请 403 SELF_APPROVAL_FORBIDDEN；无权限 403。
   - DEPT 通过 → 申请 PENDING_VENUE、open_task(VENUE)、通知二级审批人池（D-01 目录 permission=approval:venue，排除申请人）、通知申请人「已通过院系审批」。
   - VENUE 通过 → 申请 APPROVED（不调用 M1，预占保持）、通知申请人 M2_APPROVED。
   - 任一级驳回 → 申请 REJECTED、close_open_tasks、enqueue_release、通知申请人 M2_REJECTED（带理由）。
   - 每一步都写 add_event 时间线与审计（m2.approval.approve / m2.approval.reject，detail 含级别与意见）。
3. services/m2/approvals.py 的 expire_due_tasks(now)：PENDING 且 deadline_at ≤ now 的任务 → EXPIRED，申请 → EXPIRED，enqueue_release，通知申请人 M2_EXPIRED，审计 actor 为 system:m2-worker；多个 worker 并行时每个任务只处理一次（FOR UPDATE SKIP LOCKED 或条件更新）。确认 services/m2/worker.py 已调用它。
4. 页面（apps/web/src/modules/m2/，路由写在 approval.routes.ts，meta 权限 approval:dept 或 approval:venue）：/m2/tasks 待办（剩余时间少于 4 小时标红）、/m2/tasks/:id（申请详情 + 通过/驳回表单，驳回理由必填）、/m2/records 我的审批记录。

测试（真实 PG、冻结时钟；D 用户目录用测试代码里的 HTTP 夹具）：M2-04-AC1～AC6、M2-05-AC1～AC3、M2-08-AC1～AC5、M2-10-AC1～AC3。变异：允许审批本人申请（MUT-06）、超时判断由 >= 改成 >（MUT-05），对应测试必须失败。
允许修改：services/m2/api_approvals.py、services/m2/approvals.py、services/m2/worker.py（只补调用一行，如已存在则不改）、services/m2/tests/test_approvals*.py、apps/web/src/modules/m2/ 下的审批页面与 approval.routes.ts。
~~~

---

## M2B-3 追踪矩阵

- 时间：17:35–18:05，窗口 ⑤ 合并
- 分支：`docs/traceability`　评审：M3 组 1 人

~~~text
通用约束（必须遵守）：
1. 仓库 FDU-Group16/Project1。在你自己的工作区，从最新 develop 新建本卡指定的分支；只修改本卡「允许修改」列出的路径；不改其他模块目录。
2. 不新增依赖。
3. 先用不超过 10 行给出方案，等我回复「可以」后再写代码。
4. 小步提交，提交信息格式「<type>(<scope>): <中文说明> [<需求号>]」，最后一行「AI-Assisted: <你的工具名>」。完成后运行 bash scripts/check.sh 并推送分支；不要合并，不要 force push。
5. 结束时给我：改动摘要、生成结果的统计、有疑问的地方。

任务卡 M2B-3：需求追踪矩阵（需求 E-10）。
1. 新建 scripts/trace.py（只用标准库）：
   - 解析 docs/requirements/*.md 中的需求编号（如 D-01-01、M1-03、X-01、E-05、AG-03）、标题中的优先级（`P0`/`P1`/`P2`）和验收编号（如 M1-03-AC4）；
   - 扫描 services/**/tests、tests/integration、apps/web/**/tests 中出现的验收编号，兼容 M1_03_AC4 与 M1-03-AC4 两种写法，记录「文件:函数或用例名」；
   - 扫描 git log 提交信息里方括号中的需求号，记录首次出现的提交 SHA；
   - 读取 docs/requirements/deferred.yml（需求号 → 延期原因）。
2. 生成 docs/requirements/traceability.md：表头「需求 | 优先级 | 状态 | 测试 | 首次提交 | 备注」；状态规则：有测试 → 已验证；只有提交 → 已实现；在 deferred.yml 中 → 已延期（备注写原因）；其余 → 未开始。末尾单列「没有任何测试的 P0 验收标准」。
3. 按 docs/sprint/2026-12-11/00-总控.md §1「今天不做」与「有时间就做」中最终没做的项写 docs/requirements/deferred.yml（每条写原因，例如「12/11 冲刺范围外，期末前完成」）。
4. 在 scripts/check.sh 末尾加一行运行 trace.py（只生成文件，不因缺测试而失败）。
允许修改：scripts/trace.py、scripts/check.sh（只加一行）、docs/requirements/traceability.md、docs/requirements/deferred.yml。
~~~
