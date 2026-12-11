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

## 依赖与待办

- D-03 使用 D-01 的 users 表（`id`、`email`、`status`）。存在 `003_identity.sql` 时，通知回归从正式种子创建的测试账号读取实际 ID；合入前的分支仍可用临时表回归。
- 脚手架已在 `services/d/main.py` 挂载通知路由，D 应用的 OpenAPI 包含内部接收接口和 4 个站内信接口。
- 部署需要 d-worker 进程与 Mailpit（任务卡 M1B-2）。
- 未做：D-03-04 投递管理页（P1）、D-03-06 通知偏好（P2）。
