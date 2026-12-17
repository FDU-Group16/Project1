# GitHub Actions 测试与生产部署

| 事件 | 目标 | 执行内容 |
| --- | --- | --- |
| 任意分支推送或 PR | GitHub runner | 运行 CI、构建镜像。PR 还检查标题并用刚构建的镜像运行 IT-01 至 IT-12。 |
| 推送到 `develop`，含部署相关改动 | `staging` | 上传源码，在 dev 主机构建，运行迁移和演示种子，激活后验证正式登录并执行集成测试。 |
| 推送到 `main`，含部署相关改动 | `production` | dev 构建本次 main 提交的不可变镜像包。通过生产环境审批后，runner 通过 SSH 将镜像包及该提交的部署文件交给生产。 |
| 从 `main` 手动运行 **Roll back production** | `production` | 经审批重新部署指定版本以前在生产使用的镜像，检查四个 API 的版本。 |

推送到 `develop` 或 `main` 时，GitHub 只启动 `CI and deployment`。它在同一提交上调用公共 CI 一次，依次完成仓库检查、离线发布包测试、API 与 Web 镜像构建和 Nginx 路由验收。完整 CI 成功后才判断此次改动是否需要发布。`develop` 随后部署到 staging，`main` 随后在 dev 准备正式镜像并经过生产审批。任一前置检查失败或运行取消都会阻止本次部署。其他分支推送及 PR 继续运行独立 CI。

只涉及 Markdown、`docs/` 内文件或根目录 PDF、DOCX、PPTX 的推送会跳过部署。普通 CI 仍会运行。staging 的部署和集成测试在同一个 job、同一个 `campus-resource-staging` 并发组内，生产部署和手动回退共用 `campus-resource-production`。[CI](../.github/workflows/ci.yml) · [部署工作流](../.github/workflows/deploy-staging.yml) · [回退工作流](../.github/workflows/rollback.yml)

## 主机切换记录（2026-12-11）

| 检查 | 已核实的结果 |
| --- | --- |
| 代码基线 | 2026-12-11 从 `origin` 获取 `develop`，以 `origin/develop` 的 `d08f4f4` 为初次同步和本地完整检查基线，在独立工作分支 `codex/deployment-host-cutover` 开发部署配置。 |
| SSH 与容器运行环境 | 两台新主机分别通过专用 SSH 密钥登录和严格主机密钥检查。两台均已安装 Docker Engine 29.1.3 与 Compose 2.40.3。 |
| 环境边界 | GitHub 将 `staging` 限定为 `develop`，将 `production` 限定为 `main`。两台主机初始化时使用 8080，现已逐台核实服务器私有 `.env` 配置为 `127.0.0.1:80`，文件权限为 `600`。首次部署的运行态端口由健康检查另行验证。 |
| 本地验证 | 在 `develop` 基线 `d08f4f4` 运行 `bash scripts/check.sh` 通过，覆盖 PostgreSQL/HTTP 集成、Vue 类型检查和生产构建。切换分支另通过部署镜像脚本测试和 Compose 配置校验。 |
| 首次部署 | 测试环境以切换后的 GitHub Actions 部署任务和新主机的 `current` SHA 验收。生产环境等待工作流与应用代码经评审合入 `main`，首次发布及业务验收待验证。 |

## 主机与私有配置

两台主机使用 Linux/amd64、Docker Compose、Bash、Python 3.8+、curl、SSH 和 tar。生产部署锁使用 Linux 的 `flock`。dev 负责访问基础镜像、PyPI 和 npm。生产只需接受来自 runner 的 SSH 连接，并保留镜像包和独立的 PostgreSQL 卷。

首次激活会生成私有配置，也可以预先在对应主机运行以下命令之一。配置保存在 `$HOME/campus-resource-<环境>/.env`，权限为 `0600`。已有部署会保留数据库连接、凭据和端口，补齐新增项。已有 `current` 时遗失配置应先恢复原文件。[初始化脚本](../scripts/init-staging-env.sh) · [本地配置示例](../.env.example)

