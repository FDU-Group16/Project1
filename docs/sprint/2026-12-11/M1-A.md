# M1-A 今日任务卡（建议：Tastezz）

今天三张卡：M1A-1 脚手架 → M1A-2 D-02 扩展 → M1A-3 M1 切换与规则补齐。
横向职责（架构与契约）：今天所有改 `contracts/`、`services/common.py`、`services/platform.py`、`apps/web/src/shared/` 的 PR 都要你批准；看到偏离 `00-总控.md` §8 约定的实现，直接在 PR 里指出。

人工事项：窗口 ① 前，为 `m1` 分支上尚未合入 develop 的两个提交（`1b214d5` 修复接口异常处理和手机签到输入、`fb3a154` 调度器监控）开 PR 到 develop，冲突由你手工解决，交给 M1-B 在窗口 ① 合并。

---

## M1A-1 脚手架

- 时间：14:55–15:20，窗口 ① 合并（排在 BASE-0、部署切换、m1 提交之后）
- 分支：`chore/scaffold-parallel`　评审：M1-B
- 依赖：无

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

任务卡 M1A-1：并行开发脚手架（需求 E-01、NFR-07）。目的是让 6 个人今天并行开发时不在同一文件上冲突。不写任何业务逻辑。

请完成：
1. 在 services/d/ 下新建三个包 identity/、notifications/、audit/，各含 __init__.py 和 router.py（router = APIRouter()，暂无路由；文件头注释写明归属：identity 归 M3-A、需求 D-01；notifications 归 M3-B、需求 D-03；audit 归 M2-B、需求 D-04）。在 services/d/main.py 中 include 这三个 router（放在主数据 router 之后），其余逻辑保持不动（test_accounts 的安装保持原样，D-01 的同学会处理）。
2. 在 services/platform.py 增加 require_service_caller(request, callee: str, allowed: tuple[str, ...]) -> str：读取请求头 Authorization: Bearer <令牌>，用 secrets.compare_digest 依次与环境变量 f"{callee}_{caller}_TOKEN" 比较（例如 callee="D"、caller="M2" 对应 D_M2_TOKEN），匹配则返回调用方名；令牌缺失或不匹配抛 Problem(401, "SERVICE_TOKEN_INVALID", ...)；允许的调用方一个都没配置时抛 Problem(503, "SERVICE_TOKEN_NOT_CONFIGURED", ...)。不得记录令牌。单元测试覆盖正确、错误、缺失、未配置四种情况。
3. 在 services/common.py 的 create_app 中增加 GET /version（不进 OpenAPI 文档），返回 {"service": 服务名, "version": 环境变量 APP_VERSION 或 "dev", "gitSha": GIT_SHA 或 "unknown", "builtAt": BUILT_AT 或 null}。在 scripts/smoke.py 中对四个服务各检查一次 /version。
4. 新建 services/d/migrate.py 与 services/m1/migrate.py：python -m services.d.migrate、python -m services.m1.migrate 分别执行本服务迁移（复用 services/platform.py 的 Database.migrate 与各自现有的数据库配置），重复执行无副作用。API 启动时已有的自动迁移保持不变。
5. 把 services/d/seed.py 改成分发入口：解析 --profile prod|demo（默认 demo），依次调用 services/d/identity/seed.py 的 seed_identity(conn, profile)（先放一个空函数，归 M3-A）和新文件 services/d/master_data_seed.py 的 seed_rooms(conn, profile)（把现有房间种子逻辑原样搬过去，归 M1-A）。现有调用方式（python -m services.d.seed）继续可用。
6. 前端：把 apps/web/src/modules/d/routes.ts 改为汇总 ./identity/routes.ts、./audit/routes.ts、./notifications/routes.ts（三个文件先导出空数组，写法沿用现有 routes.ts）与原有房间座位路由；确认根路由能正常加载。

允许修改：services/d/main.py、services/d/identity/、services/d/notifications/、services/d/audit/、services/d/seed.py、services/d/master_data_seed.py、services/platform.py、services/common.py、services/d/migrate.py、services/m1/migrate.py、scripts/smoke.py、apps/web/src/modules/d/、对应的测试文件。
不要改：compose、Nginx、Vite、.github/workflows（归 M1-B）；任何业务逻辑；任何已有迁移文件。
验收：bash scripts/check.sh 通过；四个服务的 /version 都返回 JSON；新增测试通过。
~~~

