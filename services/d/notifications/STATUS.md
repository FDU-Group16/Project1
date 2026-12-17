# D-03 通知：状态与交接（2026-12-11）

## 已实现

| 需求 | 行为 | 入口 |
| --- | --- | --- |
| D-03-01 | 接收通知：服务令牌校验，`sourceSystem` 须与调用方一致，类别须在目录中，同一 eventId 去重（同内容 200、不同内容 409），收件人须存在且启用 | `POST /internal/v1/notifications`（router.py、store.py） |
| D-03-02 | 本人站内信列表、未读数、单条与全部已读；访问他人通知返回 404 | `GET /api/v1/notifications`、`GET …/unread-count`、`POST …/read-all`、`POST …/{id}/read`；前端顶栏铃铛与 `/notifications` 页面 |
| D-03-03 | 邮件投递：行锁领取加 2 分钟租约、首次失败后重试 5 次（1/5/15/60/240 分钟）仍失败则 FAILED、收件人无邮箱则 SKIPPED、已 SENT 不重发 | `python -m services.d.worker`（`--once` 处理一轮） |
| D-03-05 | 通知目录（含 CR-001 增补的 `M2_DEPT_APPROVED`） | catalog.py |
| D-01-09（公共） | `services.platform.require_service_caller()` | 与脚手架任务卡 M1A-1 第 2 项同一规格 |

## 契约、数据与配置

- 契约：`contracts/d-notifications.openapi.json` 1.0.0。
- 迁移：`services/d/migrations/006_notifications.sql`（notifications、notification_deliveries；不对 D-01 的表建外键）。
- 环境变量：调用方令牌 `D_M1_TOKEN`、`D_M2_TOKEN`、`D_M3_TOKEN`；邮件 `D_SMTP_HOST`、`D_SMTP_PORT`、`D_MAIL_FROM`，邮件内链接前缀 `D_PUBLIC_BASE_URL`（可选）；轮询间隔 `D_WORKER_INTERVAL_SECONDS`（默认 10）。

## 验证

- 同步脚手架后，在独立的 PostgreSQL 16.16 实例运行 `python -m unittest discover -s services/d/tests`，44 项全部通过，其中包括 14 项通知行为测试和 4 项公共服务令牌测试。
- 变异检查：完全去掉 eventId 去重、重复提交不比较内容、标记已读不校验收件人、重试上限加一，对应测试均失败；只去掉提前查重这一层时测试仍通过，因为数据库唯一约束与 `ON CONFLICT` 仍保证去重。
- 前端 typecheck 与生产构建通过；契约检查通过。
- 与 PR #18（`96827a2`）在独立 PostgreSQL 16.16 上联测：3 个 demo 账号通过正式登录和 `/auth/me` 取得实际用户 ID。有邮箱的账号收到站内信及 1 封 SMTP 邮件；停用账号返回 422 `RECIPIENT_INVALID`，无通知落库；无邮箱账号可读站内信，邮件渠道为 `SKIPPED`。邮件由本机测试 SMTP 接收器核验。
- D-03-01-AC1、D-03-03-AC1/AC2 已用 Mailpit v1.34.1 和隔离 PostgreSQL 16.16 验收。同一事件提交三次，站内信一条，两次独立启动 worker 后仍只收到一封邮件。已从 Mailpit HTTP API 核对收件人、主题、正文和链接。
- 停止测试专用的 Mailpit 后，首次投递保持 `PENDING`，记录第 1 次尝试并安排一分钟后重试。在相同端口恢复 Mailpit，以可控时钟验证到期前未发送、到期后只收到一封，最终状态为 `SENT`、尝试 2 次。临时跳过 SMTP 发送时，实收封数断言如期失败。
- 默认 `bash scripts/check.sh` 使用 Docker 运行该验收。使用外部隔离测试库时，设置 `TEST_D_DATABASE_URL` 和 `TEST_MAILPIT_BINARY`（v1.34.1 可执行文件路径）或 `TEST_MAILPIT_DOCKER=1`，再执行 `python -m unittest -v services.d.tests.test_notifications`。

## 依赖与待办

- D-03 使用 D-01 的 users 表（`id`、`email`、`status`）。存在 `003_identity.sql` 时，通知回归从正式种子创建的测试账号读取实际 ID；合入前的分支仍可用临时表回归。
- 脚手架已在 `services/d/main.py` 挂载通知路由，D 应用的 OpenAPI 包含内部接收接口和 4 个站内信接口。
- [staging 部署记录](https://github.com/FDU-Group16/Project1/actions/runs/48748402846/job/149858874264)确认 `04cefd9` 上的 Mailpit 正在运行。该版本的 staging Compose 尚缺独立 `d-worker`，待 M1-B 接入后验证从站内通知到 staging 邮箱的投递。
- 未做：D-03-04 投递管理页（P1）、D-03-06 通知偏好（P2）。