```bash
DEPLOY_ENVIRONMENT=staging bash scripts/init-staging-env.sh
# 在生产主机单独初始化时使用
DEPLOY_ENVIRONMENT=production bash scripts/init-staging-env.sh
```

| 主机私有配置 | 用途 |
| --- | --- |
| `POSTGRES_PASSWORD`、`D_DATABASE_URL`、`M1_DATABASE_URL`、`M2_DATABASE_URL`、`M3_DATABASE_URL` | 部署阶段为内置 PostgreSQL 配置每服务专属角色和 schema。运行中的服务只接收自己的连接。 |
| `M2_MIGRATION_DATABASE_URL` | 受管数据库自动使用 `campus_m2_migrator` 运行 Alembic，其建 schema 权限仅用于独立迁移容器。M2 API 与 worker 使用 `M2_DATABASE_URL`。自管数据库由其维护者配置角色、授权和 URL。若迁移 URL 为空，迁移使用运行时 URL，该账号须具备迁移所需权限。M2 连接使用 `postgresql+psycopg://`。 |
| `D_BASE_URL`、`M1_BASE_URL`、`D_IDENTITY_URL` | 容器间使用服务名访问 D 与 M1。 |
| `D_M1_TOKEN`、`D_M2_TOKEN`、`D_M3_TOKEN`、`M1_M2_TOKEN`、`M3_M1_TOKEN`、`M1_CHECKIN_SECRET` | 分别配置服务调用和签到签名。M1 的 `D_NOTIFICATION_TOKEN`、`D_AUDIT_TOKEN` 使用 `D_M1_TOKEN` 的值。 |
| `D_DEMO_PASSWORD`、`D_BOOTSTRAP_ADMIN_PASSWORD` | staging 演示账号密码和首次管理员密码。正式种子对已存在的账号保留原密码，既有环境升级时沿用原凭据。 |
| `D_SMTP_HOST`、`D_SMTP_PORT`、`D_MAIL_FROM` | 默认 SMTP 地址 `mailpit:1025`，默认发件人为 `campus@example.invalid`。staging 与生产配置均使用 Mailpit，演示使用合成数据。 |
| `D_PUBLIC_BASE_URL`、`D_WORKER_INTERVAL_SECONDS` | D-03 将 Web 入口前缀用于邮件内的详情链接，留空时保留相对路径。邮件 worker 默认每 10 秒轮询，可配置正整数秒数。 |
| `STAGING_WEB_BIND_ADDRESS`、`STAGING_WEB_PORT` | 两台主机均使用这两个配置名，默认将 Web 绑定到 `127.0.0.1:80`，外部访问经反向代理或 SSH 隧道。 |

Web 在 `/mailpit/` 提供演示收件箱。Mailpit 的 SMTP 1025 与网页 8025 只在容器网络内开放。Nginx 将 `/api/m2/v1/` 原样转发到 `m2-api:3102`，对浏览器屏蔽 `/internal/`。四个 API 的宿主机端口绑定回环地址。[部署 Compose](../compose.staging.yaml) · [Nginx 配置](../docker/nginx.conf)

## GitHub 环境与审批

在仓库 Environments 中将 `staging` 绑定 `develop`，将 `production` 绑定 `main`。分别配置下列环境 Secrets。

| 用途 | `staging`（仅 `develop`） | `production`（仅 `main`） |
| --- | --- | --- |
| SSH 外部地址 | `STAGING_SSH_HOST` | `PRODUCTION_SSH_HOST` |
| 部署用户名 | `STAGING_SSH_USER` | `PRODUCTION_SSH_USER` |
| 完整多行部署私钥 | `STAGING_SSH_PRIVATE_KEY` | `PRODUCTION_SSH_PRIVATE_KEY` |
| 已核验的 OpenSSH 主机公钥行 | `STAGING_SSH_KNOWN_HOSTS` | `PRODUCTION_SSH_KNOWN_HOSTS` |
| SSH 端口，默认 22 | `STAGING_SSH_PORT` | `PRODUCTION_SSH_PORT` |

