# 跨模块集成测试

[需求场景](../../docs/requirements/X-跨模块集成.md) · [最近一次本地验证](STATUS.md) · [部署流程](../../docs/deployment-staging.md) · [需求基线](../../docs/requirements/基线与变更记录.md)

这套测试在独立部署中执行 IT-01 至 IT-12。学生、管理员和物业人员经 Web 网关登录，使用真实的 D、M1、M2、M3、后台任务、PostgreSQL 18 和 Mailpit。每个场景输出一行结果，任一失败或环境清理失败时进程返回非零。

## 复跑

在仓库根目录执行。需要本机 Docker、Docker Compose 2.24.4 或更高版本和 Python 3.8 以上。宿主机只使用 Python 标准库，容器中的业务服务使用项目锁定的 Python 3.12 环境。以下命令会构建本地 `:ci` 镜像。

```bash
docker pull postgres:18-alpine
docker pull axllent/mailpit:v1.34.1
docker build -f docker/api.Dockerfile -t campus-resource-api:ci .
docker build -f docker/web.Dockerfile -t campus-resource-web:ci .
python3 tests/integration/run.py
```

无需准备数据库、测试账号或服务器密码。运行器用随机项目名、服务令牌和演示密码启动空库，按正式部署顺序准备数据库账号、迁移、加载 demo 种子。Web 和 M1 各自绑定随机回环端口。内部写回测试 IT-09 直连隔离 M1，其余业务请求经过 Web。验收时钟只在 IT-05 和 IT-11 的一次性任务进程中生效。

## 在流水线中运行

```mermaid
flowchart TB
  A[PR 构建 API 与 Web] --> B[在 runner 上隔离运行]
  C[develop 激活新版本] --> D[共享 Web 登录与三个模块查询]
  D --> E[比对当前 SHA]
  E --> F[在 dev 主机以同版本镜像隔离运行]
  B --> G[逐项报告 IT 结果]
  F --> G
  G --> H[删除本轮临时容器和数据卷]
```

- [PR 检查](../../.github/workflows/ci.yml)复用本次构建的镜像。部署分支的普通 CI 不额外重复这一步。
- [staging 部署](../../.github/workflows/deploy-staging.yml)激活后，先在共享站点读取本人预约、申请和报修数据，退出后检查原令牌失效。随后在同一部署并发组运行 `--run-integration`。它核对 `current` 指向的提交，在该版本目录执行 `python3 tests/integration/run.py --release-sha "$GITHUB_SHA"`，逐个核对隔离 API 的 `/version`。构建脚本将同一个 API 镜像分别标为 D、M1、M2 和 M3，本测试用 D 的标签启动这四个入口。
- 账号停用、服务中断、审批通过和业务时钟推进只能发生在新建的独立项目中。运行器没有面向任意站点的写入参数。共享站点的数据、角色切换页面和前端交互另行验证。生产工作流不会启动这组场景。

## 场景与断言

| 场景 | 关键操作和通过条件 | 实现 |
| --- | --- | --- |
| IT-01 | 维修中下架全部座位，完工待验收仍下架，验收后恢复。按来源 ID 回查工单编号 | [repairs.py](repairs.py) |
| IT-02 | 两张维修单同时生效，释放第一张后仍不可约，第二张释放后恢复 | [repairs.py](repairs.py) |
| IT-03 | 复用 IT-06 的批准记录，维修解除后保留 14–16 点的整室预占，前后相邻时段恢复 | [repairs.py](repairs.py) |
| IT-04 | 提交立即预占，边界相接的时段不受影响。院系驳回后恢复原座位集合 | [rooms.py](rooms.py) |
| IT-05 | 截止前一分钟仍有效，到期后转为 EXPIRED 并释放，重复执行不重复通知 | [recovery.py](recovery.py) |
| IT-06 | 两级审批后保留原预占，学生请求同一座位得到 409 ROOM_BLOCKED | [rooms.py](rooms.py) |
| IT-07 | 已有个人预约时申请整室，返回 409 并记录 CONFLICT，学生预约不变 | [rooms.py](rooms.py) |
| IT-08 | M1 停机时返回 202，重启后一分钟内自动进入院系审批，只有一次预占，撤回即释放 | [recovery.py](recovery.py) |
| IT-09 | 重放同一版本不重复生效，旧版本及先释放后迟到的预占均返回 409 STALE_REVISION | [run.py](run.py) |
| IT-10 | 停用学生后三个模块拒绝旧令牌，重新启用后需重新登录。D 停机时 M1 返回 503 | [identity.py](identity.py) |
| IT-11 | 预约前 15 分钟发送，早一秒不发。重复调度后仍只有一条站内信和一封邮件。D 中断期间照常处理未签到，恢复后补发一次 | [reminders.py](reminders.py) |
| IT-12 | 管理员按真实对象 ID 查审计，核对来源、动作、审批层级和结果。学生查询返回 403 | [identity.py](identity.py) |

IT-06 在 IT-03 之前运行，IT-12 在最后核对本轮对象。时段按北京时间从运行当天偏移，使用不同日期避免业务冲突。IT-13 依赖 P1 房间停用联动 X-08，IT-14 依赖附加代理 X-10，均未计入通过数。

## 失败排查

先查第一条 FAIL 和对应的 HTTP 状态、业务错误码或等待条件。IT-03、IT-12 的失败也可能来自前置场景。重新运行会从空库开始。检查中断后若未看到清理成功提示，可按输出中的完整 `campus-it-` 项目名在 `docker compose ls -a` 中核对残留。避免对共享 staging 项目执行停机或删卷。

部署后联测失败时，工作流保留已激活版本。评审材料应记录实际 Actions 链接、提交、执行环境、失败场景和复跑结果。
