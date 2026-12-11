# D 模块状态与交接

## 2026-12-11 共享 staging 的受邀测试选角

- D-01-01、D-01-03。共享 staging 的 D 在原库和原账号上运行，保留正式密码登录及业务权限。独立挂载的 [ASGI 包装模块](../../docker/staging-picker/staging_picker.py) 提供 `POST /test/activate` 和 `POST /test/session`。常规 `services.d.main:app`、正式镜像和 [D-01 v1.0.0](../../contracts/d-identity.openapi.json) 未添加这两个入口。
- 部署人员通过 SSH 在 staging D 容器内运行 `python -m staging_picker invite`，将一次性值通过私密渠道交付。邀请有效 10 分钟。浏览器在配置的唯一可信来源消费邀请后取得仅用于 `/test` 的 HttpOnly、SameSite=Strict 授权 cookie，最长 2 小时。公网来源须为 HTTPS。HTTP 仅开放给配置的回环地址。正常 D 登录取得的演示 `sysadmin` 令牌，具备 `user:manage` 和 `role:manage` 两项有效权限时，也可在首次选角时建立授权。普通角色、初始 `admin`、选角签发的管理员令牌均无法自行建立授权。
- 选角仅接受 [种子清单](identity/seed.py) 中的 14 个账号。权限实时取自共享 D 库。新角色会话、前一测试会话撤销和 D-04 事件在同一事务提交。鉴权失败保留当前会话。邀请和授权使用分域随机凭证，库中仅存摘要，均无法用于正式 D Bearer 鉴权。`d.staging_picker_grants` 仅由 staging 包装模块建立。授权与选择事件使用 `d.staging_picker.*`，排除明文邀请、cookie 和令牌。
- 本机对临时 PostgreSQL 使用真实 D 登录和审计，7 项回归全部通过，覆盖邀请重放、越权、过期和跨来源拒绝，14 个角色账号、并发切换、失败回滚和正常 D 的共享读取。[回归用例](../../docker/staging-picker/test_picker.py) · [部署交接](../../docs/tasks/2026-12-11-dev-accounts-offline-production.md)。命令为 `.venv/bin/python -m unittest discover -s docker/staging-picker -p test_picker.py -v`。共享 staging 的线上验收另行登记。

## 2026-12-11 M1A-3 D-02 同事务审计

- D-02-02-R5 与 D-04-02 已实现。房间和座位登记、修改、停用、启用、注销均调用 D-04 的 `record(conn, event)`，在同一事务保存变更值。房间级联注销逐座记录。入口与响应继续使用 [D-02 v1.0.0](../../contracts/d-master-data.openapi.json)。
- D-02 身份走 D-01 v1.0.0，旧开发身份已移除。真实 HTTP、审计内容及审计失败回滚通过隔离 PostgreSQL 验证。状态与部署边界见 [M1A-3](../m1/tasks/2026-12-11-m1a3.md)。

## 2026-12-11 M3A-1 正式身份（待跨组评审）

- D-01 的登录、会话、用户与角色管理、维修员目录、内部用户目录以及 prod/demo 种子已实现。接口与权限见 [OpenAPI 1.0.0](../../contracts/d-identity.openapi.json)。历史临时账号由正式用户表接替。
- 在本机 PostgreSQL 16.2 上，迁移重复执行通过，D-01 专项 18 项及 13 个子用例通过；含既有 D 用例共 36 项及 18 个子用例通过（排除旧临时账号专用测试）。迭代次数、独立盐和失败计数三个定向变异均使对应测试失败，恢复后通过。四个演示角色经真实本地 HTTP 登录、鉴权和注销通过。
- PR #18 的 M3 依赖清单已移除退役账号包标记，保留待验收状态。提交 `42a5d4c` 在本机隔离 PostgreSQL 16.2 通过 `BUSINESS_TEST_EXTERNAL=1 bash scripts/check.sh`，包括正式 D-01 → M1/M3 的密码登录、完整工单、退出失效，及 staging 初始化边界检查。同步 D-02 后，账号测试清理时保留共享院系目录。已用正式账号在 D-02 新房间验证登录、角色权限及完整工单。测试站部署与 PostgreSQL 18 合并检查单独验收。
- M3-B 在 PostgreSQL 16.16 将此分支 `96827a2` 与通知测试修复 `27a8bf6` 联测，报告 D-01/D-03 共 32/32、D-03 单独 14/14 通过。启用用户收到一封邮件，停用用户返回 422，无邮箱用户的邮件渠道为 SKIPPED。通知修复已由 PR #24 合入 develop，双方各自在隔离库复核了 32 项联合用例。邮件由本机 SMTP 接收器验证，Mailpit 验收待完成。

## 2026-12-11 M1A-2 D-02 扩展

