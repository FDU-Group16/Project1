# M2 → develop 集成（2026-11-02）

## 授权、需求与范围

用户本聊天明确要求“你来把m2合到develop去”，授权本次分支合并和普通上传 develop；不延伸为未来批次、main 或部署授权。集成人为本聊天角色 A 代理，技术检查不冒称队友 Review。关联 M2-01/M2-02 与工程集成。

基线 develop `50ccf95f1fda292c907a3d1907f1c99f5b99f012`，来源 m2 `d810a0ea25477f0fa0633e91334a965a7b8b461c`，已 fetch 核实。原 A m2 工作区干净，本次独立集成分支执行，不操作 B 工作区。保留双方历史和源码，普通双亲 merge；不重写历史。

允许内容：m2 相对共同祖先的55个既有文件；冲突处理仅 `pyproject.toml`、`uv.lock`；追加本任务、M2前后端STATUS、external-contracts集成说明。正式身份、业务政策、审批和新的API不在本次实现范围。

## 方案与冲突处理

业务源码无冲突。依赖取双方约束交集：Alembic >=1.16,<2、SQLAlchemy >=2.0.22,<2.1；保留 develop 的 httpx 与 pytest。以 develop 完整锁为种子，由 uv lock 重新生成，禁止手工拼接包记录。SQLAlchemy 从 develop 的2.1.6调整到双方兼容的2.0.55，其他变化以锁文件审计和跨模块回归为证。

## 验收计划

检查完整index和双亲范围，确认其他模块源码与develop一致、M2源码与m2一致。运行根check.sh、M2全部68项测试、8项前后端输入测试与M2浏览器回归。机器没有Docker，根检查使用本次新建的私有PG18集群及显式TEST_*配置；各服务独立普通账号/schema，M2独立m2_a_test库。原A私有PG及共享数据库不动，测试后停止本轮实例。记录真实失败和未验证边界，不修改别组业务代码来隐藏失败。

## 依赖和交付边界

M1/D-02/M3/公共Web代码进入同一树不代表M2正式业务已接入。M2仍仅healthz公开HTTP和本地草稿；D-01真实身份、m2.apply、容量/审批路由、B初始化和政策仍待对齐。现有显式测试替身保留原登记，本次不新增或清理业务替身。

## 验证结果

- 根 `bash scripts/check.sh` PASS：契约/依赖、四服务健康、D/M1单测与故障注入、真实D-02→M1及M3→M1→D-02 HTTP/PostgreSQL回归、显式临时账号回归、M3真实PG测试、Vue类型与生产构建。正式身份仍使用已有显式测试替身，不等同正式D-01验收。
- M2 `python -m unittest discover -s services/m2/tests -v`：68项PASS，含28项真实PG，无skip。
- Node输入测试：8项PASS（含12组真实Python输入交叉校验）；Chrome首页及草稿页两套浏览器回归PASS，覆盖Unicode500/501、焦点恢复、导航/刷新、清空、320px及无API请求。
- 本次私有PG已停止，原A私有集群未启动；本次预览进程完成后关闭。
- uv生成的锁审计：SQLAlchemy调整为2.0.55并增加条件依赖greenlet3.5.6，其余已有包记录与develop一致；无其他模块业务源码修改。
- 本文随双亲合并提交；远端上传、提交SHA以独立ref核实后的交付记录为准。未声明队友Review、远端CI或部署成功。
