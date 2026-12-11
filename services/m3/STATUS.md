# M3 工单服务（M3B-2）

## 运行与契约

- 用户通过公共登录进入 M3。服务逐请求向 D-01 验证 Bearer，按 repair:report / repair:dispatch / repair:work 执行报修、调度与维修；房间来自 D-02。
- 创建、列表、详情与通知使用北京时间工单编号 WO-YYYYMMDD-NNNN。并发创建在数据库事务中分配当日序号。工单 URL 与跨服务关联继续用工单 ID。
- 新增 NETWORK（网络与多媒体）；支持按编号、标题查询。已有工单在 Alembic 0002 回填编号，原有 M1 发件箱记录保留重试信息。
- M3 在工单事务内记录 M1 写回、D-03 通知与 D-04 审计。worker 取得 M1 有效回执后才确认开工或关闭。投递 D 使用 D_M3_TOKEN，重试沿用原事件 ID。
- [工单契约](../../contracts/m3-work-orders.md) · [D 目录及投递契约](../../contracts/m3-directory-dependencies.md) · [运行配置](README.md)

## 验收

| 范围 | 可复跑的证据 |
| --- | --- |
| 旧库升级、跨日与并发取号、幂等、分类和搜索 | tests/test_alignment_migration.py、tests/test_independent.py、tests/test_api.py |
| 通知和审计种类、收件人、回执与租约 | tests/test_d_events.py |
| 正式 D-01 种子和登录、M3 → M1 限制及恢复、按用户查 D-03，按工单查 D-04、重放去重 | tests/test_accounts_integration.py（隔离 PostgreSQL，真实 HTTP） |
| 对象权限、过早开工、回执校验的定向变异 | tests/mutation_check.py |

本轮在独立 PostgreSQL 16 与 SQLite 执行 M3 测试；GitHub CI 使用项目标准 PostgreSQL 18 环境。上线前由评审人与发布负责人核对目标版本和服务令牌配置。跨版本回退须使用适配迁移 0002 的版本，或由数据库负责人恢复验证过的备份。
