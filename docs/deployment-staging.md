# GitHub Actions 测试与生产部署

两台主机分别对应 GitHub 的 `staging` 和 `production` 环境。仓库的生产分支名是 `main`。部署工作流随应用提交进入相应分支后生效。

| GitHub 事件 | 工作流 | 目标 | 执行内容 |
| --- | --- | --- | --- |
| PR 新建、重开或更新，或推送到 `m1`、`m2`、`m3`、`m3-develop`、`codex/**` | [CI](../.github/workflows/ci.yml) | GitHub runner | 运行检查，构建 API 和 Web 镜像 |
| 推送到 `develop`，含非文档改动 | [Deployment](../.github/workflows/deploy-staging.yml) | dev 主机，`staging` | 检查通过后传输源码，在 dev 构建并部署 |
| 推送到 `main`，含非文档改动 | [Deployment](../.github/workflows/deploy-staging.yml) | master 主机，`production` | 检查、发布镜像、部署该次提交 |

文档范围包括任意目录的 `.md` 文件、任意 `docs/` 目录内的文件（含报告配图和原型），以及仓库根目录的 `.pdf`、`.docx`、`.pptx` 文件。仅修改这些文件时跳过整条部署工作流。同一次推送若还修改了业务代码、Compose 配置或 `docker/staging-postgres-image.txt` 等部署输入，则照常检查并部署。纯文档 PR 仍运行普通 CI。

生产环境的 `Deployment` 按 `Validate release`、`Publish checked images`、`Deploy to staging/production` 的顺序执行。同一环境的激活和回退按环境锁串行执行。PR 可以同时有分支推送和 PR 两种检查记录。[CI 触发策略的历史记录](tasks/2026-10-22-ci-triggers.md)

## 主机切换记录（2026-12-11）

| 检查 | 已核实的结果 |
| --- | --- |
| 代码基线 | 2026-12-11 从 `origin` 获取 `develop`，以 `origin/develop` 的 `d08f4f4` 为初次同步和本地完整检查基线，在独立工作分支 `codex/deployment-host-cutover` 开发部署配置。 |
| SSH 与容器运行环境 | 两台新主机分别通过专用 SSH 密钥登录和严格主机密钥检查。两台均已安装 Docker Engine 29.1.3 与 Compose 2.40.3。 |
| 环境边界 | GitHub 将 `staging` 限定为 `develop`，将 `production` 限定为 `main`。两台主机初始化时使用 8080，现已逐台核实服务器私有 `.env` 配置为 `127.0.0.1:80`，文件权限为 `600`。首次部署的运行态端口由健康检查另行验证。 |
| 本地验证 | 在 `develop` 基线 `d08f4f4` 运行 `bash scripts/check.sh` 通过，覆盖 PostgreSQL/HTTP 集成、Vue 类型检查和生产构建。切换分支另通过部署镜像脚本测试和 Compose 配置校验。 |
| 首次部署 | 测试环境以切换后的 GitHub Actions 部署任务和新主机的 `current` SHA 验收。生产环境等待工作流与应用代码经评审合入 `main`，首次发布及业务验收待验证。 |

## 服务器准备

1. 目标主机须能运行 `linux/amd64` 镜像。部署用户须能执行 Docker 和 Compose，系统需有 SSH、`curl`、`tar`、`openssl` 和 Python 3.8 或以上版本（用于初始化私有配置）。允许 GitHub runner 连接 SSH，并允许主机通过 HTTPS 访问 GHCR 及重定向的镜像层下载地址。
2. 在对应主机上以部署用户运行以下两条命令中的一条。初始化脚本在 `$HOME/campus-resource-<环境>/.env` 生成该环境的私有配置，文件权限为 `600`。激活新版本也会运行此脚本，为旧配置补齐缺项，保留已设置的数据库连接、端口和机密。[初始化脚本](../scripts/init-staging-env.sh)

   ```bash
   # dev 主机
   DEPLOY_ENVIRONMENT=staging bash scripts/init-staging-env.sh

   # master 主机
   DEPLOY_ENVIRONMENT=production bash scripts/init-staging-env.sh
   ```

