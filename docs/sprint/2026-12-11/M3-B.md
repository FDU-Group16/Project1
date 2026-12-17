# M3-B 今日任务卡（建议：王子扬）

今天的卡：M3B-0 纪要、AGENTS.md、停用自动化 → M3B-1 D-03 通知 → M3B-2 M3 切换 → M3B-3 演示脚本。
横向职责（AI 协作规范与伦理）：记录开场会纪要；确认所有定时 AI 自动化已停用；18:25 主持期末演示彩排。

15:25 起建议开**两个 agent 会话**：一个写 AGENTS.md（窗口 ② 合并，工作量小），一个做 D-03（窗口 ③ 合并）。

---

## M3B-0 纪要、AGENTS.md、停用自动化

人工事项：

1. 14:30–14:55 按 `docs/plan/02-迭代计划与合并顺序.md` §9 的模板记录开场会纪要：参加人、每个决策点的结论与票数、反对意见、今天范围、延期清单、伦理议题。
2. 14:55–15:15 定稿纪要和 ADR-0004 的「决策过程」，交给 BASE-0 的同学放进基线 PR。
3. 当场确认每个人都停用了定时运行的 AI 自动开发（尤其是 M2 组以前的 m2-a、m2-b），写进纪要。

发给 agent 的部分（15:25 开始，窗口 ② 合并）：

- 分支：`docs/agents-rules`　评审：M2 组 1 人

~~~text
通用约束（必须遵守）：
1. 仓库 FDU-Group16/Project1。在你自己的工作区，从最新 develop 新建本卡指定的分支；只修改本卡「允许修改」列出的路径；不改其他模块目录。
2. 不新增依赖。
3. 先用不超过 10 行给出方案（大纲与要移动的文件），等我回复「可以」后再写。
4. 小步提交，提交信息格式「<type>(<scope>): <中文说明> [<需求号>]」，最后一行「AI-Assisted: <你的工具名>」。完成后运行 bash scripts/check.sh 并推送分支；不要合并，不要 force push。
5. 结束时给我：改动摘要、新 AGENTS.md 的行数、有疑问的地方。

任务卡 M3B-0：重写根目录 AGENTS.md（需求 E-01、E-13）。要求 ≤ 200 行，中文为主，只写「必须/禁止」，不写进度，不写「proposed/未批准」之类的免责叙述。先读现有 AGENTS.md、docs/requirements/00-需求说明与模板.md、docs/design/02-统一技术约定.md、docs/sprint/2026-12-11/00-总控.md。
内容：
1. 项目一句话；目录与模块边界（services/d、m1、m2、m3，apps/web，contracts，docs）；数据归属（每个服务独立 schema，跨服务只走 HTTP，不 import 其他服务内部代码）。
2. 需求与设计的唯一来源是 docs/requirements/ 与 docs/design/；与代码或其他文档冲突时先停下来问人。
3. 约定摘要：接口路径（按 docs/design/02 §1 的现行规则）、Problem 错误格式、UTC 与半开区间、Idempotency-Key 与 version、服务令牌命名、发件箱、迁移（版本化、已合并的迁移不得修改、从空库可重放、编号按当天预留）、不新增依赖、不在日志写令牌和签到码。
4. 常用命令：uv sync --frozen、npm --prefix apps/web ci、bash scripts/check.sh、python -m services.<服务>.migrate、python -m services.d.seed --profile demo。
5. 完成定义：测试名含验收编号、真实 PostgreSQL、关键规则做变异检查、更新本模块 STATUS.md（≤ 60 行）、PR 模板填写完整。
6. AI 协作：只按人写的任务卡工作（docs/ai/task-card.md），先给方案再实现；不得自动合并或解决冲突；不得设置定时自动开发；提交尾注 AI-Assisted。
7. 各模块局部 AGENTS.md 只补充本模块规则，不得与根文件冲突。
另外两件事：
- 用 git mv 把 services/m2/docs/automation/ 和 services/m2/docs/progress/ 移到 docs/archive/m2/，并在 docs/archive/README.md 写一句「历史过程文档，已不再维护」。
- 在 docs/ethics-log.md 追加 2026-12-11 条目：当天冲刺中 AI 只按任务卡工作、每个 PR 由其他组成员评审、停用了定时自动开发；参与者与遗留问题留空由我填写。
允许修改：AGENTS.md、docs/archive/、services/m2/docs/automation/、services/m2/docs/progress/、docs/ethics-log.md。
~~~

---

## M3B-1 D-03 通知

- 时间：14:55 出方案，15:25–16:30 实现，窗口 ③ 合并（排在 D-04 之后；如果来不及，顺延到窗口 ④ 第一个）
- 分支：`feat/d-D03-notifications`　评审：M2 组 1 人 + M1-A（公共前端）+ M2-A（迁移）
- 依赖：脚手架；D-01 的 users 表（M3-A 会先推送迁移提交，本地测试可基于他的分支，PR 在 D-01 合并后 rebase 到 develop）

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

