# M2 整室预约

申请侧基于 M2A-1 的 0004_m2_workflow。申请侧入口为 services.m2.main:app，
定时投递入口为 python -m services.m2.worker。部署前独立运行 python -m services.m2.migrate。

- M2-01/02 权限、房间可见范围、容量及楼宇/设施筛选。
- M2-03 幂等提交、申请人限额、同房间并发互斥、M1 ACTIVE revision 1；确认后创建院系待办。
- M2-06/09 本人列表、详情与时间线、按版本撤回、关闭当前审批任务。
- M2-11 RELEASED revision 2、发件箱重试、失败通知和管理员重试。
- API 位于 /api/m2/v1，页面位于 /m2、/m2/apply、/m2/applications 及其详情。
- D 与 M1 通过 HTTP 调用。必须配置 M2_DATABASE_URL、D_BASE_URL、M1_BASE_URL、D_M2_TOKEN、M1_M2_TOKEN。
- 每次调用 D 的 /api/v1/auth/me 重新确认身份。审批人目录与教室资料异常时申请不能继续。
- worker 使用 M2_WORKER_INTERVAL_SECONDS（默认 60）轮询。1/5/30/120/600 秒表示允许下次尝试的最短间隔。
- M2-B 维护审批操作与到期处理；跨组复审和 staging 验收待对应窗口。
- 已批准后取消、配置页、场地日历及 M1 占用预查按总控延期。

验收入口为根目录 `bash scripts/check.sh`。浏览器验收另在已构建 Web、配置独立
M2_TEST_DATABASE_* 与 Playwright/Chrome 的环境下运行 `python -m services.m2.tests.browser_fixture`。
TEMPORARY-DEPENDENCY M2A-HTTP：test_applicant_api.py 的 Providers 仅在测试中启动，
按总控 §8 模拟 D 与 M1 的 HTTP 响应。浏览器测试启动真正的 M2 API 与 worker。
真实联调由 M2-A 会同 D、M1 负责人检查身份、容量、预占与释放、通知与审计回执。
M1 当前个人预约冲突回执未提供数量时，页面省略数量；有有效 count 时才展示。

12 月 11 日 #23 后续修复（M2-06-R3、M2-05）：撤回先锁待办再锁申请，重读版本与状态；
院系审批通过后，场地审批人的通知直达新待办，申请人的通知链接进入自己的申请详情。
PG18 已验证撤回与审批、撤回与到期处理并发时的 409，以及两类收件人的链接。
本地使用真实 D-01 登录、D-02 教室与座位、M1、M2 API/worker、D-03 站内信和 D-04 审计。
IT-04 验证 H2-301 预占仅影响所选时段，驳回后恢复座位，来源记录 ACTIVE r1 和 RELEASED r2 各一条。
复验时在隔离演示库通过 D 登录，将四个会话放入 M2_IT_{OWNER,STUDENT,DEPT,STAFF}_TOKEN，
启动服务及 worker 后运行 python -m services.m2.tests.provider_acceptance --d <D地址> --m1 <M1地址> --m2 <M2地址>。
