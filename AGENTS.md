# AGENTS.md：本仓库对编码助手的规则

本文件对所有编码助手（Codex、Claude Code、Qoder 等）和所有模块生效。各模块目录下的 `AGENTS.md` 只能补充本模块规则，与本文件冲突时以本文件为准。这里只写「必须」与「禁止」；进度写在 `docs/requirements/traceability.md` 和各模块 `STATUS.md`。

## 1. 项目与边界

校园资源服务平台（软件过程管理与工程伦理课程 PJ）：M1 自习座位预约、M2 整教室预约与审批、M3 物业报修工单、D 公共层（D-01 身份与权限、D-02 空间与座位主数据、D-03 通知、D-04 操作审计、D-05 统一配置）。

| 路径 | 内容 | 主责 |
| --- | --- | --- |
| `services/d/` | d-api 与 d-worker；子域代码分别放在 `identity/`、主数据、`notifications/`、`audit/` | D-01、D-03：M3 组；D-02、D-05：M1 组；D-04：M2 组 |
| `services/m1/` | m1-api 与 m1-scheduler | M1 组 |
| `services/m2/` | m2-api 与 m2-worker | M2 组 |
| `services/m3/` | m3-api 与 m3-worker | M3 组 |
| `apps/web/` | 唯一的 Vue 应用；`src/shared/` 公共壳，`src/modules/<模块>/` 各模块页面 | 公共壳：M1-A；模块页面：各组 |
| `contracts/` | 跨服务 OpenAPI 契约 | 提供方编写，消费方必须评审 |
| `docs/` | 需求、设计、规划、决策、会议、冲刺 | 见 `docs/plan/01-分工与职责.md` |
| `tests/integration/` | 对部署环境的跨模块集成测试 | 测试与质量负责人 |

- 每个服务只读写自己的 PostgreSQL schema（`d`、`m1`、`m2`、`m3`），使用自己的数据库账号；禁止跨 schema 访问。
- 跨服务只通过 HTTP 契约调用；禁止 import 其他服务的内部代码。
- `services/common.py`、`services/platform.py` 只放技术代码（应用外壳与 `/version`、错误格式、数据库与迁移、服务令牌校验），禁止放业务规则。

## 2. 需求与设计的来源

1. 课程任务书（仓库根目录的 PDF）只读，不得修改或删除。
2. 需求：`docs/requirements/`。需求编号、业务规则、错误码、中文提示语、验收标准都以这里为准，错误码与提示语照抄。
3. 设计与约定：`docs/design/`（架构与模块划分、统一技术约定、接口清单）；跨服务的字段与错误以 `contracts/` 为准。
4. 决策：`docs/decisions/`；会议结论：`docs/meetings/`。
5. 当天的工作范围：`docs/sprint/<日期>/` 中的任务卡。

需求、设计、契约、代码之间冲突，或需求没写清楚时：停下来列出问题问人，禁止自行决定。需求基线冻结后，修改需求走 `docs/requirements/CR-模板.md`。

## 3. 必须遵守的约定

完整说明见 `docs/design/02-统一技术约定.md`，这里是摘要。