---

## M1A-2 D-02 空间与座位主数据扩展

- 时间：15:25–16:30，窗口 ③ 合并（排在 D-01 之后）
- 分支：`feat/d-D02-master-data-ext`　评审：M3 组 1 人 + M2-A（迁移）
- 依赖：脚手架（窗口 ①）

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

任务卡 M1A-2：扩展 D-02 房间与座位主数据（需求 D-02-01、D-02-02 的 R1/R4/R5、D-02-03 单个新增、D-02-04、D-02-05、D-02-06，见 docs/requirements/D-公共层.md）。代码在 services/d/master_data.py 一带，沿用现有 psycopg + SQL 迁移写法。D-02-02 的 R2/R3（停用前统计未来预约并由 M1 取消）依赖 X-08/X-09，今天不做。

请完成：
1. 迁移 services/d/migrations/004_master_data_ext.sql（编号已预留，勿改；不得修改 001、002）：
   - rooms 增加 code（唯一）、building、floor（-2～30）、room_type（STUDY_ROOM/CLASSROOM/LECTURE_HALL/OTHER）、capacity（1～500）、seat_reservable、room_reservable、facilities（text[]，取值 PROJECTOR/AIR_CONDITIONER/WHITEBOARD/MICROPHONE/COMPUTER）。
   - 旧数据回填：code = 'R-' || id 的前 8 位（保证唯一），building = '未登记'，floor = 1，room_type = 'STUDY_ROOM'，seat_reservable = true，room_reservable = false，capacity = 该房间座位数（至少 1）。
   - seats 增加 socket_type（NONE/FIXED/RAIL），按 has_socket 回填（true → FIXED，false → NONE）。保留 has_socket 列，写入时与 socket_type 同步（为生产回退兼容，今天不删列）。
2. 接口：创建、修改、查询支持新字段与校验（规则与错误码照抄需求，如 ROOM_CODE_TAKEN）；code 创建后不可修改；响应保留只读的 hasSocket；列表支持筛选 building、roomType、seatReservable、roomReservable、minCapacity、facility。
3. 可见范围按 D-02-05 表格：在现有 seat:reserve、room:manage、operations:read 规则上，增加 application:create（只看 roomReservable 且全校开放或本院系的启用房间）、repair:report（全部启用房间）、approval:venue 与 repair:dispatch（全部，含停用）。
4. 内部接口 GET /internal/v1/rooms 与 /internal/v1/rooms/{id} 改为用 services.platform.require_service_caller(request, "D", ("M1", "M2", "M3")) 校验，并返回新字段。
5. 房间种子：在 services/d/master_data_seed.py 中幂等创建 docs/requirements/00-需求说明与模板.md §6.5 的 6 个房间及座位（H3-101、H3-205、H2-301、LIB-4F、H6-110、H2-302，按表中院系、座位数、插座、整室申请、开放时间），重复执行不重复创建。
6. 前端：apps/web/src/modules/d/ 下现有房间、座位管理页增加新字段的表单项和列表列（identity/、audit/、notifications/ 子目录不要动）。
7. 更新 contracts/d-master-data.openapi.json 与 contracts/d-master-data.md 到 1.0.0。

测试（加到 services/d/tests/）：D-02-01-AC1、AC2、AC3，D-02-05-AC1、AC2、AC3，内部接口三种调用方令牌与错误令牌，迁移回填测试（先执行 001～003 并插入旧格式数据，再执行 004，断言回填结果）。变异：把可见范围中的院系判断去掉，D-02-05-AC2 必须失败。
允许修改：services/d/master_data.py、services/d/master_data_seed.py、services/d/dependencies.py（仅可见范围相关）、services/d/migrations/004_master_data_ext.sql、services/d/tests/、apps/web/src/modules/d/（三个子目录除外）、contracts/d-master-data.*。
不要改：services/d/identity|notifications|audit、M1 代码。
~~~

---

## M1A-3 M1 切换真实身份与规则补齐

- 时间：16:35–17:35，窗口 ④ 合并
- 分支：`feat/m1-real-identity`　评审：M3 组 1 人 + M2-A（迁移）
- 依赖：窗口 ③（D-01、D-02、D-03、D-04 已合并）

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