- 关联 D-02-01、D-02-02 R1/R4、D-02-03 单个新增、D-02-04～06。房间与座位 [API](master_data.py) 支持新增字段、权限可见范围与六项筛选，两个内部房间入口验证 M1/M2/M3 服务令牌。[契约 v1.0.0](../../contracts/d-master-data.md) 随此任务评审。
- [004 迁移](migrations/004_master_data_ext.sql) 保留旧 ID 并回填扩展字段，房间编码前缀冲突使用保留编号，兼容旧插座列写入。[演示种子](master_data_seed.py) 幂等生成六个空间与 166 个座位。
- 基线 origin/develop d997c7e。用隔离 PostgreSQL 18.7 和 D-01 迁移 368c6802 验证 001–004 升级及重跑。全量检查包含 D 36、M1 41、M2 69 项。移除院系限制时 D-02-05-AC2 返回 200，恢复后返回 403。
- CI 在 D-01 合入前使用隔离测试库的合成院系目录，D-01 合入后使用正式种子。正式联调等 PR #18 合入后复核。D-04 同事务审计按确认由 M1A-3 交付，X-08/X-09 延期。部署验收待合并。

## 2026-12-11 M1A-1 并行开发脚手架（E-01、NFR-07）

- [ASGI 入口](main.py)已注册 D-01、D-03、D-04 的空路由，分别交 M3-A、M3-B、M2-B 补齐子域能力。共用[服务令牌校验](../platform.py)供后续子域路由调用。四个 API 的进程级 [GET /version](../common.py) 返回服务名和构建信息，入口不列入 OpenAPI。本卡沿用现有业务契约版本。
- [D 迁移入口](migrate.py)复用现有 SQL。[种子入口](seed.py)依次分发身份与房间种子，默认 demo 生成既有的 3 个房间和 18 个座位，prod 跳过演示房间。身份种子由 M3-A 实现。
- 本机通过 `BUSINESS_TEST_EXTERNAL=1 bash scripts/check.sh`（隔离 PostgreSQL 18.7）。已检查令牌四种场景、四服务版本默认值与环境变量覆盖、D/M1 迁移重复执行、D 两种种子模式及既有变异检查。
- 本卡协调 D 子域与共用进程入口。北京时间 15:09 从团队 origin 获取并以 `develop@19ccfe7352244485ffde21e4c55a54dbaddf235c` 建立 `chore/scaffold-parallel`。本轮证据来自该任务分支，发布及人工评审待确认。下一步由 M1-B 组织合入窗口，三位子域负责人接手各自路由。

## 2026-10-27：用户授权的公网测试账号

当时的适配器仅在 staging/test 显式启用，提供密码登录、当前身份、退出撤销与维修员目录。[任务与测试记录](tasks/2026-10-27-test-accounts.md) 和 [M3 清单](../m3/DEPENDENCIES.json) 追踪 D-TEST-ACCOUNTS。隔离 PostgreSQL 16.2 的 12 项账号测试、根检查、真实 D/M1/M3 HTTP 流程及 Chrome 验收通过。当时 PG18 CI、服务器账号和部署待验收，正式 D-01 标记为 not_ready。
同期将 D-02 从 m1@0b37222 快进集成至本地 develop，当时分工为 M1 负责 D-02、M2 负责 D-01、M3 负责 D-03/D-04。见[集成与推送记录](../../docs/tasks/2026-10-27-m1-develop-integration.md)。

## 2026-10 D-02 实现记录

| 需求 | 当前行为与入口 |
| --- | --- |
| D-02 房间 | [master_data.py](master_data.py)：登记、按范围查询、部分修改、可逆停用、不可逆注销；稳定 ID、院系归属、Asia/Shanghai 开放小时和星期验证 |
| D-02 座位 | 同上：按房间列出/登记、编号/插座/可用性修改、注销；全局稳定座位 ID，同房间编号唯一且注销后不重用 |
| D-02 权限消费 | [dependencies.py](dependencies.py)：调用真实当前身份 HTTP 适配器，执行院系及 `room:manage`/`operations:read` 权限检查；独立 M1 服务令牌只授予内部读 |
| D-02 持久化 | [001_master_data.sql](migrations/001_master_data.sql)：D 自有 schema 的房间/座位表、约束和索引；事务锁保护修改与级联注销；[seed.py](seed.py) 是独立幂等合成种子 |
| HTTP 入口 | [main.py](main.py)：保留 `GET /healthz`，数据库有配置时启动迁移，响应标识身份依赖模式 |

字段、鉴权、错误、兼容性、注销语义和示例的权威入口为 [d-master-data.md](../../contracts/d-master-data.md) / [OpenAPI](../../contracts/d-master-data.openapi.json)，版本 **0.1.0，proposed，代码已实现但待受影响组评审**。管理接口 `GET/POST /api/v1/rooms`、`GET/PATCH/DELETE /api/v1/rooms/{roomId}`、`GET/POST /api/v1/rooms/{roomId}/seats`、`PATCH/DELETE /api/v1/seats/{seatId}`；M1 只读网络接口 `GET /internal/v1/rooms` 与 `GET /internal/v1/rooms/{roomId}`。