更换密钥时分别生成 Ed25519 部署密钥，将公钥加入对应部署用户的 `authorized_keys`。通过服务器控制台等可信渠道读取主机指纹，核对 `ssh-keyscan` 输出后再保存完整的 `known_hosts` 行。主机名须与对应的 SSH 地址一致，非默认端口采用 `[主机]:端口` 格式。工作流以 `BatchMode=yes`、`IdentitiesOnly=yes` 和 `StrictHostKeyChecking=yes` 连接。

共享 staging 的演示密码只在服务器原有的 D 容器中使用。隔离测试由 dev 主机生成一次性账号密码和服务令牌，无需在 GitHub 设置 `STAGING_BASE_URL` 或 `D_DEMO_PASSWORD`。dev 还需 GNU `timeout` 和支持 `!override` 的 Docker Compose 2.24.4 或更高版本。生产只使用 `prod` 种子及私有的首次管理员密码。

生产发布经理和另一组代表应加入 `production` 的 Required reviewers。GitHub 原生环境规则允许任一名指定审核人批准。需要两名人员参与时，在发布 PR 与环境审批中分别记录两人的审核。正常部署和手动回退在连接生产主机前均检查环境是否配置有效审核人，并检查本次工作流是否有该环境的人为批准记录。缺少规则、批准记录或读取权限会使工作流失败。[生产审批检查](../scripts/deploy-check-production-review.sh) · [GitHub 环境审核规则](https://docs.github.com/en/rest/deployments/environments#get-an-environment)

2026-12-11 只读核对时，production 的 Required reviewers 人数为 0。当前审批检查会在连接生产主机前停止。首次发布前需由仓库管理员设置审核人，并由指定审核人批准本次发布。

## 构建、激活与验收

1. main 通过仓库检查后，用 Actions REST 返回的 run ID 关联一次 develop 上的 `Build main images on dev`。构建任务从父运行取得原始 main SHA，检查 main 历史并上传该提交的 Git 归档，以只在 develop 可用的 staging SSH 凭据连接 dev。构建目录和缓存位于 `$HOME/campus-resource-main-builds/`。构建工作流不会激活 staging。生产资料只含基础 Compose、激活和校验脚本、数据库预置及 Dockerfile；每个文件与 main 的 Git 对象校验，Web 源码和 staging 静态层均留在 dev。生产只消费本次关联运行的 artifact，且构建工作流定义须与经审核的 main 内容相同。基础 API 和 Web 为生产构建，同一 SHA 优先复用已构建镜像 ID。首次构建写入 UTC 时间、SHA 及版本标签、发布 PR 版本或 `dev`；复用时保留原版本字符串。staging 另挂载专用静态目录。[构建工作流](../.github/workflows/build-production.yml) · [构建脚本](../scripts/build-dev-images.sh)
2. 激活先校验 Compose、准备 Mailpit 镜像，启动或复用 PostgreSQL。内置数据库预置角色后，独立容器依次执行 D、M1、M2、M3 迁移，再执行 `python -m services.d.seed --profile demo`（staging）或 `--profile prod`（生产）。准备、迁移或种子失败会停止切换，原应用继续运行。此前已提交的数据库变更仍会保留。[激活脚本](../scripts/activate-staging.sh) · [角色与 schema 准备](../docker/provision-service-databases.py)
3. 新应用启动后检查四个 API 的健康状态，核对各自 `/version` 返回的 `gitSha`，再检查 PostgreSQL、Web、M1 scheduler 和该版本声明的 worker。D worker 检查进程和通知投递表可读，M2 worker 检查进程。健康检查通过后原子更新 `current` 并写入 `deployments.log`。新应用启动或检查失败时会尝试恢复上版应用。[部署 Compose](../compose.staging.yaml) · [激活与恢复](../scripts/activate-staging.sh)
4. staging 激活后，通过共享 Web 网关登录，读取本人的预约、申请和报修数据，验证退出后旧令牌失效。若旧任务发现更新版本已部署且健康，跳过本次部署和联测。若无法确认该更新版本健康，任务失败并保留当前版本。[正式账号验证](../scripts/verify-staging-test-accounts.py)
5. 同一部署任务通过 [`--run-integration`](../scripts/deploy-staging-upload.sh) 比对当前版本，再在 dev 主机该提交的目录内运行 `python3 tests/integration/run.py --release-sha "$GITHUB_SHA"`。使用同版本服务镜像和独立数据库、端口、邮件及凭据。停服务、停账号和推进业务时钟只发生在该临时项目内。任一场景失败、脚本缺失或清理失败均使任务失败，保留共享 staging 的已激活版本供排查。[复跑方法和逐项断言](../tests/integration/README.md)

验收时保存 Actions 链接、环境、UTC 时间和目标提交 SHA。在对应主机可查看当前 SHA 和四个运行中 API 的版本。以下示例使用默认回环端口，生产主机将目录名改为 `campus-resource-production`。

```bash
basename "$(readlink -f "$HOME/campus-resource-staging/current")"
for port in 3101 3102 3103 3104; do
  curl --fail --silent --show-error "http://127.0.0.1:$port/version"
  printf '\n'
done
```

生产在 `$HOME/campus-resource-production/releases/<SHA>/` 保留 `release.json`、`images.tar.gz` 和部署源文件。清单含 main SHA、API/Web/PostgreSQL/Mailpit 四种镜像的 Docker 内容 ID、归档 SHA-256。校验通过后按本地 ID 建立 Compose 标签，运行迁移和健康检查。用 `python3 scripts/production-bundle.py verify <SHA> <发布目录>` 可离线复核交付物。备份对应发布目录与 `deployments.log`，即使 Actions artifact 过期仍可回退。镜像导出与生产离线导入的隔离回归可在有 Docker 的本机执行 `python3 scripts/test-offline-release.py`。[离线校验工具](../scripts/production-bundle.py)

Docker 29 导出 Mailpit 时可能在 `index.json` 中附带构建证明。E-06 离线校验先核对四个运行镜像，再检查 Docker 证明的 `subject` 是否指向已验证的镜像清单，并核对空配置和 in-toto 层的类型、摘要、大小。附件只参与归档完整性检查，Compose 标签仍由四个运行镜像生成。

## 开发站的公开角色演示

在包含本变更的版本中，打开开发站 `/test`，点任意演示账号即可进入业务页面。普通 HTTP 可用。所有访问者共用一份持久化演示数据，例如学生报修后，另一台设备上的调度员可以接单。

| 入口 | 数据及身份 |
| --- | --- |
| staging 主站 `/` | 继续使用现有 staging 数据库、账号和正常登录流程。 |
| 同一 staging 站点下的 `/test` | 使用专供公开测试的一份演示数据，14 个合成账号覆盖十种角色。所有人的操作都写入这一份演示数据。 |

公开页面走专用演示服务。普通 D 身份模块、原有数据库和账号继续留在主站。历史版本的受邀入口见 [PR #33](https://github.com/FDU-Group16/Project1/pull/33)。[账号与权限](staging-demo-roles.md)

## 生产版本回退

1. 在 GitHub Actions 选择 **Roll back production → Run workflow**，分支选 `main`，在 `target_tag` 填入已发布的版本，如 `v1.0.0`。目标须为 `vX.Y.Z` 格式，指向 `main` 历史中的提交。
2. 审批通过后，受信 main 控制脚本核对 `deployments.log` 的成功记录，读取目标发布目录中保存的镜像包和清单并校验。旧发布若只有 `images.env`，须在生产本机能按原 GHCR 包名和 digest 定位全部三个镜像；历史 Compose 如声明 Mailpit，还须保有其本地镜像。记录不全或缓存缺失时停止，先从可信备份恢复历史制品。
3. 控制脚本用 `--rollback` 切换到目标 SHA，验收四个 API 的 `gitSha`。生产回退仅恢复已发布的应用，保留数据库和数据，跳过迁移与种子。历史镜像须能读取现有 schema。[回退工作流](../.github/workflows/rollback.yml) · [回退校验](../scripts/deploy-rollback-images.sh)
4. 演练 `v1.0.1 → v1.0.0` 时，在 `docs/releases/v1.0.0.md` 记录审批人、时间、工作流链接、两个标签的提交及回退后四个 `/version` 的结果。部署后才创建标签的历史镜像可能仍显示构建时的版本字符串，生产回退以目标 SHA 验收。
