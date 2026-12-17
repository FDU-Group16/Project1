# 校园资源服务平台 · CI/CD 发布指南

第二次 Review · 软件过程管理与工程伦理 · 第 16 组 · 2026 年 12 月 14 日

## 01　从 develop 到 main

`develop` 用于联调，`main` 用于发布。团队通过发布 PR 把代码合入 `main`。**合并时保留测试源码。** 生产工作流按本次版本选择发布文件和运行配置，使用独立数据库。

```mermaid
flowchart TB
    A["功能分支提交或 PR"] --> B["CI 检查"]
    B -->|评审合入 develop| C["复查并判断是否需要部署"]
    C -->|需要部署| D["更新测试站 · 验证业务"]
    D -->|团队提交发布 PR 并评审| E["合入 main · 重新执行 CI"]
    E -->|需要部署| F["按 main 版本制作离线包"]
    F --> G["生产环境人工审批"]
    G --> H["生产安装 · 核验版本与入口"]
```

### 哪些操作会更新环境

| 触发事件 | 自动执行 | 影响范围 |
| --- | --- | --- |
| 功能分支推送或 PR | 运行 CI，PR 另校验标题和需求编号 | 不更新服务器 |
| 合入 `develop` | 重新运行 CI，按路径决定是否部署。部署后验证业务并运行集成测试 | 测试站 staging |
| 发布 PR 合入 `main` | 重新运行 CI 和路径检查，按目标版本打包，等待人工批准 | 批准后才安装到生产 |

如果只改 Markdown 文件、各级 `docs/` 目录或仓库根目录的 PDF、DOCX、PPTX，CI 照常运行，部署跳过。代码和文档一起改，仍按代码变更处理。CI 失败会阻止本次部署。

### 为什么生产包也在 dev 主机上构建

生产工作流借用 dev 主机的构建环境。子任务从 `develop` 启动，但会从发起它的 `main` 运行中取出提交标识（SHA），核对所属分支并检出该版本。父任务还会比对构建工作流文件，确保它与 `main` 中的版本一致。

同一 SHA 可复用已核对的镜像。即使测试站随后更新，本次发布仍按原 SHA 打包。生产主机只接收离线包和指定部署文件，无需拉取整个仓库。

