# M1 搜索、签到与违约处理

用户于 2026-12-14 确认以下六项及 M1 需求文档。范围为 services/m1、apps/web/src/modules/m1、contracts/m1-public.*、需求与评审入口。使用 D-01 会话、D-02 房间、D-03 通知、D-04 审计和现有 M3 事件。无需新增服务、运行时依赖、迁移或手工改库。

- M1-02 验收楼宇、房间、插座和冲突提示，仅本人看到自己的冲突摘要。
- M1-07/08 验收房管大屏、北京时间换日与每分钟刷新、学生扫码确认及手输同一权限/时窗/锁定。码只在 URL 片段传递，避免写入访问日志。
- M1-09/10/14 验收近 30 天汇总、第三次提醒、按开场时 M3 限制免责和按工单通知，含并发、重试与补跑。房间停用联动 X-08、代签到不在本次范围。
- 以真实 PostgreSQL、浏览器、变异检查和 bash scripts/check.sh 验证。契约需 M1-A 与受影响组复核。

## 同步记录

2026-12-14 15:45（北京时间）为核验 M1 对 D 及 M3 的依赖，从 codex/skip-docs-deploy（83c2331）刷新 origin/develop 至 5ecce861a53874e2e9baefd2e1ef170147c77ab5。原目录 docs/staging-demo-roles.md 有未跟踪同名文件，保留原 HEAD，在独立 codex/m1-completion 工作树按上述 SHA 开发。未合并或发布。

## 需求与实现

[需求规格说明书](../../../docs/requirements/M1-需求规格说明书.md)第 1.3 节逐项对应附件 1。原始编号与验收场景保留在[详细规则](../../../docs/requirements/M1-自习座位预约.md)。本轮更新[追踪矩阵](../../../docs/requirements/traceability.md)时，仅纳入脚本识别的 M1 条目及其汇总差额，避免改写其他组的结果。矩阵按测试引用判定状态，不能据此推断全部场景通过。

| 范围 | 实现与入口 | 验证位置 |
| --- | --- | --- |
| M1-02 | [search.py](../search.py)、[主数据适配器](../masterdata.py)和 [Web 查座](../../../apps/web/src/modules/m1/pages/SeatSearchPage.vue)。以 D-02 房间列表填充筛选项，M1 再按本人权限与占用过滤 | [PostgreSQL 搜索用例](../tests/test_search_completion.py)、[360 px 浏览器用例](../../../apps/web/src/modules/m1/tests/search-completion.browser.cjs) |
| M1-07/08 | 房间管理进入「现场签到编码与状态来源」→「打开签到大屏」。[大屏](../../../apps/web/src/modules/m1/pages/CheckinScreenPage.vue)本地生成二维码，清除片段后进入[确认页](../../../apps/web/src/modules/m1/pages/ScanCheckInPage.vue)。[服务端](../checkin.py)按用户、房间、时间匹配并在锁内复查 | [签到与历史](../tests/test_behavior.py)、[浏览器签到](../../../apps/web/src/modules/m1/tests/attendance.browser.cjs) |
| M1-09/10 | [调度](../scheduler.py)、[个人记录](../history.py)按发生时间统计。第 3 次提醒，30 天内不重复。未签到汇总包含免责，个人违约统计排除免责 | [到期、滚动窗口与并发](../tests/test_fairness.py)、[违约页面](../../../apps/web/src/modules/m1/pages/BreachesPage.vue) |
| M1-14-R1/R2 | [写回](../blocks.py)和[通知](../events.py)按工单与预约去重。以开始时已接收的每张工单最新版本判断。恢复后补算仍保留免责事实，个人详情、来源及审计可核对 | [多工单、解除边界、补算和重放](../tests/test_fairness.py) |

## 2026-12-14 本地验证

- 两次 `BUSINESS_TEST_EXTERNAL=0 bash scripts/check.sh` 均通过。后一次包含 M1 61 项、D 74 项、M2 92 项和 M3 93 项，含本地 PostgreSQL 18、Mailpit、真实 HTTP 集成、契约、变异、Vue 类型和构建。Starlette 发出 TestClient 依赖弃用警告，未改公共依赖。
- 随后补充了历史预约复用与当前列表互斥测试、验收编号和免责缺字段断言。最终隔离库执行 `python -m unittest discover -s services/m1/tests -v`，62 项全部通过。使用与 `scripts/test-business.py` 相同的一次性 PostgreSQL 配置。仅测试可控制 M1 时钟与外部响应。
- 另在临时副本分别把扫码截止条件改为含截止时刻、跳过维修免责、提醒阈值改为 4、占用结束时间改为含端点。M1-08-AC2、M1-14-AC1、M1-10-AC3、M1-02-AC1 分别失败，恢复后通过。
- 构建 Web 后在具备 Playwright 的环境运行 `node apps/web/src/modules/m1/tests/attendance.browser.cjs`（Chrome）、同目录的 `search-completion.browser.cjs` 与 `http-seat-search.browser.cjs`（WebKit）。真实路由与组件、合成 HTTP 响应。覆盖学生访问大屏被拒、北京时间跨日隐藏旧码、60 秒刷新、360 px 登录后扫码确认、手输格式、免责详情、汇总失败重试与空态、楼宇筛选、冲突、相邻时段及预约重试键。独立使用 macOS CIDetector 解码 70、106、107、170、271 字节的合成链接，全部与原文一致。链接超过 271 字节时保留手输。
- 单独用 M1 TestClient、可控时钟和真实 D HTTP 进程验证楼宇与院系筛选、本人冲突、候选查询和确认。通过写回 API 输入 M3 维修及重放，解除后再结算。D-03 收到 6 条站内信（1 条维修、1 条免责结果、3 条普通未签到、1 条违约提醒），D-04 收到 13 条审计。重放全部 19 个事件后数量和内容未变，站内信及审计无签到码。此项未使用真实 M3 工作进程。全量检查另有 M3 → M1 → D-02 的 HTTP 写回测试，M3 目录仍有隔离夹具。

## 对其他模块的影响与下一步

[M1 公开契约 v1.1.0](../../../contracts/m1-public.md)待评审。手输签到原有 409 细分为窗口未开和已结束，扫码链接使用网址片段。见 [CR-002](../../../docs/requirements/CR-002-M1签到与维修免责.md)。M1-A 和 M3 复核码的传递方式、维修写回迟到时的处理、D-03 通知和 D-04 审计。房间阻断契约 0.2.0 的请求、响应和调用方要求不变，登记的提供方提交仍指已集成版本。

`python3 scripts/check-dependencies.py --provider M1-ROOM-BLOCKS` 返回零错误，M3-M1-DEV 仍为 integrating。M3 组后续需在真实目录与完整工单流程中核对站内信和免责。保留其他组登记。未验证实体手机拍摄、外部邮箱收到本轮邮件或上线环境。没有推送、发布、迁移或生产变更。

## AI 使用说明

任务来自 2026-12-14 的 M1 补齐与需求文档确认。Codex 负责接口与代码、真实数据库及浏览器检查、需求映射和文件整理。人工评审尚未进行，未记录评审结论或 PR 编号。
