# M1 模块状态

## 2026-12-17 M1-08、09 提前签到

- [CR-003](../../docs/requirements/CR-003-M1提前签到.md) 与 [M1 v1.1.0 兼容说明](../../contracts/m1-public.md)待评审。[checkin.py](checkin.py) 将预约输码与按房间查找、确认的时间范围扩展到开始前 15 分钟至开始后 15 分钟，含起点、排除截止点。沿用迁移 005。
- 本地 `bash scripts/check.sh` 通过，含 M1 63 项。临时 PostgreSQL 验证提前签到、并发重试、提醒抑制及截止拒绝。分别将手输和扫码改为排除开放时刻，两次均触发测试失败，恢复后通过。
- 本地分支 `codex/m1-early-checkin` 待评审与部署。集成环境下一步用 D-01 真实会话复核两个入口。

## 2026-12-14 M1-02、07–10、14

- [需求规格说明书](../../docs/requirements/M1-需求规格说明书.md)与[任务及验证记录](tasks/2026-12-14-m1-completion.md)。工作树基于 `5ecce861`，未合并、未发布，沿用 005 迁移。
- [搜索](search.py)按楼宇、房间和电源筛选，返回本人冲突摘要。[签到](checkin.py)提供 `GET/POST /api/v1/check-in`，与手输共用截止时间和失败次数。
- [历史](history.py)提供 `GET /api/v1/breaches/summary` 和个人详情免责说明。[调度器](scheduler.py)按开始时维修状态免责，普通违约 30 天内第 3 次提醒。[写回](blocks.py)按工单与预约发送一次维修通知。
- 本地全量检查通过，追加测试后 M1 62 项通过。四项变异均被检出。真实 D 站内信和审计重放不重复。M3-M1-DEV 仍待真实目录联调，迟到的维修事件处理与手输错误码见 [CR-002](../../docs/requirements/CR-002-M1签到与维修免责.md)。

## 2026-12-11 M1A-3

- M1-01 和 D-02 权限：M1 与 Web 使用真实 D-01 会话。搜索只接收授权房间中的可预约座位。
- M1-02-R5：`GET /api/v1/seats` 按 `socket` 筛选，兼容旧 `hasSocket`。D-02 的插座类型直接映射到约座搜索。
- M1-03-R6：预约和再次预约共享未开始预约上限。用户锁内校验，保留幂等重放。达到上限返回 409。
- M1-08-R4：本人预约十分钟内五次输错后锁定十分钟，第六次返回 429。签到仍受开始后十五分钟窗口约束。
- M1-12：`GET/PUT /api/v1/settings` 提供时长、提前天数、未开始数设置。写入需要 `config:manage` 并记录新旧值。
- M1-09-R4：向 D-03、D-04 提交正式通知和审计格式，保持发件箱事件 ID。接收回执、重试和完成状态可从调度器查询。
- D-02-02-R5 实施与证据见 [D 状态](../d/STATUS.md)。M1 数据库新增 [005 迁移](migrations/005_quota_checkin_lock.sql)。

## 入口

- 座位、预约创建及详情、取消、签到、再预约、本人违约、运营与设置见 [M1 公共 API v1.1.0（待评审）](../../contracts/m1-public.md)。
- Web 入口为 `/m1`、`/m1/reservations`、`/m1/settings` 与运营页面。详见 [Web 模块](../../apps/web/src/modules/m1/STATUS.md)。
- M2/M3 通过 [房间阻断 API](../../contracts/m1-room-blocks.openapi.json) 写回。独立调度器及健康接口见 [调度器契约](../../contracts/m1-scheduler.md)。

## 验收与交接

- 变异检查将预约数的 `>=` 改为 `>`，M1-03-AC5 失败，恢复后通过。
- 使用隔离 PostgreSQL 与真实 HTTP 检查 D-01、D-02、D-03、D-04。Chromium 验证 Web 真实会话和设置入口。命令及证据见 [任务记录](tasks/2026-12-11-m1a3.md) 和 [依赖记录](DEPENDENCIES.json)。
- 待 M3 和 M2-A 评审。开发站和正式站的部署版本、迁移执行与邮件送达待发布验收。
- 代签到、X-08 停用联动、统一配置页由各自任务跟踪。
