# M3 依赖清单

| 登记项 | 运行时调用 | 验证入口 |
| --- | --- | --- |
| D-TEST-ACCOUNTS、M3-D-DEV | D-01 的 `/api/v1/auth/me`、`/api/v1/repair-technicians` 和 D-02 的 `/api/v1/rooms` 均携带当前用户令牌。报修要求 `repair:report`。 | `tests/test_accounts_integration.py` 用正式 D 种子验证登录、工单操作、注销与会话撤销。`tests/test_http_directory.py` 检查权限、范围与目录故障。 |
| M3-M1-DEV | M1 写回使用 `M3_M1_BASE_URL` 与 `M3_M1_TOKEN`，按回执推进工单。 | `tests/integration_real_providers.py` 验证 M3→M1 对实际房间限制的影响。 |
| M3-D-DELIVERY | D-03 接收通知，D-04 接收审计，事务发件箱向 D 的内部接口提交，凭据为 `D_M3_TOKEN`。 | 对照 [通知契约](../../../contracts/d-notifications.openapi.json) 与 [审计契约](../../../contracts/d-audit.openapi.json)，验证收件人、幂等和审计事实。 |

M3 运行时仅装配真实 HTTP 客户端。目录、回执和工单种子夹具只存于 `tests/`。未配置依赖或远端故障时，业务请求按契约返回错误。生产数据库保留工单来源检查，拒绝处理曾使用开发替身的旧工单。最终部署与消费方验收证据在 [STATUS.md](../STATUS.md) 记录。