3. 两台主机的 Web 都沿用 `STAGING_WEB_BIND_ADDRESS` 和 `STAGING_WEB_PORT` 配置名，默认通过 SSH 隧道或本机反向代理访问 `127.0.0.1:80`。首次初始化可用 `STAGING_WEB_PORT` 指定其他端口。对已有环境，只需在服务器私有 `.env` 更新该项，下一次激活时由 Compose 应用。API 的 `3101–3104` 端口只绑定回环地址，PostgreSQL 仅在 Compose 网络内可达。Web 的 Nginx 转发 M1、D、M2 和 M3 的公开业务请求，其中 `/api/m2/v1/` 的路径原样传到 `m2-api:3102`。对外域名、TLS 及访问控制需按环境单独配置。[Nginx 配置](../docker/nginx.conf) · [Compose 配置](../compose.staging.yaml)

4. M2 API 和 `m2-worker` 共用 `M2_DATABASE_URL`，格式为 `postgresql+psycopg://<角色>:<编码后的密码>@<主机>:<端口>/<数据库>`。使用已有数据库时，先将其专用连接写入服务器私有 `.env`。新环境生成的 URL 指向 `postgres:5432/campus`；数据库负责人需按该凭据预置 `campus_m2` 登录角色和归它所有的 `m2` 模式，核验该角色能执行 M2 的迁移。现有预置脚本只处理 M1、D 和可选的 M3。[M2 连接配置](../services/m2/db.py) · [数据库预置脚本](../scripts/provision-databases.py)

| 私有 `.env` 配置 | 用途 |
| --- | --- |
| `D_BASE_URL`、`M1_BASE_URL` | M2 API 和 worker 默认通过 Compose 服务名访问 D 和 M1。 |
| `D_M1_TOKEN`、`D_M2_TOKEN`、`D_M3_TOKEN`、`M1_M2_TOKEN` | 按调用方隔离凭据。M1 的 `D_NOTIFICATION_TOKEN`、`D_AUDIT_TOKEN` 与 `D_M1_TOKEN` 共用值，旧配置有冲突时需由维护者核对。 |
| `D_DEMO_PASSWORD`、`D_BOOTSTRAP_ADMIN_PASSWORD` | 分别为演示账号和管理员初始化保留独立的随机密码。 |
| `D_SMTP_HOST`、`D_SMTP_PORT`、`D_MAIL_FROM` | 默认通过 Compose 内部的 `mailpit:1025` 接收演示邮件，发件地址为 `campus@example.invalid`。 |

在 Web 入口打开 `/mailpit/` 查看演示收件箱，只投递合成邮件。Nginx 代理 Mailpit 的 8025 网页端口；SMTP 1025 和网页 8025 都仅在 Compose 网络内监听。首次部署需能获取 Compose 锁定的 Mailpit 镜像。[环境变量样例](../.env.example)

## GitHub 环境与 SSH 凭据

在 Settings → Environments 中分别设置分支规则及环境 Secrets。每个环境使用自己的部署密钥和主机公钥。

| 用途 | `staging`（仅 `develop`） | `production`（仅 `main`） |
| --- | --- | --- |
| SSH 外部地址 | `STAGING_SSH_HOST` | `PRODUCTION_SSH_HOST` |
| 部署用户名 | `STAGING_SSH_USER` | `PRODUCTION_SSH_USER` |
| 完整多行部署私钥 | `STAGING_SSH_PRIVATE_KEY` | `PRODUCTION_SSH_PRIVATE_KEY` |
| 已核验的 OpenSSH 主机公钥行 | `STAGING_SSH_KNOWN_HOSTS` | `PRODUCTION_SSH_KNOWN_HOSTS` |
| SSH 端口，默认 22 | `STAGING_SSH_PORT` | `PRODUCTION_SSH_PORT` |

更换密钥时分别生成 Ed25519 部署密钥，将公钥加入对应部署用户的 `authorized_keys`。通过服务器控制台等可信渠道读取主机指纹，核对 `ssh-keyscan` 输出后再保存完整的 `known_hosts` 行。主机名须与对应的 SSH 地址一致，非默认端口采用 `[主机]:端口` 格式。工作流以 `BatchMode=yes`、`IdentitiesOnly=yes` 和 `StrictHostKeyChecking=yes` 连接。

