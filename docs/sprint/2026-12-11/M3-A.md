# M3-A 今日任务卡（建议：Suzuran）

今天三张卡：M3A-1 D-01 正式身份与权限 → M3A-2 D-01 管理页与审计接入 → M3A-3 跨模块集成测试。
横向职责（测试与质量）：评审时抽查别人 PR 里的「变异检查」是否真的做过；18:10 前让集成测试在 staging 跑通。

**M3A-1 是今天的关键路径**：所有模块的登录都依赖它。16:05 检查点时如果还推不出 PR，马上喊 M3-B 和 M1-B 帮忙。

---

## M3A-1 D-01 正式身份与权限

- 时间：14:55 出方案，15:25–16:30 实现，窗口 ③ **第一个**合并
- 分支：`feat/d-D01-identity`　评审：M1-A（D 公共层与契约）+ M2-A（迁移）+ M2 组 1 人
- 依赖：脚手架（`services/d/identity/` 已建好并注册）
- 开工 30 分钟内先单独推送一次只含 `003_identity.sql` 的提交，把分支名告诉 M3-B（D-03 本地测试要用 users 表）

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

任务卡 M3A-1：把临时测试账号（services/d/test_accounts/）升级为正式 D-01 身份与权限（需求 D-01-01、D-01-02、D-01-03、D-01-04 接口、D-01-06 接口、D-01-08、D-01-09、D-01-10；见 docs/requirements/D-公共层.md 与 docs/requirements/00-需求说明与模板.md §6）。代码放在 services/d/identity/（脚手架已注册 router），复用 test_accounts 中的密码哈希、会话、限速实现，沿用 D 的 psycopg + SQL 迁移写法。这是今天的关键路径：先保证登录、/me、退出、种子可用，再做管理接口。

兼容要求（必须）：/api/v1/auth/login、/api/v1/auth/me、/api/v1/auth/logout、/api/v1/auth/context、/api/v1/repair-technicians 的路径、请求和响应字段与现有 test_accounts 完全一致，只允许新增字段（username、userType、departmentName、roles、sessionExpiresAt）；/context 改为返回 {"mode": "password"}。M1、M3、Web 不改代码就能接入。

请完成：
1. 迁移 services/d/migrations/003_identity.sql（编号已预留；不得修改或删除 001、002）：departments、users（username 唯一且小写、display_name、user_type、department_id、email、status、password_salt、password_hash、password_iterations、created_at、updated_at）、roles（code、name、description、builtin）、role_permissions、user_roles、sessions（token_digest、user_id、created_at、expires_at、revoked_at）、login_limits。先单独提交并推送这个迁移。
2. 登录与会话：PBKDF2-HMAC-SHA256、600000 次迭代、32 字节独立盐、常量时间比较；令牌 32 字节随机，库中只存 SHA-256 摘要；会话绝对有效期 120 分钟（D_SESSION_TTL_MINUTES）；限速按 D-01-01-R3（同一用户名 15 分钟失败 5 次锁 15 分钟，未知用户名也计数）；三种失败情形的 401 响应完全相同；停用用户的会话立即失效；/me 的 permissions 为全部角色权限的并集，去重排序。
3. 管理接口：/api/v1/users（列表与筛选、创建时返回一次性初始密码）、/api/v1/users/{id}（查看、PATCH）、/api/v1/users/{id}/disable、/enable、/reset-password；/api/v1/permissions；/api/v1/roles 与 /api/v1/roles/{code}（创建、修改、删除）。规则 D-01-04-R1～R5、D-01-06-R1～R5，错误码照抄（USERNAME_TAKEN、LAST_ADMIN、ROLE_BUILTIN、ROLE_LOCKOUT、ROLE_IN_USE 等）。
4. 内部目录：GET /internal/v1/users?permission=&departmentId= 与 GET /internal/v1/users/{id}，用 require_service_caller(request, "D", ("M1", "M2", "M3")) 校验，只返回启用用户，不含任何密码或会话字段。/api/v1/repair-technicians 改为从正式用户中返回拥有 repair:work 的启用用户（仍需 repair:dispatch）。
5. 种子：在脚手架拆好的 services/d/identity/seed.py 中实现 seed_identity(conn, profile)，幂等：权限清单、10 个预置角色及默认权限（00 §6.2）、院系 CS/EE/MATH/ADMIN；prod 只建 admin（密码取 D_BOOTSTRAP_ADMIN_PASSWORD，已存在则不改密码）；demo 另建 00 §6.4 的 14 个账号，密码统一取 D_DEMO_PASSWORD（未设置时随机生成，写入权限 0600 的本地文件，不打印）。不要动房间种子（归 M1-A）。
6. 移除临时账号：删除 services/d/test_accounts/ 包与 services/d/main.py 中的安装调用、D_TEST_ACCOUNTS_ENABLED 开关。scripts/ 下的临时账号脚本（bootstrap-test-accounts.py、enable-staging-test-accounts*.sh、verify-staging-test-accounts.py、test-staging-test-accounts.py）：如果现有 staging 部署流程会调用它们，就把它们改成调用 python -m services.d.seed --profile demo 的薄包装（文件名不变），保证窗口 ③ 合并后 staging 仍能部署并自动生成演示账号；部署流程本身的清理由 M1-B 做。scripts/check.sh 中对应的测试行同步替换为新测试。
7. 新建 contracts/d-identity.openapi.json（1.0.0）；在 contracts/test-accounts.md 顶部标注「已废弃，由 d-identity 取代」。

