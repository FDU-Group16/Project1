# 跨模块联测交接

2026-12-14 · X-01 至 X-07、E-05、E-08、E-09 · [场景清单与复跑](README.md) · [需求复核](../../docs/meetings/2026-12-14-需求复核.md)

## 本轮范围

- 2026-12-14 16:26（北京时间）从团队远端 `origin/develop` 的 `4d4ead883ffe330bc6a802faae38fe16b8bb36be` 建立独立工作树 `codex/integration-review`。需要同一版本的 D、M1、M2、M3、Web 与后台任务，原工作区保持不变。
- 新增 [run.py](run.py)、[临时部署](stack.py) 和 [Compose 覆盖文件](compose.yaml)。共用 staging 配置和预置脚本，四个服务独立迁移。测试使用临时数据，未修改业务接口、依赖或迁移。
- [PR 检查](../../.github/workflows/ci.yml)与[部署后联测](../../.github/workflows/deploy-staging.yml)使用同一入口。部署后先用共享网关核对登录与业务读取，再按本次 SHA 独立部署。远端缺少脚本或测试失败会使流程失败。

## 本地证据

| 检查 | 实际结果 |
| --- | --- |
| Python 3.12 和系统 Python 3.9.6 分别运行 `python3 tests/integration/run.py --release-sha 4d4ead883ffe330bc6a802faae38fe16b8bb36be` | 扩展 IT-11 后两次均 12/12，通过四个 API 版本核对、Web 登录和跨服务读写。每次使用新库，结束后删除本次容器与卷 |
| 旧版本写回变异 | 仅在临时 M1 容器内禁用旧 revision 的拒绝分支并重启。IT-09 期待 409，实收 200，返回非零。原镜像在另一个全新项目中通过 IT-09。原库保留的错误预占会影响复测，故正反例分库 |
| `bash scripts/check.sh` | 通过现有后端业务、契约、变异、前端类型和构建检查。追踪矩阵另有待核对编号 |
| `python3 scripts/test-staging-images.py` | 26 项通过，覆盖失败传播、版本不符、生产隔离和旧部署重跑。SSH 调度用本地测试程序验证 |
| `python3 scripts/test-offline-release.py` 与 `bash scripts/test-has-deploy-changes.sh` | 11 项离线包检查和部署路径过滤通过 |

## 仍待验证

- 本地 Docker 结果不能代替真实 Actions 和服务器证据。将本轮合入 `develop` 后保存实际部署提交、共享站点检查、隔离 IT 日志和清理结果。实际部署耗时与资源占用待测。
- IT-12 读取管理页所用接口，页面交互另验。IT-13 房间停用联动为 P1，IT-14 代理为附加项。本轮无生产发布或回退。