仅 `develop` 的部署读取可选的 `STAGING_TEST_ACCOUNTS_JSON`；留空会跳过测试账号初始化。生产激活会强制给 D 服务设置 `APP_ENV=production` 和 `D_TEST_ACCOUNTS_ENABLED=0`，健康检查会读取容器内的实际值。[测试账号部署说明](deployment-test-accounts.md)

## 镜像发布、健康检查与回退

在测试环境，GitHub 在 CI 通过后通过 SSH 上传该提交的源码。dev 按顺序构建 API 和 Web，复用本机 Docker 构建缓存，并按固定 digest 获取 PostgreSQL。首次构建需要访问基础镜像、PyPI 和 npm。构建成功后沿用现有激活与健康检查流程。[dev 构建脚本](../scripts/build-dev-images.sh)

在生产环境，GitHub runner 使用该次运行的 `GITHUB_TOKEN` 发布 API、Web 和固定版本的 PostgreSQL 镜像。发布任务需要 `packages: write`，部署任务需要 `packages: read`。如果已有包未继承仓库访问权限，包维护者需授予当前仓库相应的 Actions 权限。API 与 Web 使用完整提交 SHA 标记，四个 API 服务复用同一镜像。普通 CI 和部署分别使用 `ci-api/ci-web`、`staging-api/staging-web` 构建缓存。[PostgreSQL 上游 digest](../docker/staging-postgres-image.txt) · [镜像复用记录](tasks/2026-10-22-image-reuse.md)

API 镜像在构建时写入 `GIT_SHA`、UTC 构建时间 `BUILT_AT` 和 `APP_VERSION`。可在主机访问四个 API 的 `/version`，核对 `gitSha`、`builtAt` 和 `version`。staging 使用 `dev`；生产构建优先采用该提交已有的版本标签，发布标签稍后创建时从已合并的 `release(infra): vX.Y.Z […]` PR 标题读取版本，其余提交使用 `dev`。[部署工作流](../.github/workflows/deploy-staging.yml)

生产工作流从本次运行的 artifact 读取三个不可变镜像 digest，再经 SSH 把该提交的 `git archive` 和 `images.env` 上传到 `$HOME/campus-resource-<环境>/releases/<提交 SHA>`。主机只拉取缺少的 digest，拉取凭据经 SSH 标准输入传递并保存于临时 Docker 配置目录，脚本退出时清理。[上传脚本](../scripts/deploy-staging-upload.sh) · [镜像拉取脚本](../scripts/pull-staging-images.sh)

采用 GHCR 发布镜像的主机可在 `/etc/project1/ghcr-pull-mirror` 写入一行专属镜像域名（纯主机名），由部署用户读取。主机先复用本地缓存，再按 GHCR 原仓库路径和同一 digest 匿名拉取。镜像服务缺少该包或 digest 时，主机会从官方 GHCR 拉取缺项。PostgreSQL 缺项还会使用匿名 Docker Hub 加速配置，按仓库锁定的上游 digest 尽力预取公共层；发布使用的 PostgreSQL 镜像仍须匹配本次 GHCR digest。只有官方 GHCR 登录使用 GitHub 令牌。省略该文件即可全程使用官方源；发布目标始终是 GHCR。

镜像就绪后，脚本用 `docker compose up --no-build --pull never` 激活应用，检查 PostgreSQL、四个 API、Web 首页以及经 Web 转发的 M3 context 接口，通过后才更新该环境的 `current` 链接。部署失败时，脚本尝试恢复上一版应用；首次部署失败时会停止该次启动的服务。应用回退保留 PostgreSQL 数据卷，数据库迁移和数据恢复须单独核验。M3 配置了数据库连接时，会在服务启动前运行迁移。[激活与回退脚本](../scripts/activate-staging.sh) · [API 启动脚本](../scripts/start-api.sh)

验收时，在 Actions 中核对目标环境与提交 SHA，再在该主机核对 `current` 指向的发布版本。以下为测试环境示例，生产主机将目录后缀改为 `production`。业务验收另需检查对应环境的身份、数据库和业务流程。

```bash
basename "$(readlink -f "$HOME/campus-resource-staging/current")"
curl --fail --silent --output /dev/null http://127.0.0.1/
```