## 验证证据

- 2026-10-22：在隔离本机 PostgreSQL 运行 `source .env.business-test` 后 `.venv/bin/python -m unittest discover -s services/d/tests -v`，**14 项通过**。10 项覆盖真实主数据数据库 CRUD/持久化、院系和权限隔离、验证边界、同室编号唯一与并发冲突、停用筛选、不可逆注销及引用保留、内部服务鉴权、迁移与种子重复执行；4 项覆盖真实 HTTP 身份客户端转发/异常、替身显式启用及生产拒绝。 身份成功响应来自本机测试 provider 或显式开发替身，正式身份、会话失效与权限分配留待联调。
- 同轮根 `bash scripts/check.sh` 已通过：新建 PostgreSQL 空库迁移、D 14 项及 M1 30 项测试、真实 M1→D HTTP 与 schema 权限隔离、两项关键行为变异检查、Vue 类型检查和构建均通过。生产构建的访客/只读预览浏览器回归通过；[实际业务Playwright验收](../../apps/web/tests/business.browser.cjs)也已通过：D房间/座位创建、编辑、注销及学生D管理页403守卫，JavaScript错误0。测试设置 `WEB_BUSINESS_TEST=1`、目标 `http://127.0.0.1:5173`，连接真实API与PostgreSQL、显式使用开发身份；见[综合验收记录](../m1/tasks/2026-10-22-completion.md)。真实D-01/03/04联调及当前业务部署仍未验证。 当时的迁移为 `001_master_data.sql`；仅隔离本机库有本轮证据。生产迁移、远端服务、release tag、部署环境均未验证。PR/提交和人工审批由根任务后续记录。

## 依赖与下一步

- [DEPENDENCIES.json](DEPENDENCIES.json) 登记 D-02 的 `D02-IDENTITY`；[PROVIDES.json](PROVIDES.json) 登记本轮被消费的 D-01/03/04 提供状态，当前均为 `not_ready`。M2/M3 交付时分别维护所属能力并查询受影响消费者，步骤见[交接指南](../../docs/temporary-dependency-handoff.md)；该清单只跟踪这些临时依赖，不是 D 全量 API 目录。
- `D-01` 未实现。当前身份响应采用消费方提案；[D02-IDENTITY 临时依赖清单](tasks/2026-10-22-d02.md#temporary-dependency-d02-identity) 正在使用。真实 HTTP 客户端已存在，无真实服务失败后的替身回退。M2 组提供契约与身份服务后由 M1/M2 联调、清理临时目录和激活配置并保留权限/错误测试。
- `D-03`、`D-04` 未实现，本任务没有新增通知或审计业务。
- D-02 管理页面由本轮 M1 前端任务提供；房间/座位创建、编辑、注销的真实API浏览器交互已通过，证据见[前端状态](../../apps/web/src/modules/d/STATUS.md)和[根任务](../m1/tasks/2026-10-22-completion.md)。M1 消费者须用网络接口验证最新主数据状态，不能读取 D 表或将静态契约当服务证据。
- 房间基础停用/注销不修改已有 M1 预约；M1 对新预约执行当前可用性和院系校验。存量预约治理、节假日/跨日开放规则、主数据变更通知需独立任务和契约评审。
- 合并前需要 D-02 主责与受影响消费组评审 schema、院系边界、权限假设及开放时间规则；具体审查人员尚未指定。`E-09` 的子域分工已确认，历史讨论过程、具体评审和运维安排仍按 [ADR 0002](../../docs/decisions/0002-d-ownership.md) 补充。

## 最近交接

- 2026-10-27：按已确认的 D 子域分工登记提供能力与 D-02 消费依赖，使 M2/M3 能查询仍待联调的消费者；没有实现 D-01/03/04，也不改变契约审批状态。工程范围与验证见[依赖交接任务](../../docs/tasks/2026-10-27-dependency-handoff.md)。
- 2026-10-27：补齐 D02-IDENTITY 临时文件、加载分支及真实身份客户端假设注释，明确 M1/D-02 与 M2/D-01 的修改替换边界；主数据及权限处理不变。范围与验证见[注释优化任务](../m1/tasks/2026-10-27-temporary-interface-comments.md)。
- 2026-10-27：集成已有 M1-01～08 / D-02 提交及公共启动文档，业务接口与 schema 未新增修改；本轮验证、推送和后续提供方联调边界见[集成记录](../../docs/tasks/2026-10-27-m1-develop-integration.md)。
- 2026-10-22：[D-02 实现任务与临时依赖库存](tasks/2026-10-22-d02.md)，关联 D-02 / M1-01～03；当前仅 `m1` 工作树。 此前骨架和 [D 归属 ADR 提案](../../docs/decisions/0002-d-ownership.md) 提供分工依据；本轮实现不追认提案为 Accepted。