任务卡 M1A-3：M1 与 Web 公共层只使用真实 D-01，并补齐今天要求的 M1 规则（需求 M1-01、M1-02-R5、M1-03-R6、M1-08-R4、M1-09-R4、M1-12、D-02-02-R5）。开工前先 git pull，确认 D-01、D-02、D-03、D-04 已合并到 develop。

请完成：
1. 删除运行时开发替身：services/m1/temporary_dependencies/、services/m1/dependencies.py 中 M1_USE_DEV_DEPENDENCIES 相关分支，以及 D-02 自己的开发身份替身 services/d/development/ 与 D_USE_DEV_IDENTITY 分支。测试仍需要的假数据挪到 services/m1/tests/、services/d/tests/ 里，只在测试中使用。同步更新 services/m1/DEPENDENCIES.json、services/d/DEPENDENCIES.json、services/d/PROVIDES.json，保证 scripts/check-dependencies.py 与 scripts/test-dependencies.py 通过。
2. 删除 Web 公共层开发身份：apps/web/src/shared/auth/dev-identities.ts、VITE_USE_DEV_IDENTITY、登录页的身份选择、AppLayout 中的开发身份横幅、apps/web/src/shared/auth/DEPENDENCIES.json 中对应条目；真实登录、刷新恢复、退出、401 处理保留。
3. 通知与审计改成 D-03、D-04 的正式格式（docs/sprint/2026-12-11/00-总控.md §8）：
   - 通知：services/m1/scheduler.py 生成 {eventId, recipientId, category, title, body, link, sourceSystem: "M1", sourceRef}；category 映射 BEFORE_START → M1_REMINDER_BEFORE_START、CHECKIN_REMINDER → M1_REMINDER_CHECKIN、NO_SHOW → M1_NO_SHOW；标题与正文用 docs/requirements/D-公共层.md D-03-05 与 docs/requirements/M1-自习座位预约.md M1-09 的文案，不得包含签到码；link 为 /m1/reservations/<预约ID>；eventId 沿用现有生成规则。
   - 审计：dependencies.deliver 的审计改为 POST /internal/v1/audit-events，按 D-04 格式组织 actor 与 target；回执解析仍是 {eventId, status}。
4. M1-03-R6 每人未开始预约上限：settings 增加 max_upcoming_reservations（默认 3，范围 1～10），超过返回 409 RESERVATION_QUOTA_EXCEEDED。迁移 services/m1/migrations/005_quota_checkin_lock.sql（编号已预留）。
5. M1-08-R4 签到错误锁定：同一预约 10 分钟内错误 5 次后锁定 10 分钟，返回 429 CHECKIN_LOCKED（同一迁移文件建表）。
6. M1-02-R5 插座筛选：GET /api/v1/seats 增加 socket=ANY|ANY_SOCKET|FIXED|RAIL（用 D-02 返回的 socketType；旧参数 hasSocket=true 等同 ANY_SOCKET）；前端搜索页的电源下拉相应调整。
7. M1-12：PUT /api/v1/settings 改为需要 config:manage（原来是 room:manage），可修改 maxReservationHours、bookingHorizonDays、maxUpcomingReservations，越界 422 SETTING_OUT_OF_RANGE。
8. D-02-02-R5：在 services/d/master_data.py 的房间、座位新增、修改、停用、注销处，在同一事务中调用 services.d.audit 提供的记录函数（函数名以该包实际导出的为准），detail 记录变更字段的新旧值。
9. 更新 contracts/m1-public.*，把 services/m1/STATUS.md 重写为 ≤ 60 行（已完成需求、可用接口与页面、未完成与原因）。

测试：M1-03-AC5、M1-08-AC4、M1-02-AC2、调度器生成的通知与审计载荷格式；原有 M1 测试与变异检查全部保持通过。变异：把上限判断从 >= 改成 >，M1-03-AC5 必须失败。
允许修改：services/m1/、services/d/development/（删除）、services/d/dependencies.py、services/d/master_data.py（仅第 8 点）、services/d/DEPENDENCIES.json、services/d/PROVIDES.json、services/d/tests/、apps/web/src/modules/m1/、apps/web/src/shared/auth/、apps/web/src/shared/pages/LoginPage.vue、apps/web/src/shared/layouts/AppLayout.vue（只删开发身份横幅）、contracts/m1-public.*、scripts/test-business.py 中 M1 相关部分。
注意：AppLayout.vue 可能与 M3-B 加通知铃铛的改动冲突，遇到冲突停下来告诉我。
~~~
