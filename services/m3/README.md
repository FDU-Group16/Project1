# M3 物业报修工单

M3 处理报修、派单与改派、维修、验收与返工、评价、超时升级和跨服务写回。身份和维修权限来自 D-01，报修房间来自 D-02。接口详见 [工单契约](../../contracts/m3-work-orders.md) 和 [身份与目录契约](../../contracts/m3-directory-dependencies.md)。

## 本地启动

启动 D 和 M1，配置开发用 PostgreSQL 的 `M3_DATABASE_URL`、M1 写回凭据 `M3_M1_TOKEN` 及 D 投递凭据 `D_M3_TOKEN`，运行：

```bash
bash services/m3/run-dev.sh
```

脚本在 `127.0.0.1:3103` 启动 M3。D 和 M1 默认使用 3104、3101 端口，可分别通过 `D_BASE_URL`、`M3_M1_BASE_URL` 指定。打开 Web 的共享登录页，使用 D-01 的学生、调度员和维修员账号依次验证报修、派单、开工、完工和验收。D 的演示账号由 `python -m services.d.seed --profile demo` 配置。

## 状态、权限和计时

`SUBMITTED → ASSIGNED → BLOCK_PENDING → IN_PROGRESS → PENDING_ACCEPTANCE → RELEASE_PENDING → CLOSED`。M1 ACTIVE/RELEASED 回执分别完成两个等待状态。完工待验收保留下架；拒绝验收回到维修中，重新计时，仍保留原下架来源。创建或派单状态可取消，开始维修后不可取消绕过验收。

原报修人验收；管理员代验必须说明理由。历次实际维修参与者均不能验收，即使后来被改派或获得管理员角色。管理员可在待派单、已派单、维修中派单；重派不重置 SLA，旧维修员即时撤权。只有原报修人能在关闭后进行一次 1～5 星评价。

创建后 24 小时未派单、首次派单后 48 小时未完工（含等待下架回执）升级；`now >= dueAt` 为边界，每阶段一次。返工开始新 48 小时阶段；待验收不自动关闭或通过。升级仅进入 M3 持久历史和管理员待办，未接入 D 通知，不能当作消息送达证据。

## 配置与持久化

| 环境变量 | 默认值及用途 |
| --- | --- |
| `M3_MODE` | `production`；开发必须显式 `development` |
| `M3_IDENTITY_BASE_URL` | 默认使用 `D_BASE_URL`；D-01 身份与维修人员目录 HTTP 基址 |
| `D_BASE_URL` | 无默认；D-02 公开房间 HTTP 基址，携带当前用户 Bearer |
| `M3_DIRECTORY_TIMEOUT_SECONDS` | `2`；目录请求超时 |
| `M3_DATABASE_URL` | 无默认；SQLite 仅开发/测试，正式使用 `postgresql+psycopg://...` |
| `M3_M1_BASE_URL` / `M3_M1_TOKEN` | 无默认；真实 M1 地址与服务凭据从安全环境注入 |
| `D_M3_TOKEN` | 内部用户目录、通知和审计的服务凭据 |
| `M3_WORKER_ENABLED` | `true`，仅业务目录已显式启用时生效 |
| `M3_WORKER_INTERVAL_SECONDS` | `1` |
| `M3_ASSIGNMENT_SLA_HOURS` / `M3_REPAIR_SLA_HOURS` | `24` / `48` |
| `M3_M1_TIMEOUT_SECONDS` | `3` |

`python -m services.m3.migrate` 根据 `M3_DATABASE_URL` 调用 Alembic 从空库升级到最新版本。业务装配执行同一幂等迁移器；正式启动脚本在服务前显式迁移，失败阻止启动，不能用手工建表代替。PostgreSQL 使用独立 `m3` schema（含 Alembic 版本表），必须使用 M3 独立数据库账号。迁移没有破坏性 downgrade；正式发布需备份及兼容性评审。正式数据库与开发数据库分离；工单私有依赖来源标记会阻止生产启动处理开发或未标注旧工单，不自动改标签或删除原数据。

