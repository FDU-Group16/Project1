# 校园资源服务平台

软件过程管理与工程伦理课程 Project 1。平台包括 M1 座位预约、M2 整室申请与审批、M3 物业报修和 D 公共服务。

## 需求评审与跨模块验收

[需求总则](docs/requirements/00-需求说明与模板.md) · [冻结版本与变更记录](docs/requirements/基线与变更记录.md) · [12 月 14 日需求复核](docs/meetings/2026-12-14-需求复核.md) · [跨模块集成测试](tests/integration/README.md) · [部署流程](docs/deployment-staging.md)

需求基线 `req-baseline-v1.0` 指向 12 月 11 日 [PR #6](https://github.com/FDU-Group16/Project1/pull/6) 的合并提交。复核后续改动时，先看变更单的批准状态，再按 IT 编号核对测试结果。

## 模块一需求文档

**[M1 自习座位预约需求规格说明书](docs/requirements/M1-需求规格说明书.md)** 覆盖任务书附件 1 的七类要求。可按角色查业务流程，按需求编号查验收场景。第 7 节区分本轮范围、待评审差异和延期项。

[逐条规则和验收编号](docs/requirements/M1-自习座位预约.md) · [接口契约](contracts/m1-public.md) · [本地验证记录](services/m1/tasks/2026-12-14-m1-completion.md)

## 技术栈

- Python 3.12、FastAPI、Uvicorn：四个有独立 ASGI 入口的轻量 API 服务（M1、M2、M3、D）。
- Vue 3 + Vite + TypeScript：统一 Web 客户端，含 M1 学生/管理流程和 D-02 管理页面。
- 单仓库分别管理依赖：根目录用 uv 与 `uv.lock` 管理后端，`apps/web` 用 npm 与 `package-lock.json` 管理前端。
- OpenAPI 3.1：跨模块接口的评审契约，以 `contracts/` 为准。
- PostgreSQL 18、Docker Compose：本地基础设施及 `develop` 测试环境部署；M1/D-02 使用独立 schema/账号和版本迁移。
- GitHub Actions 负责依赖安装、前端构建、契约和业务检查。PR 在 runner 上运行隔离联测，`develop` 部署完成后在 dev 主机用同版本镜像复测。

选择依据、未定事项与方案比较见 [技术决策](docs/decisions/0001-stack.md)；服务边界见 [架构说明](docs/architecture.md)。

## M1 与 D-02 本地业务演示

当前 `develop` 已集成 M1 预约/签到/提醒调度/历史/运营/写回提供方和 D-02 主数据。D-01 身份、D-03 通知、D-04 审计保留接口依赖；普通模式失败关闭，不会自动进入演示模式。其他业务模块和部署完成程度见各自状态。

在本分支工作区安装 Python 3.12、uv、Node.js/npm，并启动 Docker 后：

```bash
uv sync --frozen
npm --prefix apps/web ci
uv run python -m services.m1.temporary_dependencies.run_demo
```

该显式开发命令生成忽略的随机凭据，创建并保留本机 PostgreSQL，重放 M1/D 各自迁移、幂等导入合成房间/座位，并启动 D、M1、调度器和 Web。浏览器打开 <http://127.0.0.1/>，登录页选择合成学生/房间管理员/运营身份。身份和通知/审计是明确标注的开发替身，主数据和预约使用真实 HTTP 与 PostgreSQL。Ctrl+C 停止本次服务，保留数据库；不要删除 `.env.m1-development.json` 后继续使用旧数据库容器。

正常配置、提供方缺口及替换说明见 [M1 README](services/m1/README.md)、[D-02 README](services/d/README.md)和[验收计划](services/m1/tasks/2026-10-22-completion.md)。根统一检查现在会创建并删除独立 PostgreSQL 测试容器，验证实际业务、HTTP 集成、账号隔离与关键行为变异，再执行 Vue 检查和构建：

```bash
bash scripts/check.sh
```

以下原有 Compose/单服务命令仍可运行工程骨架；其发布配置尚未配置新业务数据库、D 身份提供方和调度进程，不能当作本次业务部署完成。

## 通用本机开发启动

安装 Python 3.12（或 uv）和 Node.js 24 后，在项目根目录执行：

```bash
python3 scripts/dev.py
```

该通用启动器同时运行 M1、M2、M3、D 四个 FastAPI 服务和 Vue/Vite，默认开启后端热重载，在同一终端显示带服务名的日志；支持 macOS/Linux，也可从其他目录使用脚本的绝对路径启动。

| 服务 | 本地地址 |
| --- | --- |
| Web | <http://127.0.0.1/> |
| M1 API | <http://127.0.0.1:3101/docs> |
| M2 API | <http://127.0.0.1:3102/docs> |
| M3 API | <http://127.0.0.1:3103/docs> |
| D API | <http://127.0.0.1:3104/docs> |

缺少 `.venv` 时优先使用 uv 按锁文件安装；没有 uv 时使用 Python 3.12 创建虚拟环境并按 `pyproject.toml` 的运行依赖范围通过 pip 安装。缺少前端依赖时执行 `npm ci`；已有环境直接复用。首次安装需要访问依赖源，旧环境缺少新增依赖时使用 `--install`：

```bash
python3 scripts/dev.py --install
python3 scripts/dev.py --no-reload
```

按 Ctrl+C 统一停止本次服务及子进程。端口冲突会报错，已有服务保持运行；任一启动进程退出会停止本次启动的其他服务。热重载中的代码错误由 Uvicorn 显示，修正后继续重载；`--no-reload` 可直接监控后端应用进程退出。

启动器继承当前终端的环境配置，不读取 `.env`、创建数据库、生成凭据或自动启用开发替身，也不启动 M1 调度器。M1/D-02 业务需要独立数据库和相关依赖配置，见 [M1](services/m1/README.md) 与 [D-02](services/d/README.md)。未配置时健康端点仍可响应，业务请求会失败；本机合成业务演示请使用上方显式 `run_demo` 命令。Vite 已包含公开 API 代理。通用启动器及历史验证见[本地启动任务](docs/tasks/2026-10-22-local-dev.md)，本次协调见[集成记录](docs/tasks/2026-10-27-m1-develop-integration.md)。

通用启动器和 M1 演示启动器默认都监听回环地址的 80 端口。在普通用户无权监听 80 的系统上，可以显式选择空闲高端口，例如 `python3 scripts/dev.py --web-port 9080` 或 `uv run python -m services.m1.temporary_dependencies.run_demo --web-port 9080`。单独运行 Vite 时使用 `npm --prefix apps/web run dev -- --port 9080`。采用这些示例时，Web 入口为 <http://127.0.0.1:9080/>。

也可在安装依赖后分别启动服务：

```bash
.venv/bin/python -m uvicorn services.m1.main:app --host 127.0.0.1 --port 3101 --reload
npm --prefix apps/web run dev
```

## Docker Compose 工程启动

仅安装 Docker 的同学仍可启动工程服务：

```bash
cp .env.example .env
docker compose up --build
```

Web 默认监听宿主机 80 端口，浏览器打开 <http://localhost/>。如需其他端口，可在本地 `.env` 设置 `WEB_PORT` 后启动 Compose。四个 API 的 `/healthz` 端口为 3101–3104，PostgreSQL 映射到本机 5433。按 Ctrl+C 停止，再用 `docker compose down` 清理容器。现有 Compose 尚未接好新业务所需的独立数据库账号、真实身份等提供方及调度器；健康响应不代表业务可用。

## 本地验证

安装依赖后运行统一检查：

```bash
bash scripts/check.sh
```

`scripts/check.sh` 检查 OpenAPI、四服务 HTTP 健康响应、隔离 PostgreSQL 上的 M1/D-02 业务及跨服务行为、关键行为变异、Vue 类型和构建。需启动 Docker；测试容器结束后自动移除。没有 uv 时使用 `.venv/bin/python`，并先执行 `.venv/bin/python -m pip install 'httpx>=0.28,<1'` 安装测试依赖。pip 安装按版本范围解析依赖，不保证与 `uv.lock` 一致；精确复现请使用 uv。

## 查询尚未完成的依赖接入

```bash
python3 scripts/check-dependencies.py
python3 scripts/check-dependencies.py --provider D-01
python3 scripts/check-dependencies.py --provider D-01 --require-complete
```

默认检查会列出提供方状态、消费者和待办，并校验登记与源码标记；最后一条用于指定范围的集成验收，仍待接入或清理时返回失败。提供方交付后更新自己的记录，消费方验证并清理后更新自己的记录；具体操作见[依赖交接流程](docs/temporary-dependency-handoff.md)。根检查已包含一致性检查，允许已登记的正常并行开发待办。

## 测试与生产环境部署

`develop` 对应测试环境，`main` 对应生产环境。工作流随应用进入对应分支后生效，默认 Web 入口为服务器回环地址的 80 端口。配置、切换记录和验收方法见 [GitHub Actions 部署说明](docs/deployment-staging.md)。既有静态界面部署证据见 [Web 交接](apps/web/STATUS.md)；本次 M1/D-02 合入与推送见[集成记录](docs/tasks/2026-10-27-m1-develop-integration.md)；新业务部署可用性仍未验证，发布前需配置独立数据库、真实身份/通知/审计提供方和调度进程并完成联调。

## 协作入口

- [Agent 规则](AGENTS.md)
- [需求基线与状态](docs/requirements.md)
- [模块完成记录与 Agent 交接入口](docs/module-status.md)
- [实施计划](docs/plan.md)
- [跨模块接口登记](contracts/README.md)
- [D 子域分工与治理记录](docs/decisions/0002-d-ownership.md)
- [AI 开发任务模板](docs/ai-task-template.md)
- [工程伦理议题记录](docs/ethics-log.md)

`任务书.pdf` 是已纳入版本管理的课程依据，本轮未修改。业务代理（DSH 插件）是任务书附加项，本轮不搭建。
