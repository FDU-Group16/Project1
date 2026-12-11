# GitHub Actions 测试与生产部署

| 事件 | 目标 | 执行内容 |
| --- | --- | --- |
| 任意分支推送或 PR | GitHub runner | 运行 CI、构建镜像。PR 额外检查标题中的类型、范围和需求号。 |
| 推送到 `develop`，含部署相关改动 | `staging` | 上传源码，在 dev 主机构建，运行迁移和演示种子，激活后验证正式登录并执行集成测试。 |
| 推送到 `main`，含部署相关改动 | `production` | 在 runner 构建并发布镜像，经过生产环境审批，在生产主机部署该 SHA 的镜像。 |
| 从 `main` 手动运行 **Roll back production** | `production` | 经审批重新部署指定版本以前在生产使用的镜像，检查四个 API 的版本。 |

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

部署用户需能运行 Linux/amd64 镜像、Docker Compose、Bash、Python 3.8+、curl、SSH 和 tar。staging 首次构建需要访问基础镜像、PyPI 和 npm，生产拉取需要访问 GHCR。两台主机均需能取得固定版本 Mailpit 镜像。每个环境使用各自的数据库卷、主机目录和 SSH 凭据。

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

staging 的集成测试另需 `STAGING_BASE_URL`（runner 可访问的 Web 入口）和 `D_DEMO_PASSWORD`（与 staging 主机正式演示种子的密码一致）。机密仅通过对应环境注入。生产只使用 `prod` 种子及私有的首次管理员密码。

生产发布经理和另一组代表应加入 `production` 的 Required reviewers。GitHub 原生环境规则允许任一名指定审核人批准。需要两名人员参与时，在发布 PR 与环境审批中分别记录两人的审核。正常部署和手动回退在连接生产主机前均检查环境是否配置有效审核人，并检查本次工作流是否有该环境的人为批准记录。缺少规则、批准记录或读取权限会使工作流失败。[生产审批检查](../scripts/deploy-check-production-review.sh) · [GitHub 环境审核规则](https://docs.github.com/en/rest/deployments/environments#get-an-environment)

## 构建、激活与验收

1. 部署工作流先运行仓库检查、部署脚本测试和 Compose 校验。staging 上传目标 SHA 的源码并在主机构建。生产在 GitHub runner 发布 API、Web、PostgreSQL 三份不可变镜像引用，再把源码和记录上传到 `releases/<SHA>/`。四个 API 复用同一 API 镜像。构建注入 `GIT_SHA`、UTC 的 `BUILT_AT` 和 `APP_VERSION`。生产优先使用该提交已有的版本标签，首次发布尚未打标时从 `release(infra): vX.Y.Z [E-06]` 发布 PR 读取版本。staging 使用 `dev`。两环境各自构建，不能据此确认镜像 digest 相同。[staging 构建脚本](../scripts/build-dev-images.sh) · [镜像发布工作流](../.github/workflows/deploy-staging.yml)
2. 激活先校验 Compose、准备 Mailpit 镜像，启动或复用 PostgreSQL。内置数据库预置角色后，独立容器依次执行 D、M1、M2、M3 迁移，再执行 `python -m services.d.seed --profile demo`（staging）或 `--profile prod`（生产）。准备、迁移或种子失败会停止切换，原应用继续运行。此前已提交的数据库变更仍会保留。[激活脚本](../scripts/activate-staging.sh) · [角色与 schema 准备](../docker/provision-service-databases.py)
3. 新应用启动后检查四个 API 的健康状态，核对各自 `/version` 返回的 `gitSha`，再检查 PostgreSQL、Web、M1 scheduler 和该版本声明的 worker。D worker 检查进程和通知投递表可读，M2 worker 检查进程。健康检查通过后原子更新 `current` 并写入 `deployments.log`。新应用启动或检查失败时会尝试恢复上版应用。[部署 Compose](../compose.staging.yaml) · [激活与恢复](../scripts/activate-staging.sh)
4. staging 激活成功后，用正式 D-01 演示账号通过 Web 登录，检查身份、M3 业务接口、退出和会话撤销。仓库已有 `tests/integration/run.py` 时，同一 job 检查机密并运行 `uv run --frozen python tests/integration/run.py --base-url "$STAGING_BASE_URL"`。机密缺失、密码不一致或测试失败都会使工作流失败，staging 保持新版本以便排查。测试文件尚未交付时，日志会明确记录跳过，跨模块验收仍待执行。[正式账号验证](../scripts/verify-staging-test-accounts.py) · [部署入口](../scripts/deploy-staging-upload.sh)

验收时保存 Actions 链接、环境、UTC 时间和目标提交 SHA。在对应主机可查看当前 SHA 和四个运行中 API 的版本。以下示例使用默认回环端口，生产主机将目录名改为 `campus-resource-production`。

```bash
basename "$(readlink -f "$HOME/campus-resource-staging/current")"
for port in 3101 3102 3103 3104; do
  curl --fail --silent --show-error "http://127.0.0.1:$port/version"
  printf '\n'
done
```

采用 GHCR 发布镜像的主机可在 `/etc/project1/ghcr-pull-mirror` 写入一行专属镜像域名（纯主机名），由部署用户读取。主机先复用本地缓存，再按 GHCR 原仓库路径和同一 digest 匿名拉取。镜像服务缺少该包或 digest 时，主机会从官方 GHCR 拉取缺项。PostgreSQL 缺项还会使用匿名 Docker Hub 加速配置，按仓库锁定的上游 digest 尽力预取公共层。发布使用的 PostgreSQL 镜像仍须匹配本次 GHCR digest。只有官方 GHCR 登录使用 GitHub 令牌。省略该文件即可全程使用官方源。发布目标始终是 GHCR。

## 生产版本回退

1. 在 GitHub Actions 选择 **Roll back production → Run workflow**，分支选 `main`，在 `target_tag` 填入已发布的版本，如 `v1.0.0`。目标须为 `vX.Y.Z` 格式，指向 `main` 历史中的提交。
2. 审批通过后，工作流从生产 `deployments.log` 核对成功部署记录，从 `releases/<SHA>/images.env` 读取 API、Web、PostgreSQL 的三个原始 digest。保留这两份证据和对应发布目录。缺失记录、镜像名不符、可变标签或 digest 无效都会停止回退。控制脚本使用本次审核的 `main` 版本。
3. 复用或按 digest 拉取已发布镜像，以 `--rollback` 切换应用并验证四个 API 的 `gitSha` 均等于目标提交。整个过程保留数据库和数据，不执行迁移降级或种子。需要恢复数据库时由数据库负责人单独操作。历史镜像须能读取现有 schema。[回退工作流](../.github/workflows/rollback.yml) · [回退记录校验](../scripts/deploy-rollback-images.sh)
4. 演练 `v1.0.1 → v1.0.0` 时，在 `docs/releases/v1.0.0.md` 记录审批人、时间、工作流链接、两个标签的提交及回退后四个 `/version` 的结果。部署后才创建标签的历史镜像可能仍显示构建时的版本字符串，生产回退以目标 SHA 验收。