数据库事务以 M3 专用 guard 行串行化写入；SQLite 使用 `BEGIN IMMEDIATE`。这是课程规模下以写吞吐换取简洁一致性的取舍；列表和 SLA 扫描仍遍历本模块工单。规模扩大时可将状态/版本与调度列规范化，按工单行锁、独立幂等约束和 outbox `SKIP LOCKED` 领取，再加入分页与索引化 SLA 查询；不能只删除 guard 而保留现有读改写过程。

## M1 写回与失败恢复

客户端严格遵循 `m1-room-blocks.openapi.json@0.2.0-proposed`：稳定工单来源、ACTIVE revision 1、RELEASED revision 2；重试保持完整原请求和关联 ID。`M3_M1_TOKEN` 与提供方 `M1_M3_TOKEN` 配对，必须与 M2 凭据区分。客户端拒绝重定向，不把令牌转发给重定向目标；校验全部回执字段、版本类型、状态、来源、房间、UTC 时段及 `appliedAt`，限制回执大小。

网络异常及 502/503/504 最多自动尝试 5 次，间隔 1/5/30/120 秒。401/403/404/409/422、其他非 200 或损坏回执停止；工单保留等待状态。管理员仅能对暂时错误预算耗尽执行 `retry-sync`，开启新的有界尝试批次并记入历史，原请求不变。永久错误需相关模块核对来源/身份/房间和已经应用的状态，不能靠改库、伪造回执或随意增加版本绕过。

worker 在发送前持久化尝试次数与租约；崩溃、重启和多 worker 仍受预算约束。ACK 提交重新读取当前工单，保留同时发生的 SLA 历史；丢失租约的旧 worker 不能确认新租约。网络已成功但本地提交失败时，租约到期重放同一幂等请求。

## 反向代理与正式接入

浏览器只通过同源 `/api/m3/` 访问 M3：本地由 Vite 代理到 `127.0.0.1:3103`，部署由 Nginx 代理到内部 `m3-api:3103`。路径前缀必须保留，并转发用户原本的 `Authorization`；代理不能替浏览器注入管理员身份。M1 的服务 Bearer 仅保存在后端安全环境，不进入 Vue 配置、响应、日志或浏览器存储。本模块不使用 `X-Forwarded-*` 决定业务身份/权限，不能通过代理头授予角色。若部署启用 Uvicorn 代理头信任，应仅信任已知入口代理，不能把任意来源头作为可信客户端证据。

每个业务请求通过 D-01 鉴权，D-02 以用户身份返回可见房间。`/api/m3/v1/context` 仅返回运行模式。生产装配要求配置 PostgreSQL、D 与 M1 的 HTTP 地址和服务凭据；已有工单的身份来源校验在启动时执行。

## 验证与替身替换

```bash
.venv/bin/python -m pytest services/m3/tests -q
bash scripts/check.sh
```

核心 API 测试可原样在专用 PostgreSQL 测试库再次执行：安全环境提供 `M3_TEST_DATABASE_URL`，显式设置 `M3_TEST_ALLOW_RESET=1`、`M3_REQUIRE_POSTGRES=1`。额外设置 `M3_REQUIRE_SCHEMA_OWNER=1` 会强制验证账号只拥有预建 `m3` schema、没有数据库级 CREATE 权限，并确认重复迁移不会再次请求创建 schema。测试会清理该库的 M3 测试业务数据，绝不能指向生产或共享集成库。未提供 URL 时本地测试使用 SQLite；通过 SQLite 不是 PostgreSQL 验证。

正式账号与实际 D/M1/M3 的 HTTP 联测、通知和审计验收见 `tests/test_accounts_integration.py`。`tests/integration_real_providers.py` 独立验证 M1 写回与 D-02 房间范围，使用测试目录内的 HTTP 身份夹具。依赖登记见 [清单](docs/dependencies.md)。

正式账号浏览器验收使用同一组 `TEST_*_DATABASE_URL` 与 `M3_TEST_ALLOW_RESET=1`。安装已有的 Web 依赖、Chrome 和 Playwright 后，运行 `.venv/bin/python services/m3/tests/browser_real_providers.py`（可通过 `NODE_PATH` 指定 Playwright）。脚本启动真实 D、M1、M3 和 Vite，使用 D-01 的演示账号验证报修、派单、维修、返工、验收、评价及退出后的访问限制。公共 Web 的独立测试仍在 `apps/web/tests/`。