[CI 工作流](https://github.com/FDU-Group16/Project1/blob/develop/.github/workflows/ci.yml) · [部署工作流](https://github.com/FDU-Group16/Project1/blob/develop/.github/workflows/deploy-staging.yml) · [生产构建](https://github.com/FDU-Group16/Project1/blob/develop/.github/workflows/build-production.yml) · [路径判断](https://github.com/FDU-Group16/Project1/blob/develop/scripts/has-deploy-changes.sh)

## 02　测试内容如何与生产隔离

两套环境共用 `compose.staging.yaml`。**只有测试站叠加 `compose.staging-web.yaml` 并启动角色沙箱。** 生产页面没有“切换演示账号”按钮，直接访问 `/test` 也会返回 404。

| 对象 | 测试环境 | 生产环境如何处理 |
| --- | --- | --- |
| 页面和路由 | 单独构建测试主站和演示区，挂载静态文件与路由 | Web 默认按 `production` 构建。网关拒绝 `/test` 和所有子路径，包含会话与激活接口 |
| 角色与登录 | 主站使用密码登录。公开演示区有独立的服务、会话和数据 | 不挂载选角服务。D 使用生产模式，强制 `D_TEST_ACCOUNTS_ENABLED=0` |
| 账号和教室 | `--profile demo` 写入演示用户、教室和座位 | `--profile prod` 仅补齐基础院系、角色、权限和初始管理员。跳过 14 个演示用户、6 间教室和 166 个座位 |
| 数据与密钥 | 测试站、演示沙箱分别使用自己的配置和数据卷 | 生产单独维护 `.env` 与数据库卷。发布过程不复制测试库、邮件记录或测试站密钥 |
| 发布文件 | dev 主机取得指定版本的源码用于构建 | 仅传镜像归档、清单和白名单内的部署文件。演示页面和沙箱配置不在清单中 |

### 哪些内容仍然保留

- **测试源码。** API 镜像用 `--no-dev` 排除开发依赖，`COPY services` 仍会带入模块测试文件。根目录 `tests/integration/` 未打进镜像，生产安装不会执行这些联测。
- **历史数据。** `prod` 只控制本次初始化。历史迁移仍可能创建测试表，已有演示记录不会自动删除。曾经混用数据库时需要另行核查。
- **Mailpit。** 生产包包含邮件捕获服务，基础网关保留 `/mailpit/`。上线前需单独确认外层代理的访问限制和实际邮件投递方式。

> 本地复测使用同一份 Web 镜像。`/test` 在测试配置下返回 200，在生产配置下返回 404。另查 API 镜像确认保留模块测试源码，未安装 `pytest`。以上结果来自隔离容器。

[Web 构建](https://github.com/FDU-Group16/Project1/blob/develop/docker/web.Dockerfile) · [生产路由](https://github.com/FDU-Group16/Project1/blob/develop/docker/role-sandbox/production-routes.conf) · [API 构建](https://github.com/FDU-Group16/Project1/blob/develop/docker/api.Dockerfile) · [文件清单](https://github.com/FDU-Group16/Project1/blob/develop/scripts/deploy-offline-release.sh) · [启动与验收](https://github.com/FDU-Group16/Project1/blob/develop/scripts/activate-staging.sh)

## 03　CI 做了哪些测试

### 自动检查项目

| 测试层 | 实际检查的用例与通过条件 | 入口 |
| --- | --- | --- |
| 契约、依赖与启动 | 核对依赖登记、OpenAPI 和 M3 导出文件。启动四个 API，确认 `/healthz` 可响应，`/version` 字段齐全 | [仓库检查](https://github.com/FDU-Group16/Project1/blob/develop/scripts/check.sh) · [启动检查](https://github.com/FDU-Group16/Project1/blob/develop/scripts/smoke.py) |
| D 公共服务 | 退出或停用后旧令牌失效。旧房间和座位升级后保留原 ID，旧插座数据回填。重复通知只产生一条站内信和一封 Mailpit 邮件。相同审计事件重放不新增，换内容重放返回 409 | [D 测试](https://github.com/FDU-Group16/Project1/tree/develop/services/d/tests/) |
| M1 座位预约 | 核对楼宇和插座筛选、相邻时段、并发抢同一座位、签到窗口及重复扫码。维修影响的未签到预约保留记录且免记违约。并发调度到第 3 次违约只提醒一次 | [M1 测试](https://github.com/FDU-Group16/Project1/tree/develop/services/m1/tests/) |
| M2 整室申请 | 用 PostgreSQL 验证重复提交、两级审批、撤回和超时。截止前仍待审批，到期后拒绝审批。并发的到期任务只处理一次，写入释放、通知和审计各一次 | [M2 测试](https://github.com/FDU-Group16/Project1/tree/develop/services/m2/tests/) |
| M3 报修 | 验证派工、开工、验收、权限与版本冲突。等待 M1 写回结果再推进状态。复跑迁移后，待同步工单和发件箱记录仍可继续处理 | [M3 测试](https://github.com/FDU-Group16/Project1/tree/develop/services/m3/tests/) |
| 跨模块集成测试 | PR 合并前在独立环境中启动 Web、D、M1、M2、M3、后台任务和 PostgreSQL，通过真实 HTTP 验证 IT-01 至 IT-12。测试站部署后复用该版本镜像重新运行，要求 12 项全部通过 | [集成测试入口](https://github.com/FDU-Group16/Project1/blob/develop/tests/integration/run.py) · [场景说明](https://github.com/FDU-Group16/Project1/blob/develop/tests/integration/README.md) |
| 变异检查 | 在测试副本故意放开院系限制、去掉预约冲突校验、改坏配额边界或绕过工单回执校验，要求对应测试失败，恢复原规则后通过 | [M1 变异](https://github.com/FDU-Group16/Project1/blob/develop/scripts/test-mutations.py) · [配额变异](https://github.com/FDU-Group16/Project1/tree/develop/services/m1/tests/quota_mutation.py) · [M3 变异](https://github.com/FDU-Group16/Project1/tree/develop/services/m3/tests/mutation_check.py) |
| 前端与发布检查 | 检查 Vue 类型、生产构建、API 与 Web 镜像、三套 Compose 配置。验证测试入口在两种配置下分别返回 200 和 404。部署脚本测试覆盖路径过滤、迁移失败处理、归档校验和镜像恢复 | [CI 工作流](https://github.com/FDU-Group16/Project1/blob/develop/.github/workflows/ci.yml) |

### 模块测试与真实 HTTP 联测

常规业务检查默认启动临时 PostgreSQL 18。M2 的严格套件要求 PostgreSQL，M3 同一套 pytest 还会用默认 SQLite 配置运行。部分模块测试通过 HTTP 替身控制下游响应，例如 M2 审批测试中的 M1。

同一作业会启动真实 API，验证 M1 与 D 的抢座、通知和审计，以及 M3 到 M1 的工单写回。M3 的写回套件用 HTTP 身份目录替身，正式账号联测另用真实 D 登录。[常规业务入口](https://github.com/FDU-Group16/Project1/blob/develop/scripts/test-business.py) · [M1 与 D 联测](https://github.com/FDU-Group16/Project1/blob/develop/scripts/test-m1-d-integration.py) · [M3 提供方联测](https://github.com/FDU-Group16/Project1/tree/develop/services/m3/tests/integration_real_providers.py)

**合并后的分支推送**会跳过 PR 标题校验与 PR 专用联测，常规业务检查继续执行。需要部署的 `develop` 推送会在部署步骤再次联测。生产流程执行常规 CI 和发布检查。

## 04　跨模块集成测试

### 集成测试怎样实现

集成测试由 Python 脚本驱动 Docker Compose，复用项目的部署配置和业务镜像。它验证一次业务操作经过多个服务后，相关模块的数据、状态、权限和通知是否一致。例如，M3 收到开工后的写回确认时，M1 必须已将相关座位下架。

| 步骤 | 实现方式 |
| --- | --- |
| 1. 创建独立环境 | `stack.py` 用随机项目名启动一套临时容器和数据卷，随机生成数据库密码及服务间令牌。Web 和内部写回测试端口绑定随机回环端口 |
| 2. 初始化业务数据 | 启动 PostgreSQL 18 和 Mailpit，建立各服务数据库角色，依次执行 D、M1、M2、M3 迁移，加载 `demo` 合成账号、教室和座位 |
| 3. 启动真实服务 | 启动 Web 网关、四个业务 API 和后台任务，等待健康检查通过。部署后联测还检查各 API 返回的 `gitSha` 与目标版本一致 |
| 4. 执行业务场景 | `client.py` 通过真实 D 登录获取访问令牌，按角色向 Web 网关发出 HTTP 请求。`run.py` 串行执行 12 个用例，核对 HTTP 状态码、业务状态、实际对象 ID、M1 写回来源和通知记录。IT-09 额外直接调用隔离 M1 的内部写回接口 |
| 5. 检查异步与异常行为 | 对跨服务写回、后台重试等异步操作定期查询状态，超过规定时间即失败。停机用例实际停止并重启隔离容器；到期和提醒用例在一次性任务进程中传入指定业务时间，调用现有业务函数 |
| 6. 汇总与清理 | `run.py` 输出每条用例的 `PASS` 或 `FAIL` 及通过数。有失败则返回非零退出码，使 Actions 检查失败。运行结束后删除本轮临时容器和数据卷，即使中途异常也会尝试清理 |

[临时部署实现 stack.py](https://github.com/FDU-Group16/Project1/blob/develop/tests/integration/stack.py) · [测试配置 compose.yaml](https://github.com/FDU-Group16/Project1/blob/develop/tests/integration/compose.yaml) · [HTTP 客户端 client.py](https://github.com/FDU-Group16/Project1/blob/develop/tests/integration/client.py) · [用例运行器 run.py](https://github.com/FDU-Group16/Project1/blob/develop/tests/integration/run.py)

### 实现示例（IT-01 维修下架）

1. 学生先通过 M1 查询某间教室在指定时段的可约座位，保存原始座位 ID 集合。
2. 学生向 M3 提交报修，调度员派工，物业人员提交开工。测试查询 M3 工单，等待状态变为 `IN_PROGRESS` 且 M1 写回确认成功。
3. 再次查询 M1，断言同一时段的可约座位集合为空，并通过 M1 来源查询接口确认新增记录属于本次 M3 工单。
4. 物业人员提交完工，断言待验收期间座位仍处于下架状态。学生验收后，等待工单进入 `CLOSED`，再查询 M1 确认可约座位 ID 与维修前完全一致，来源记录包含一次 `ACTIVE` 和一次 `RELEASED`。
5. 记录该工单预期的审计事件，最终由 IT-12 通过 D 的审计接口核对实际记录。

上述操作请求均使用各角色真实登录后的令牌。只检查 M3 返回成功无法覆盖维修写回故障，因此用例还要检查 M1 的实际变化。IT-02 和 IT-03 在同一实现基础上增加多张工单及 M2 整室预占，验证一种限制解除时其他限制仍然有效。[维修场景实现 repairs.py](https://github.com/FDU-Group16/Project1/blob/develop/tests/integration/repairs.py)

### 流水线在哪里执行集成测试

- **PR 合并前。** CI 构建 API 和 Web 镜像后，在 GitHub runner 上执行 `python3 tests/integration/run.py`，用本次构建的镜像验证全部场景。
- **测试站部署后。** staging 激活后先在共享站点核对正式登录和业务读取。部署脚本核对当前激活版本，再在 dev 主机执行 `python3 tests/integration/run.py --release-sha "$GITHUB_SHA"`，启动同一版本的独立测试环境。所有会修改业务数据、停机或推进业务时钟的操作均在临时环境中进行。
- 生产部署执行常规 CI 和发布验收，独立集成场景的执行范围是 PR 检查与测试站部署后。

[CI 工作流](https://github.com/FDU-Group16/Project1/blob/develop/.github/workflows/ci.yml) · [部署工作流](https://github.com/FDU-Group16/Project1/blob/develop/.github/workflows/deploy-staging.yml) · [部署后联测脚本](https://github.com/FDU-Group16/Project1/blob/develop/scripts/deploy-staging-upload.sh)

### 12 个集成测试场景

| 场景 | 通过条件 |
| --- | --- |
| IT-01　维修下架 | 开工后座位不可约，完工待验收期间继续下架，验收后恢复原座位 |
| IT-02　两张工单 | 同一房间两张工单都生效，验收第一张仍不可约，验收最后一张才恢复 |
| IT-03　维修与整室预占 | 维修解除后，M2 已批准的整室时段仍不可约，两侧时段恢复 |
| IT-04　驳回释放 | 提交立即预占，首尾相接的时段不受影响，院系驳回后恢复座位 |
| IT-05　到期释放 | 审批截止前仍预占，到期标为 `EXPIRED`。重复处理仅发一条到期通知 |
| IT-06　两级审批 | 两级审批后保留预占，同一时段个人预约返回 `409 ROOM_BLOCKED` |
| IT-07　个人预约优先 | 已有个人预约时整室申请返回 409，申请记为冲突，个人预约保持有效 |
| IT-08　停机重试 | M1 停机时申请返回 202，M1 恢复后一分钟内预占一次，撤回后释放 |
| IT-09　写回幂等 | 重复同一版本只生效一次。旧版本和迟到的预占返回 409，已释放时段保持可约 |
| IT-10　身份撤销 | 停用账号后三个业务模块用旧令牌访问均为 401。D 停机时 M1 返回 503，恢复后可访问 |
| IT-11　提醒与补发 | 提前 15 分钟发提醒，重复调度只留一条站内信和一封 Mailpit 邮件。D 停机时仍处理未签到，恢复后补发一次 |
| IT-12　审计查询 | 管理员按实际对象 ID 查到预约、审批、工单的动作和结果，学生查询为 403 |

日志逐项输出 `PASS` 或 `FAIL`。任一用例失败或清理失败都会使作业失败。先查首个失败，IT-03 使用 IT-06 创建的预占，IT-12 审计前面场景生成的对象。浏览器交互和真实邮箱投递需另行验收。[用例、日志和复跑方法](https://github.com/FDU-Group16/Project1/blob/develop/tests/integration/README.md)

**运行记录**　GitHub PR 和 staging 部署后的日志均显示 IT-01 至 IT-12 全部通过，结果都是 12/12。[PR 联测](https://github.com/FDU-Group16/Project1/actions/runs/49250032968) · [staging 联测](https://github.com/FDU-Group16/Project1/actions/runs/49250024019/job/151519810843)

## 05　发布验收与回退

### 发布时按什么顺序核对

1. **核对制品与审批。** `release.json` 记录目标 SHA、归档摘要及 API、Web、PostgreSQL、Mailpit 四种镜像的内容 ID。生产安装和手动回退均检查环境审核人及本次运行的人工批准记录。
2. **核对迁移与启动。** 依次执行 D、M1、M2、M3 迁移，执行对应环境的种子，再启动新服务。检查数据库、后台任务、Web 首页以及四个 API 的 `/healthz` 和 `/version`。
3. **核对实际版本与入口。** 四个 `gitSha` 应与目标提交一致。测试站 `/test` 应为 200，生产应为 404。下面的只读命令适用于部署主机默认回环端口。

```bash
for port in 3101 3102 3103 3104; do
  curl -fsS "http://127.0.0.1:$port/version"
  echo
done
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1/test
```

### 评审时保留什么

在 Actions 展开 PR 的 `Exercise isolated integration scenarios before merge` 和部署后的 `Run staging integration tests`，保留实际运行链接、逐项通过数和首个失败详情。发布验收同时记录目标版本与接口返回的版本。

### 发布失败后怎么办

激活期间健康检查失败，脚本会尝试恢复旧应用。激活后的业务检查失败，新版可能仍在运行，应先核对实际版本。

手动回退时，从 `main` 运行 `Roll back production`，选择曾成功部署的版本标签。回退只切换应用，不撤销迁移、不重置数据，须先确认旧应用兼容当前数据库。

> **发布前待办**　核查时生产环境尚未配置指定审核人。需先配置并获得本次人工批准，再保留正式发布与回退的运行记录。

[仓库检查](https://github.com/FDU-Group16/Project1/blob/develop/scripts/check.sh) · [路由测试](https://github.com/FDU-Group16/Project1/blob/develop/scripts/test-staging-web-route.sh) · [离线包校验](https://github.com/FDU-Group16/Project1/blob/develop/scripts/production-bundle.py) · [人工审批](https://github.com/FDU-Group16/Project1/blob/develop/scripts/deploy-check-production-review.sh) · [生产回退](https://github.com/FDU-Group16/Project1/blob/develop/.github/workflows/rollback.yml)

