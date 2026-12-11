# M1-B 今日任务卡（建议：chenye）

今天三张卡：M1B-1 仓库治理与部署基线 → M1B-2 基础设施与流水线（分两次合并）→ M1B-3 发布与回退。
横向职责（发布经理）：主持 15:25、16:00、16:35、17:35、18:10 五个合并窗口，按 `00-总控.md` §3 的顺序合并；每次合并后看 staging 部署结果，部署进行中不合并下一个。

---

## M1B-1 仓库治理与部署基线

- 时间：14:55–15:25，窗口 ① 由你主持
- 分支（agent 部分）：`ci/repo-governance`　评审：M3 组 1 人

人工事项（GitHub 网页上做，agent 做不了）：

1. Settings → Branches：`develop`、`main` 开启保护：必须经 PR、至少 1 个批准、必须通过 CI、禁止强推。**不要**勾选「Require branches to be up to date before merging」。
2. Settings → Environments：`production` 设置 Required reviewers（你 + 另一组 1 人）；`staging` 不需要审批；确认部署切换分支要求的 `PRODUCTION_SSH_*`、`STAGING_SSH_*` 机密已配置。
3. 为 `codex/deployment-host-cutover` 开 PR（请 M3 组 1 人评审）；请 M1-A 为 `m1` 分支上两个未合入的提交开 PR。
4. 窗口 ① 按顺序合并：BASE-0 → 部署切换 → m1 两个提交 → 脚手架。合并 BASE-0 后打标签 `req-baseline-v1.0`（命令见 `00-总控.md` §5）。
5. 窗口 ① 后给旧分支打归档标签并删除：

```bash
git fetch origin
for b in m1 m2 m3 m3-develop; do git tag "archive/$b-20261211" "origin/$b"; done
git push origin --tags
# 确认内容都已在 develop 或归档标签中后，在 GitHub 上删除这四个分支
```

发给 agent 的部分：

~~~text
通用约束（必须遵守）：
1. 仓库 FDU-Group16/Project1。在你自己的工作区，从最新 develop 新建本卡指定的分支；只修改本卡「允许修改」列出的路径；不改其他模块目录；跨服务只通过 HTTP 调用，不 import 其他服务的内部代码。
2. 不新增依赖：不改 pyproject.toml、uv.lock、apps/web/package.json、apps/web/package-lock.json。确实需要时先停下来问我。
3. 接口路径保持现有风格：D 与 M1 的公开接口是 /api/v1/…、内部接口是 /internal/v1/…；M2 是 /api/m2/v1/…；M3 是 /api/m3/v1/…。新接口的错误用 services/platform.py 的 Problem 与 install_errors（Problem Details：type、title、status、code、detail）。
4. 时间一律 UTC（RFC 3339，带 Z），时段半开 [开始, 结束)；"日期""开放时间"按 Asia/Shanghai 计算。
5. 需求以 docs/requirements/ 为准，错误码和中文提示语照抄需求文件；今天的接口约定见 docs/sprint/2026-12-11/00-总控.md §8。需求没写清的地方不要自行决定，列出来问我。
6. 测试用真实 PostgreSQL（bash scripts/check.sh 通过 scripts/test-business.py 启动 Docker 数据库），测试名包含验收编号（如 test_D_01_01_AC3_...）；不要 mock 被测逻辑；标「变异」的规则，临时破坏实现确认测试会失败，再恢复，并在总结中写明结果。
7. 不在代码、日志、测试数据中写入真实密码或令牌；令牌只从环境变量读取。
8. 先用不超过 10 行给出方案（改哪些文件、表或接口、测试清单），等我回复「可以」后再写代码。
9. 小步提交，提交信息格式「<type>(<scope>): <中文说明> [<需求号>]」，最后一行「AI-Assisted: <你的工具名>」。完成后运行 bash scripts/check.sh 并推送分支；不要合并，不要 force push；与他人分支冲突时停下来告诉我，由我手工解决。
10. 结束时给我：改动摘要、测试结果（含变异检查）、没完成或有疑问的地方。

任务卡 M1B-1：仓库协作配置（需求 E-02、E-03、E-04）。
1. 新建 .github/CODEOWNERS，按 docs/design/02-统一技术约定.md §14 的表格设置路径归属。GitHub 用户名我会告诉你：（在这里填六个人的 GitHub 用户名与代号对应）。
2. .github/workflows/ci.yml：push 触发改为所有分支（branches: ['**']），pull_request 保持不变；新增一个只在 pull_request 事件运行、很快结束的 job，检查 PR 标题符合正则 ^(feat|fix|docs|test|refactor|chore|ci|release)\((d|m1|m2|m3|web|infra|docs|ci)\): .+ \[[A-Z0-9-]+(, ?[A-Z0-9-]+)*\]$，不符合时失败并提示正确格式。
3. 其他文件不改。
验收：工作流 YAML 语法正确（能用 actionlint 就跑一下）；在一个测试 PR 上能看到标题检查 job。
允许修改：.github/CODEOWNERS、.github/workflows/ci.yml。
~~~

