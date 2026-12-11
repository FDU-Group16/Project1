# M3 报修前端交接

2026-12-11，M3B-2；需求 M3-01-R1、M3-01-R4、M3-10、M3-11。

- [工作台和详情路由](routes.ts) 接收通知的 `/m3/orders/:id` 链接，并支持原有 `/m3/work-orders/:id`。两个页面展示完整工单编号，工作台可按编号搜索。
- [新建报修](pages/NewOrder.vue) 使用正式房间目录，支持「网络与多媒体」（`NETWORK`）。进入表单及显示提交入口均要求公共会话具备 `repair:report`，服务端独立鉴权。
- [页面外壳](pages/M3Shell.vue) 通过公共认证和 M3 的 `/me` 取得当前业务身份。身份变化会取消进行中的请求、清空会话、重新挂载页面。详情按 `allowedActions` 显示操作和同步状态。
- [身份依赖登记](DEPENDENCIES.json) 指向 [正式 D-01 契约 v1.0.0](../../../../../contracts/d-identity.openapi.json)。共享认证与 M3 的 HTTP 行为见[模块说明](README.md)。
- 本机 Node 24 通过 `npm --prefix apps/web run typecheck` 和 `npm --prefix apps/web run build`。Chrome 对该生产构建和 HTTP 夹具执行了访客登录跳转、共享 Bearer 传递、编号搜索、新旧详情地址、NETWORK 表单提交与幂等键、仅有 seat:reserve 时拒绝创建等检查，页面错误为 0。
- 真实身份、发件箱提供方和部署状态见 [M3 后端记录](../../../../../services/m3/STATUS.md)。前端完整链路须随目标部署验收，留存相应 Actions 或浏览器记录。