- **接口路径**（2026-12-11 起保持现有风格）：D 与 M1 的公开接口为 `/api/v1/…`、内部接口为 `/internal/v1/…`；M2 为 `/api/m2/v1/…`；M3 为 `/api/m3/v1/…`。浏览器经 Nginx/Vite 访问 `/api/d/api/v1/…`、`/api/m1/api/v1/…`、`/api/m2/v1/…`、`/api/m3/v1/…`；`/internal/` 禁止对浏览器开放。
- **错误**：新代码使用 `services/platform.py` 的 `Problem` 与 `install_errors()`（Problem Details：`type`、`title`、`status`、`code`、`detail`）。401 未登录，403 无权限，404 不存在或无权知道其存在，409 状态或并发冲突，422 输入错误，503 依赖不可用。依赖失败必须返回 503，禁止假装成功，禁止回退到任何演示身份或模拟结果。
- **身份与权限**：每个公开请求都经 D-01 校验（`GET /api/v1/auth/me`），结果不得缓存到单个请求之外；权限名以 `docs/requirements/00-需求说明与模板.md` §6.1 为准，在代码中集中定义常量；资源级判断（是不是本人、是不是本院系）由业务服务自己做，前端隐藏按钮不算授权。
- **服务令牌**：变量名为 `<被调用方>_<调用方>_TOKEN`（如 `D_M2_TOKEN`、`M1_M2_TOKEN`），被调用方用 `require_service_caller()` 校验；令牌只放在后端环境变量与部署机密中，禁止进入前端产物、日志和仓库。
- **时间**：一律 UTC，接口使用 RFC 3339 并带 `Z`；时段为半开区间 `[开始, 结束)`，到达截止时刻即视为超时；「日期」「开放时间」按 `Asia/Shanghai` 计算；业务逻辑中禁止直接调用 `datetime.now()`，使用可替换的时钟。
- **幂等与并发**：新建类 POST 必须带 `Idempotency-Key`；有状态对象带 `version`，不一致返回 409；同一资源的竞争由数据库约束或行锁仲裁，并有并发测试。
- **可靠投递**：通知、审计、跨模块写回必须经本服务的发件箱，与业务状态在同一事务中写入；网络调用禁止放在数据库事务里；重试必须使用同一请求体与幂等键。
- **数据库**：迁移必须版本化（D、M1 为 SQL 文件，M2、M3 为 Alembic），能从空库一次重放到最新；已合并的迁移文件禁止修改或删除；新迁移的编号按当天任务卡的预留；种子脚本与迁移分离且幂等；禁止手工改库；同一个版本里禁止删除或重命名仍被使用的列（保证生产可以回退）。
- **依赖**：禁止新增依赖（`pyproject.toml`、`uv.lock`、`apps/web/package.json`、`apps/web/package-lock.json`），除非架构与契约负责人批准；依赖变更必须单独成一个 PR。
- **前端**：只有一个 Vue 应用；新页面写在 `src/modules/<模块>/` 自己的路由文件里；`src/shared/` 禁止 import 业务模块；HTTP 请求统一使用 `src/shared/api/client.ts`。
- **隐私与安全**：禁止在代码、日志、测试数据、审计记录中写入真实密码、令牌、签到码；只使用合成数据；统计类接口禁止返回学生身份。

## 4. 常用命令

- 安装后端依赖：`uv sync --frozen`
- 安装前端依赖：`npm --prefix apps/web ci`
- 全量检查（需要 Docker，会临时启动 PostgreSQL）：`bash scripts/check.sh`
- 本机启动全部服务：`python3 scripts/dev.py`
- 执行某个服务的迁移：`python -m services.d.migrate`（m1、m2、m3 同理）
- 生成演示数据：`python -m services.d.seed --profile demo`

## 5. 完成定义（每个 PR 都要满足）

1. 关联需求或验收编号；测试名包含验收编号（如 `test_D_01_01_AC3_...`）。
2. 测试使用真实 PostgreSQL；禁止 mock 被测逻辑；外部模块的替身只能出现在测试代码中，禁止进入运行时代码。
3. 对关键规则做一次「故意破坏」检查：测试必须失败，恢复后通过，结果写进 PR。
4. `bash scripts/check.sh` 通过。
5. 更新本模块 `STATUS.md`（不超过 60 行：已完成的需求、可用接口与页面、未完成项及原因）。
6. 接口变化同步更新 `contracts/`；需求变化走变更单。
7. 按 `.github/pull_request_template.md` 填写 PR，包括「AI 使用说明」。

## 6. AI 协作规则

1. 只按人写的任务卡工作（`docs/ai/task-card.md` 或 `docs/sprint/` 中的卡片），只修改卡片允许的路径。
2. 先用不超过 10 行给出方案（改哪些文件、表或接口、测试清单），人确认后再写代码。
3. 小步提交，提交信息为 `<type>(<scope>): <中文说明> [<需求号>]`，最后一行写 `AI-Assisted: <工具名>`。
4. 禁止：自动合并分支，自动解决与他人分支的冲突，force push，发布到生产，设置定时自动运行的开发任务。
5. 业务规则不确定、需要修改别人负责的文件、需要新增依赖时，停下来问人。
6. 结束时报告：改动摘要、测试与变异检查结果、未完成或有疑问的地方。

## 7. 分支与发布

- `main` 对应生产，`develop` 对应集成与测试环境。功能分支命名为 `feat|fix|docs|test|chore/<范围>-<需求号>-<简述>`，从 `develop` 拉出，尽量当天合并。
- 合并必须经 PR，并至少有 1 名其他组成员批准；契约与公共代码由架构与契约负责人批准，迁移由数据库与迁移负责人批准，流水线与部署文件由发布经理批准（`.github/CODEOWNERS` 由发布经理配置）。
- 只在合并窗口合并；合并冲突由 PR 作者手工解决。
- 生产发布必须经人工审批并打版本标签；回退使用 `rollback` 工作流。

## 8. 模块局部规则

`services/m2/AGENTS.md`、`services/m3/AGENTS.md`、`apps/web/AGENTS.md` 等只补充本模块的技术细节。与本文件或当天任务卡冲突时，以本文件和任务卡为准，并在 PR 中指出冲突，交由该模块负责人修改。