测试（services/d/tests/test_identity_*.py，真实 PG、冻结时钟）：D-01-01-AC1～AC5，D-01-01-AC7 变异（迭代次数改成 1、去掉盐、去掉失败计数，各自至少一个测试失败），D-01-02-AC1、AC2、AC4，D-01-03-AC1，D-01-04-AC1～AC6，D-01-06-AC3～AC5，D-01-08-AC1～AC3，D-01-09-AC1、AC2，D-01-10-AC1、AC2。
允许修改：services/d/identity/、services/d/migrations/003_identity.sql、services/d/main.py（只删 test_accounts 安装）、services/d/test_accounts/（删除）、services/d/tests/、scripts/ 下临时账号相关脚本、scripts/check.sh 对应行、contracts/d-identity.openapi.json、contracts/test-accounts.md。
~~~

---

## M3A-2 D-01 管理页面与审计接入

- 时间：16:35–17:35，窗口 ④ 合并
- 分支：`feat/d-D01-admin-ui`　评审：M2 组 1 人 + M1-A（公共前端）
- 依赖：D-01 与 D-04 已合并（窗口 ③）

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

任务卡 M3A-2：D-01 管理页面与审计接入（需求 D-01-04、D-01-06 的页面部分，D-01-01-R5、D-01-04-R6、D-01-06-R6）。开工前 git pull，确认 D-01 与 D-04 已合并。
1. 页面（apps/web/src/modules/d/identity/，路由写在 identity/routes.ts，meta 权限分别为 user:manage、role:manage，菜单按权限显示）：
   - /admin/users：分页列表，按用户名/姓名搜索，按院系、角色、状态筛选；新建用户（成功后弹窗显示一次性初始密码，提示管理员转交，关闭后不再显示）；编辑姓名、院系、邮箱、角色；停用/启用（LAST_ADMIN 等错误显示需求中的中文提示）；重置密码（同样只显示一次）。
   - /admin/roles：角色列表；权限勾选（来自 /api/v1/permissions，显示中文说明）；新建自定义角色；删除（ROLE_IN_USE 显示占用人数）。
2. 审计：在 services/d/identity/ 的登录成功与失败、退出、用户与角色变更处，在同一事务中调用 services.d.audit 导出的 record 函数（action 名见 docs/requirements/D-公共层.md D-04-02 表；失败登录 detail.reason 为 BAD_PASSWORD / UNKNOWN_USER / DISABLED / RATE_LIMITED；绝不记录密码或令牌）。
测试：D-01-01-AC4（停用账号登录后审计中 reason=DISABLED）、新建用户与修改角色各产生一条审计；前端 typecheck 与 build 通过。
允许修改：apps/web/src/modules/d/identity/、services/d/identity/、services/d/tests/。
~~~

---

## M3A-3 跨模块集成测试

- 时间：17:35–18:10，窗口 ⑤ 第一个合并
- 分支：`test/integration-suite`　评审：M2 组 1 人
- 依赖：窗口 ④ 合并后的 staging（或本地 `docker compose up` 的完整环境）