任务卡 M3B-1：D-03 通知（需求 D-03-01、D-03-02、D-03-03、D-03-05，见 docs/requirements/D-公共层.md）。后端代码只放在 services/d/notifications/（脚手架已注册 router）与新建的 services/d/worker.py，沿用 D 的 psycopg + SQL 迁移写法。users 表（收件人邮箱）来自 D-01 的 003_identity.sql。

请完成：
1. 迁移 services/d/migrations/006_notifications.sql（编号已预留）：notifications（id、event_id 唯一、recipient_id、category、title、body、link、source_system、source_ref、payload_digest、created_at、read_at）；notification_deliveries（id、notification_id、channel IN_APP/EMAIL、status PENDING/SENT/FAILED/SKIPPED、attempts、next_attempt_at、last_error、sent_at）。
2. POST /internal/v1/notifications：用 require_service_caller(request, "D", ("M1", "M2", "M3")) 校验；请求 {eventId, recipientId, category, title, body, link?, channels?, sourceSystem, sourceRef?}；category 必须在 D-03-05 目录中（在代码里定义枚举）；title 1～60 字、body 1～500 字、link 只能是站内相对路径；首次 202 {eventId, notificationId, status: "accepted"}；同一 eventId 同内容 200 返回同一结果；不同内容 409 NOTIFICATION_EVENT_CONFLICT；收件人不存在或已停用 422 RECIPIENT_INVALID；同时写站内信与 EMAIL 投递记录（channels 默认两种都发）。
3. 站内信接口（身份用 D 现有的身份依赖）：GET /api/v1/notifications?unreadOnly=&offset=&limit=（本人，时间倒序）、GET /api/v1/notifications/unread-count、POST /api/v1/notifications/{id}/read、POST /api/v1/notifications/read-all；只能操作本人通知，访问他人通知 404。
4. services/d/worker.py（python -m services.d.worker）：每 10 秒用 SELECT … FOR UPDATE SKIP LOCKED 领取到期的 PENDING 邮件，用标准库 smtplib 发到 D_SMTP_HOST:D_SMTP_PORT（发件人 D_MAIL_FROM，收件人为 users.email；用户没有邮箱则 SKIPPED）；失败按 1、5、15、60、240 分钟退避，5 次后 FAILED；记录次数与错误摘要（不含凭据）；重启后不重发已 SENT 的邮件。
5. 前端：新建 apps/web/src/shared/components/NotificationBell.vue（显示未读数，每 30 秒轮询，页面不可见时暂停），在 apps/web/src/shared/layouts/AppLayout.vue 顶栏加一行引用；/notifications 列表页放在 apps/web/src/modules/d/notifications/（路由写在 notifications/routes.ts），点击一条通知标记已读并跳转到它的 link。
6. 新建 contracts/d-notifications.openapi.json（1.0.0）。

测试（services/d/tests/test_notifications.py）：D-03-01-AC1～AC4、D-03-02-AC1、AC2、D-03-03-AC1～AC4。邮件测试用 Docker 启动的 Mailpit，通过 Mailpit 的 HTTP API 断言收件；需要时在 scripts/test-business.py 中增加 Mailpit 的启动与清理。变异：去掉 eventId 去重（MUT-12），D-03-01-AC1 必须失败。
允许修改：services/d/notifications/、services/d/worker.py、services/d/migrations/006_notifications.sql、services/d/tests/test_notifications.py、scripts/test-business.py（Mailpit 部分）、apps/web/src/shared/components/NotificationBell.vue、apps/web/src/shared/layouts/AppLayout.vue（只加一行）、apps/web/src/modules/d/notifications/、contracts/d-notifications.openapi.json。
~~~

---

## M3B-2 M3 切换真实身份并接入通知审计

- 时间：16:35–17:35，窗口 ④ 合并
- 分支：`feat/m3-real-identity`　评审：M2 组 1 人 + M1-A（M3 调 M1 的部分如有改动）
- 依赖：窗口 ③（D-01、D-02、D-03、D-04 已合并）

~~~text
通用约束（必须遵守）：
1. 仓库 FDU-Group16/Project1。在你自己的工作区，从最新 develop 新建本卡指定的分支；只修改本卡「允许修改」列出的路径；不改其他模块目录；跨服务只通过 HTTP 调用，不 import 其他服务的内部代码。
2. 不新增依赖：不改 pyproject.toml、uv.lock、apps/web/package.json、apps/web/package-lock.json。确实需要时先停下来问我。
3. 接口路径保持现有风格：D 与 M1 的公开接口是 /api/v1/…、内部接口是 /internal/v1/…；M2 是 /api/m2/v1/…；M3 是 /api/m3/v1/…。新接口的错误用 services/platform.py 的 Problem 与 install_errors（Problem Details：type、title、status、code、detail）；M3 现有的错误格式今天不改。
4. 时间一律 UTC（RFC 3339，带 Z），时段半开 [开始, 结束)；"日期""开放时间"按 Asia/Shanghai 计算。
5. 需求以 docs/requirements/ 为准，错误码和中文提示语照抄需求文件；今天的接口约定见 docs/sprint/2026-12-11/00-总控.md §8。需求没写清的地方不要自行决定，列出来问我。
6. 测试用真实 PostgreSQL（bash scripts/check.sh 通过 scripts/test-business.py 启动 Docker 数据库），测试名包含验收编号；不要 mock 被测逻辑；标「变异」的规则，临时破坏实现确认测试会失败，再恢复，并在总结中写明结果。
7. 不在代码、日志、测试数据中写入真实密码或令牌；令牌只从环境变量读取。
8. 先用不超过 10 行给出方案（改哪些文件、表或接口、测试清单），等我回复「可以」后再写代码。
9. 小步提交，提交信息格式「<type>(<scope>): <中文说明> [<需求号>]」，最后一行「AI-Assisted: <你的工具名>」。完成后运行 bash scripts/check.sh 并推送分支；不要合并，不要 force push；与他人分支冲突时停下来告诉我，由我手工解决。
10. 结束时给我：改动摘要、测试结果（含变异检查）、没完成或有疑问的地方。

