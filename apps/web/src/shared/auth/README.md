# Web 公共会话

登录、刷新恢复和退出分别调用 D-01 的 `/api/v1/auth/login`、`/api/v1/auth/me`、`/api/v1/auth/logout`。请求客户端处理 401 并清理会话。浏览器保存会话 token 与过期时间，密码仅用于提交登录请求。

M1、D-02 和 M3 共用该会话。正向联调使用 D-01 demo 种子中的真实会话，开发身份选择以及本地合成令牌已移除。部署使用的凭据由部署负责人管理。

参见 [D-01 1.0.0](../../../../../contracts/d-identity.openapi.json) 与 [M1A-3 验收记录](../../../../../services/m1/tasks/2026-12-11-m1a3.md)。
