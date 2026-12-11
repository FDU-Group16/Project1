# M1 模块状态与交接

2026-12-11 PR #13 集成（M1-08、M1-09、E-05）：从团队 `origin` 获取 `develop@75b8750`，在 `m1@fb3a154` 上保留签到修复、调度器监控及最新发布配置。本机隔离 PostgreSQL 18.7 已通过 `BUSINESS_TEST_EXTERNAL=1 bash scripts/check.sh`、M1 四个迁移的重放、19 项发布脚本回归及 6 项 M1/M3 变异检查。Docker 镜像构建与实际部署由 CI 和发布流程验证。

2026-12-11 M1A-1（E-01、NFR-07）：新增 [M1 迁移入口](migrate.py)，运行 `python -m services.m1.migrate` 即可应用本服务的 SQL。独立 PostgreSQL 18.7 空 schema 重放了 3 个迁移，重复执行时迁移记录和时间保持一致。进程级 `GET /version` 已通过 HTTP 检查。业务契约版本沿用现行记录，部署待 M1-B 完成。参见 [M1A-1 公共层交接](../d/STATUS.md#2026-12-11-m1a-1-并行开发脚手架e-01nfr-07)。

2026-12-11 本地开发入口使用 Web 80，可通过 `--web-port N` 覆盖。已检查端口参数的范围和 Python 语法；本轮未启动带数据库种子的 M1 演示。[开发启动器](temporary_dependencies/run_demo.py) · [公共 Web 验证](../../apps/web/STATUS.md)

2026-10-29：新增独立调度服务的 Compose 配置、`004_scheduler_workers.sql` 心跳迁移、受管理权限保护的 `GET /api/v1/scheduler` 聚合监测与本实例 `--healthcheck`；周期连续失败退出供监督重启，投递失败保留重试并显示积压。独立 PostgreSQL 16.2 与子进程已验证无 HTTP 自动处理、双实例、重启去重、强制结束后过期、缺迁移/失败退出及发布健康门槛；完整检查与最终数量见[本轮任务](tasks/2026-10-29-scheduler-monitoring.md)。部署操作见[指南](deployment/README.md)，契约 [v0.1.0-proposed](../../contracts/m1-scheduler.md) 待受影响维护者评审。当前是本地 m1 开发，未合入 develop/发布；Docker/PostgreSQL18、真实 D-01/03/04 和告警渠道未验证。

2026-10-28 修复：M1-01/M1-05 的 D HTTP 消费端现在将截断响应、异常状态行等协议错误映射为 `503 DEPENDENCY_UNAVAILABLE`；保留鉴权/房间不存在语义和禁止重定向。新增真实回环 HTTP / 公开 API 回归，M1 8 项与 D 身份 4 项适配器测试通过。本轮为 m1 分支修复，无新增接口/迁移/部署；统一检查在 PostgreSQL 测试阶段因缺少 Docker 停止，完整数据库回归未完成。范围、失败先验和验证见[本轮任务](tasks/2026-10-28-http-checkin-fixes.md)，远端 CI 结果以修复提交对应的运行记录为准。

更新时间：2026-10-27。M1-01～08 实现 `m1@0b37222` 已按用户授权快进集成至本地 `develop`，不代表真实外部依赖或部署验收；[本次集成与推送记录](../../docs/tasks/2026-10-27-m1-develop-integration.md)。原主任务：[按需求完成M1与D-02](tasks/2026-10-22-completion.md)；详细验证：[后端验收记录](tasks/2026-10-22-backend-verification.md)。

## 已实现

| 需求 | 行为与源码 | 可用入口 |
| --- | --- | --- |
| M1-01 | 可信身份 HTTP 消费适配、显式开发替身、院系与资源权限；`dependencies.py`、`core.py` | 所有公开接口使用Bearer身份；搜索和直接预约均检查院系；D-01 身份提供方仍未实现 |
| M1-02 | 开放时段/插座/可用性/个人预约/来源阻断筛选；`search.py` | `GET /api/v1/seats` |
| M1-03 | 整点预约、4小时可配置、7天窗口、事务锁、幂等、取消；`reservations.py` | settings；create；cancel |
| M1-04 | 房间每日HMAC编码、本人限定签到；`checkin.py` | check-in-code；check-in |
| M1-05 | 持久化调度、提醒、违约释放、通知/审计发件箱重试、过期提醒SUPPRESSED；`scheduler.py` | `python -m services.m1.scheduler [--once]` |
| M1-06 | 本人当前/历史/详情/违约、再次预约重新校验；`history.py` | reservations；detail；rebook；breaches |
| M1-07 | 受控房间/座位事实统计与预约小时数；`operations.py` | `GET /api/v1/operations` |
| M1-08、X-01～03提供方 | M1/M2/M3来源、版本与墓碑、来源并集；`blocks.py` | `PUT /internal/v1/room-blocks/m2/{sourceId}`、m3；room provenance |

M2有效占用与已有个人预约冲突返回409；M3下架保留已有预约并拒绝新增。以上为用户同意的首版实施规则，团队评审仍待完成。M2/M3消费端未在本任务中实现或修改。

## 契约、持久化与入口

- [公开接口](../../contracts/m1-public.md) / [OpenAPI](../../contracts/m1-public.openapi.json)：v0.1.0-proposed，已实现消费方业务；真实D-01/D-03/D-04未联调。
- [写回契约](../../contracts/m1-room-blocks.openapi.json)：v0.2.0-proposed，保留v0.1请求/响应形状，明确冲突策略和独立服务身份；M1提供方已实现，真实M2/M3业务集成未验证。
- [D-02契约](../../contracts/d-master-data.md)：v0.1.0（proposed），调用真实HTTP适配；数据库只访问M1 schema。迁移：[001](migrations/001_reservations.sql)、[002](migrations/002_outbox_receipts.sql)、[003](migrations/003_suppressed_reminders.sql)，与幂等配置初值一起可重放，无手工业务改库。
- 独立 ASGI：`services.m1.main:app`；`GET /healthz`保留骨架响应，仅证明HTTP可响应。配置、启动、调度和测试说明见[README](README.md)。

## 验证与发布证据

- 编译、静态契约和diff检查通过。最终新建Docker PostgreSQL的 `scripts/test-business.py` 通过：D14项、M1 30项（25项真实数据库行为及5项无数据库适配边界，M1耗时16.104秒），含锁等待跨越签到截止、严格主数据校验、禁止重定向和过期提醒抑制，详见[验收记录](tasks/2026-10-22-backend-verification.md)。
- 该证据使用真实M1数据库与业务代码，测试替换D主数据响应并显式启用合成身份/模拟投递。不得据此宣称真实身份验证、D通知送达或M2/M3业务链路已通过。
- 同轮新建空库重放以及真实D-02↔M1 HTTP测试通过：CRUD、院系/本人范围、幂等、并发预约、多来源写回、schema权限隔离和提供方停止后的503。根 `bash scripts/check.sh` 已通过上述业务测试、两项关键行为变异检查、Vue 类型检查和构建；生产构建访客/只读预览浏览器回归也已通过。开发身份下的实际浏览器业务验收已通过：插座搜索→预约→取消→再次预约→取消；切换EE身份读取CS预约详情返回404并清空旧数据；学生访问D管理页由守卫转403；实际运营统计、M1来源及每日签到码显示正常，JavaScript错误0。运行[Playwright脚本](../../apps/web/tests/business.browser.cjs)时设置 `WEB_BUSINESS_TEST=1`，目标 `http://127.0.0.1:5173`，连接真实API和PostgreSQL并显式使用开发身份；详见[主任务](tasks/2026-10-22-completion.md)。这不构成真实D-01/03/04联调或部署证据。
- PR/提交、人工评审、部署环境、发布tag及远端迁移证据：待主任务登记或未验证。本机工作区修改不会自动同步到其他分支或环境。

## 依赖与待办

- 可查询的依赖登记见 [DEPENDENCIES.json](DEPENDENCIES.json)，包含 `M1-D-IDENTITY`、`M1-D-DELIVERY`。提供方可运行 `python3 scripts/check-dependencies.py --consumer M1` 定位负责组、临时路径和下一步；真实联调仍未验证，流程见[交接指南](../../docs/temporary-dependency-handoff.md)。
- D-01身份、D-03通知、D-04审计仍未实现/真实集成。消费请求为提案；完整[TEMPORARY-DEPENDENCY清单](temporary_dependencies/README.md)记录精确路径、配置、激活方式、责任组、替换触发、检查与保留代码。
- 正常模式仅使用真实HTTP，缺少配置/依赖失败返回503。开发双开关显式标注；SIMULATED和ACCEPTED不表示DELIVERED。
- Scheduler需要独立受监督进程；健康检查不证明调度器存活。实时通知中心/送达查询属D-03后续范围。
- 需由M1与M2/M3实际业务应用验证写回/恢复与来源，及D所属组完成人工契约/权限/迁移评审。Web端状态与验收见[前端状态](../../apps/web/src/modules/m1/STATUS.md)。

## 最近交接

- 2026-10-27：为 M1-01/M1-05 临时依赖增加结构化登记、提供方反查及 CI 一致性检查，支持按提供版本记录验收和清理；未修改业务或宣称真实依赖已就绪。工程范围与验证见[依赖交接任务](../../docs/tasks/2026-10-27-dependency-handoff.md)。
- 2026-10-27：补齐 M1-01/M1-05 临时依赖与真实消费接口假设注释，明确 M2/M3 对应分工、可协调修改/替换范围及应保留业务，统一演示启动器依赖 ID；未改业务逻辑、契约、schema 或启用配置。范围与本轮验证见[注释优化任务](tasks/2026-10-27-temporary-interface-comments.md)。
- 2026-10-27：集成已有 M1-01～08 / D-02 提交及公共启动文档，业务接口与 schema 未新增修改；本轮验证、推送和后续提供方联调边界见[集成记录](../../docs/tasks/2026-10-27-m1-develop-integration.md)。
- 2026-10-22：完成M1-01～08后端、版本化契约、PostgreSQL行为测试及临时依赖清单；见[后端验收](tasks/2026-10-22-backend-verification.md)。按需求提交和综合验收由主任务继续记录。
- 2026-10-22：初始骨架健康检查与拟议写回契约，已由本次实现状态取代；历史部署不代表新业务已发布。