~~~text
通用约束（必须遵守）：
1. 仓库 FDU-Group16/Project1。在你自己的工作区，从最新 develop 新建本卡指定的分支；只修改本卡「允许修改」列出的路径；不改其他模块目录；跨服务只通过 HTTP 调用，不 import 其他服务的内部代码。
2. 不新增依赖：不改 pyproject.toml、uv.lock、apps/web/package.json、apps/web/package-lock.json。确实需要时先停下来问我。
3. 接口路径保持现有风格：D 与 M1 的公开接口是 /api/v1/…、内部接口是 /internal/v1/…；M2 是 /api/m2/v1/…；M3 是 /api/m3/v1/…。新接口的错误用 services/platform.py 的 Problem 与 install_errors（Problem Details：type、title、status、code、detail）。
4. 时间一律 UTC（RFC 3339，带 Z），时段半开 [开始, 结束)；"日期""开放时间"按 Asia/Shanghai 计算。
5. 需求以 docs/requirements/ 为准，错误码和中文提示语照抄需求文件；今天的接口约定见 docs/sprint/2026-12-11/00-总控.md §8。需求没写清的地方不要自行决定，列出来问我。
6. 测试只通过真实 HTTP 调用部署好的服务，不得 mock 任何模块、不得直连数据库；测试名包含场景编号（如 test_IT_01_...）。
7. 不在代码、日志、测试数据中写入真实密码或令牌；密码只从环境变量读取。
8. 先用不超过 10 行给出方案，等我回复「可以」后再写代码。
9. 小步提交，提交信息格式「<type>(<scope>): <中文说明> [<需求号>]」，最后一行「AI-Assisted: <你的工具名>」。推送分支；不要合并，不要 force push。
10. 结束时给我：改动摘要、在哪个环境跑了哪些场景及结果、没完成或有疑问的地方。

任务卡 M3A-3：跨模块集成测试（需求 X-01～X-04、X-06，场景定义见 docs/requirements/X-跨模块集成.md）。
1. tests/integration/run.py：参数 --base-url（Web 入口地址，经 /api/d/api/v1、/api/m1/api/v1、/api/m2/v1、/api/m3/v1 访问各服务）；演示账号用户名见 docs/requirements/00-需求说明与模板.md §6.4，密码从环境变量 D_DEMO_PASSWORD 读取；逐个场景输出通过/失败，任一失败退出码非 0。只用标准库或仓库已有依赖。
2. 今天实现以下场景，每个场景用不同的未来日期和时段（注意 M2 要求至少提前 24 小时、M1 只开放 7 天内），结束时撤回或取消本场景创建的数据：
   - IT-01：stu-cs-01 报修 H3-101 → dispatcher 派给 tech-01 → tech-01 开始维修 → M1 搜索该时段看不到 H3-101 任何座位 → 完工后仍看不到 → stu-cs-01 验收 → 恢复可约；
   - IT-02：H3-101 两张工单都进入维修中，验收第一张后仍不可约，验收第二张后恢复；
   - IT-04：leader-cs 申请 H2-301 某时段 → 该时段不可约、相邻时段可约 → approver-cs 驳回 → 恢复；
   - IT-06：申请经 approver-cs、venue-admin 两级通过 → stu-cs-01 预约该时段 409 ROOM_BLOCKED；
   - IT-07：stu-cs-01 先预约 H2-301 某时段 → leader-cs 申请覆盖该时段 → 409，申请状态 CONFLICT；
   - IT-10：sysadmin 停用 stu-cs-02 → 其旧令牌访问 M1、M2、M3 均 401 → 重新启用；
   - IT-12：以上操作后，sysadmin 在 /api/d/api/v1/audit-events 按对象 ID 能查到对应 action。
3. 在 tests/integration/README.md 写明：运行方法与环境变量；IT-03、IT-05、IT-08、IT-09、IT-11、IT-13 今天由模块级测试覆盖（写出对应测试文件）或已延期，并说明原因。
4. 先对本地 docker compose up 的完整环境跑一遍，再把运行命令和所需机密（STAGING_BASE_URL、D_DEMO_PASSWORD）告诉 M1-B，让他接入部署流水线。
允许修改：tests/integration/。
~~~