任务卡 M3B-2：M3 只使用真实 D-01，并把通知与审计接到 D-03、D-04（需求 M3-01-R1、M3-01-R4、M3-01 分类、M3-10、M3-11，以及 docs/requirements/D-公共层.md 中 D-03-05、D-04-02 的 M3 部分）。开工前 git pull，确认窗口 ③ 已合并。

请完成：
1. 删除运行时开发替身：services/m3/dev_dependencies.py、services/m3/dev_m1_stub.py、run-dev.sh 中的替身启动、M3_DIRECTORY_MODE 的开发分支、/api/m3/v1/context 返回的演示身份列表（/context 只保留运行模式）。测试需要的假服务挪到 services/m3/tests/ 中，只在测试里使用。更新 services/m3/DEPENDENCIES.json，保证 scripts/check-dependencies.py 通过。
2. 身份与目录继续调用 D 的 /api/v1/auth/me、/api/v1/rooms、/api/v1/repair-technicians（正式 D-01 保持兼容）；去掉「有 seat:reserve 也能报修」的过渡规则（M3-01-R1）。
3. Alembic 迁移 services/m3/migrations/versions/0002_alignment.py（保持单一 head）：工单编号 code（WO-YYYYMMDD-NNNN，北京时间日期 + 当日序号，并发下唯一）；分类增加 NETWORK（网络与多媒体）。
4. 在现有事务发件箱中增加 NOTIFICATION 与 AUDIT 两类事件，由现有 worker 投递到 D 的 /internal/v1/notifications 与 /internal/v1/audit-events（令牌 D_M3_TOKEN，格式见 00-总控.md §8；回执 {eventId, status: "accepted"}）：
   - 通知：M3_SUBMITTED（全部调度员，名单用 GET {D_BASE_URL}/internal/v1/users?permission=repair:dispatch）、M3_ASSIGNED（维修工与报修人，改派时原维修工也收到）、M3_IN_PROGRESS、M3_COMPLETED、M3_REWORK、M3_CLOSED、M3_ESCALATED、M3_SYNC_FAILED，标题用 D-03-05 推荐文案，link 为 /m3/orders/<工单ID>；
   - 审计：按 D-04-02 的 M3 动作清单（m3.work_order.create、assign、reassign、start、complete、accept、accept_on_behalf、reject、cancel、rate、escalate，m3.sync.retry）。
5. 前端 apps/web/src/modules/m3/：去掉演示身份相关界面；列表与详情显示工单编号；分类下拉增加「网络与多媒体」。
6. 更新 contracts/m3-work-orders.*、contracts/m3-directory-dependencies.md，把 services/m3/STATUS.md 重写为 ≤ 60 行。

测试：原有 M3 测试在 PostgreSQL 上全部通过；新增编号格式与并发唯一、NETWORK 分类、每类动作产生对应的通知与审计发件箱记录；services/m3/tests/mutation_check.py 继续通过。
允许修改：services/m3/、apps/web/src/modules/m3/、contracts/m3-work-orders.*、contracts/m3-directory-dependencies.md。
~~~

---

## M3B-3 期末演示脚本

- 时间：17:35–18:10，窗口 ⑤ 合并
- 分支：`docs/demo-script`　评审：M1-B

~~~text
任务卡 M3B-3：写期末演示脚本 docs/demo/期末演示脚本.md（需求 E-04～E-07、E-11、X-01、X-02）。只新建这一个文件，不改其他文件；先给大纲，我回复「可以」后再写。
内容：按任务书第 5 页的 5 项必演（全新环境经流水线部署、提交变更触发构建与测试、含 schema 变更的部署、生产发布与回退、跨模块链路）逐项写：操作者、使用的演示账号用户名（不写密码）、页面路径或命令、每一步预期看到的结果、出问题时的备选（例如改放录屏）。跨模块链路用 docs/requirements/X-跨模块集成.md 的 IT-01（M3 报修 → M1 下架 → 验收恢复）与 IT-04（M2 提交预占 → 驳回回滚）。schema 变更用 D-02 的 004_master_data_ext.sql（has_socket → socket_type、房间编码回填）。最后附一张「谁负责哪一项」的表。
提交信息：docs(docs): 期末演示脚本 [E-11]，最后一行 AI-Assisted: <你的工具名>。推送分支，不要合并。
~~~