---

## M1B-2 基础设施与流水线

- 时间：第一部分 15:25–16:00（窗口 ②），第二部分 16:35–17:35（窗口 ④，等窗口 ③ 合并后开始）
- 分支：`infra/sprint-part1`、`infra/sprint-part2`　评审：M1-A + M3 组 1 人
- 依赖：部署切换已合入；第二部分依赖 D-01（种子）、D-03（`services.d.worker`）、M2 骨架（`services.m2.worker`、`services.m2.migrate`）

~~~text
通用约束（必须遵守）：
1. 仓库 FDU-Group16/Project1。在你自己的工作区，从最新 develop 新建本卡指定的分支；只修改本卡「允许修改」列出的路径；不改其他模块目录；跨服务只通过 HTTP 调用，不 import 其他服务的内部代码。
2. 不新增依赖：不改 pyproject.toml、uv.lock、apps/web/package.json、apps/web/package-lock.json。确实需要时先停下来问我。
3. 接口路径保持现有风格：D 与 M1 的公开接口是 /api/v1/…、内部接口是 /internal/v1/…；M2 是 /api/m2/v1/…；M3 是 /api/m3/v1/…。新接口的错误用 services/platform.py 的 Problem 与 install_errors（Problem Details：type、title、status、code、detail）。
4. 时间一律 UTC（RFC 3339，带 Z），时段半开 [开始, 结束)；"日期""开放时间"按 Asia/Shanghai 计算。
5. 需求以 docs/requirements/ 为准，错误码和中文提示语照抄需求文件；今天的接口约定见 docs/sprint/2026-12-11/00-总控.md §8。需求没写清的地方不要自行决定，列出来问我。
6. 测试用真实 PostgreSQL（bash scripts/check.sh 通过 scripts/test-business.py 启动 Docker 数据库），测试名包含验收编号（如 test_D_01_01_AC3_...）；不要 mock 被测逻辑；标「变异」的规则，临时破坏实现确认测试会失败，再恢复，并在总结中写明结果。
7. 不在代码、日志、测试数据中写入真实密码或令牌；令牌只从环境变量读取。
8. 先用不超过 10 行给出方案（改哪些文件、表或接口、测试清单），等我回复「可以」后再写代码。
9. 小步提交，提交信息格式「<type>(<scope>): <中文说明> [<需求号>]」，最后一行「AI-Assisted: <你的工具名>」。完成后运行 bash scripts/check.sh 并推送分支；不要合并，不要 force push；与他人分支冲突时停下来告诉我，由我手工解决。
10. 结束时给我：改动摘要、测试结果（含变异检查）、没完成或有疑问的地方。

任务卡 M1B-2：让 staging 一次部署覆盖全部进程，并把迁移、种子、集成测试和生产回退放进流水线（需求 E-05、E-06、E-07、E-08、E-11）。基线是已合入 develop 的部署切换（原 codex/deployment-host-cutover 分支）。先读 compose.yaml、compose.staging.yaml、docker/、.github/workflows/、scripts/activate-staging.sh、scripts/init-staging-env.sh、docs/deployment-staging.md。

第一部分（分支 infra/sprint-part1，16:00 前推送）：
1. apps/web/vite.config.ts 与 docker/nginx.conf 增加 /api/m2/v1/ → m2-api 的转发（原样转发，不去前缀）；继续不转发 /internal/。
2. compose.yaml 与 compose.staging.yaml 增加：
   - mailpit（axllent/mailpit，固定到一个具体版本标签，不用 latest）：SMTP 1025 只在内部网络；网页 8025 不直接暴露公网，经 Nginx 的 /mailpit/ 提供给演示（Mailpit 设置相应的 webroot），只放合成数据；
   - m2-worker（与 API 同一镜像，命令 python -m services.m2.worker，M2-A 在窗口 ② 提供该模块）；
   - m1-scheduler：确认 m1 分支合入后已存在（python -m services.m1.scheduler），没有就加上。
