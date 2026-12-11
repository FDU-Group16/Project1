# M3 报修前端交接

## 2026-12-12 工单入口权限

[工单父路由](routes.ts)采用 D-01 的报修、调度或维修权限，与 M3 对工作台的身份分类一致。发起报修仍单独要求 `repair:report`。维修工可从顶栏进入自己的工单工作台，只有其他业务权限的账号不会看到工单入口。[公共导航验收](../../../STATUS.md)

2026-12-11，M3B-2；需求 M3-01-R1、M3-01-R4、M3-10、M3-11。

- [工作台和详情路由](routes.ts) 接收通知的 `/m3/orders/:id` 链接，并支持原有 `/m3/work-orders/:id`。两个页面展示完整工单编号，工作台可按编号搜索。
- [新建报修](pages/NewOrder.vue) 使用正式房间目录，支持「网络与多媒体」（`NETWORK`）。进入表单及显示提交入口均要求公共会话具备 `repair:report`，服务端独立鉴权。
- [页面外壳](pages/M3Shell.vue) 通过公共认证和 M3 的 `/me` 取得当前业务身份。身份变化会取消进行中的请求、清空会话、重新挂载页面。详情按 `allowedActions` 显示操作和同步状态。
- [身份依赖登记](DEPENDENCIES.json) 指向 [正式 D-01 契约 v1.0.0](../../../../../contracts/d-identity.openapi.json)。共享认证与 M3 的 HTTP 行为见[模块说明](README.md)。
- 本机 Node 24 通过 `npm --prefix apps/web run typecheck` 和 `npm --prefix apps/web run build`。Chrome 对该生产构建和 HTTP 夹具执行了访客登录跳转、共享 Bearer 传递、编号搜索、新旧详情地址、NETWORK 表单提交与幂等键、仅有 seat:reserve 时拒绝创建等检查，页面错误为 0。
- 真实身份、发件箱提供方和部署状态见 [M3 后端记录](../../../../../services/m3/STATUS.md)。前端完整链路须随目标部署验收，留存相应 Actions 或浏览器记录。

## 2026-12-11 普通 HTTP 提交演示工单

- `/test/m3/new` 与主站报修表单使用[公共 UUIDv4 幂等键](../../shared/api/idempotencyKey.ts)。普通 HTTP 浏览器可以提交工单，保持表单内容时重试会沿用同一键。[报修表单](pages/NewOrder.vue)
- 本地 WebKit 在普通 HTTP 地址对真实演示站构建发送两次表单请求。修复前首次请求没有发出，修复后两次请求携带同一有效 UUIDv4。前端回归使用模拟响应，跨浏览器读取同一工单由真实服务验收。[回归用例](../../../tests/demo-accounts.browser.cjs)