3. 环境变量与机密：在 .env.example 列出、在 scripts/init-staging-env.sh 中生成随机值：D_M2_TOKEN、D_M3_TOKEN、M1_M2_TOKEN（M1 与 M2 两侧同名同值）、D_DEMO_PASSWORD、D_BOOTSTRAP_ADMIN_PASSWORD、D_SMTP_HOST=mailpit、D_SMTP_PORT=1025、D_MAIL_FROM；M1 的 D_NOTIFICATION_TOKEN、D_AUDIT_TOKEN 设为与 D_M1_TOKEN 相同的值；M2 需要 D_BASE_URL、M1_BASE_URL、M2_DATABASE_URL；M3 需要 D_M3_TOKEN。镜像构建时把 GIT_SHA、BUILT_AT 作为 build arg 写进环境变量，APP_VERSION 在打标签发布时设为标签名，/version 能显示。

第二部分（分支 infra/sprint-part2，窗口 ③ 合并后开始，17:35 前推送）：
4. compose 增加 d-worker（命令 python -m services.d.worker，由 D-03 提供）。
5. 部署激活脚本：启动新版本 API 容器之前，依次执行 python -m services.d.migrate、python -m services.m1.migrate、python -m services.m2.migrate、python -m services.m3.migrate；staging 随后执行 python -m services.d.seed --profile demo，生产执行 python -m services.d.seed --profile prod；任何一步失败都停止部署、保留旧版本。删除部署流程中对临时测试账号脚本的调用（D-01 正式实现后由种子代替）。
6. 部署工作流：staging 部署成功后，在同一个并发组内运行集成测试 python tests/integration/run.py --base-url "$STAGING_BASE_URL"（M3-A 在窗口 ⑤ 提供；文件不存在时跳过并打印提示），读取 STAGING_BASE_URL 与 D_DEMO_PASSWORD 机密；失败则工作流失败。
7. 新增 .github/workflows/rollback.yml：workflow_dispatch，输入目标版本标签（如 v1.0.0），把该标签对应提交已发布的镜像重新部署到 production，复用现有部署脚本，并使用 production 环境（需要人工审批）；部署后检查 /version 的 gitSha 与目标一致。
8. 确认 main 分支推送触发生产部署时使用 production 环境（人工审批），部署后检查四个服务的 /version。
9. 更新 docs/deployment-staging.md：环境变量清单、部署步骤、Mailpit 访问方式、回退方法。

验收：docker compose config 通过；scripts/test-staging-images.py 等现有部署测试通过；本地 docker compose up 后 /api/m2/v1/ 可达、Mailpit 网页可打开；工作流 YAML 语法正确。
允许修改：compose*.yaml、docker/、apps/web/vite.config.ts、.github/workflows/、scripts/activate-*.sh、scripts/deploy-*.sh、scripts/init-staging-env.sh、scripts/pull-staging-images.sh、scripts/test-staging-images.py、.env.example、docs/deployment-staging.md。
不要改：services/ 下的任何业务代码。
~~~

---

## M1B-3 发布与回退

- 时间：18:10–18:30（窗口 ⑤ 合并、staging 集成测试通过之后）

人工步骤：

1. 开 PR `develop → main`，标题 `release(infra): v1.0.0 [E-06]`，正文列出今天合并的 PR 与需求号（可以让 agent 按下面的提示生成）。另一组 1 人批准后合并。
2. 生产部署在 production 环境审批处暂停 → 你和另一位审批人批准 → 部署完成后检查生产 `/version` 的 gitSha。
3. 打标签并建 Release：

```bash
git fetch origin && git tag -a v1.0.0 -m "首个生产版本（12/11 冲刺）" origin/main
git push origin v1.0.0
```

4. 回退演练：做一个可见的小改动（例如页脚显示的版本文字）走 PR 合入 develop → 发布到 main 并打标签 `v1.0.1` → 运行 `rollback` 工作流回到 `v1.0.0` → 用生产 `/version` 证明已回退。
5. 把过程写进 `docs/releases/v1.0.0.md`，走 PR 合入。

发给 agent 的发布记录提示：

~~~text
任务：生成发布记录 docs/releases/v1.0.0.md（需求 E-02、E-06）。只新建这一个文件，不改其他文件；不要合并、不要推送到 main。
内容：版本号、main 上的提交 SHA、发布时间（北京时间）；从标签 req-baseline-v1.0 到当前 main 之间合并的 PR 标题与需求号（按 D、M1、M2、M3、infra、docs 分组，用 git log --merges 获取）；各服务今天新增的迁移文件清单（services/*/migrations/）；「审批人」「回退演练记录（v1.0.1 → v1.0.0，时间、工作流链接、/version 结果）」两节留空，由我填写。
提交信息：docs(infra): v1.0.0 发布记录 [E-06]，最后一行 AI-Assisted: <你的工具名>。
~~~
