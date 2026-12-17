# D-01 身份与角色权限提供方契约 v0.1.0

状态：**proposed / implementation in progress**，2026-10-27 用户明确授权实现；不表示团队评审或部署通过。D-01 属 M2 组。兼容 `d-dependencies.md@0.1.0` 与 `m3-directory-dependencies.md@0.1.0` 已有身份消费形状。

## 身份与会话

- `POST /api/v1/auth/login`，JSON `{username,password}`，200 `{accessToken,expiresAt,user}`。username 为大小写不敏感的 3–100 位 ASCII 字母数字及 `._-`，首尾不含空白；password 12–200 字，不裁剪。未知账号、错误密码、停用账号统一 401 `INVALID_CREDENTIALS`。每账号键连续 5 次失败阻止后续尝试 5 分钟，429 `LOGIN_RATE_LIMITED`，含 Retry-After；数据库持久化，未知账号同样限流。
- `GET /api/v1/auth/me`，用户 Bearer，200 Identity `{id,displayName,departmentId,permissions}`；可追加 `roles`，id 为稳定 UUID，departmentId 必填，可为 null；permissions 去重排序。每次读取当前有效账号及角色权限。有效期默认 3600 秒，可用 `D_SESSION_TTL_SECONDS` 配置 60–86400 秒，非法配置返回 503。
- `POST /api/v1/auth/logout`，用户 Bearer，撤销该会话，204。重复提交同一已撤销/未知 token 可保持 204；缺 Bearer 返回 401。会话过期或撤销后 `/me` 401，不续签或回退合成身份。
- 注册/自助找回/学校 SSO 不在首版。会话跨服务使用同一 token，内部服务凭据不得用于用户登录。数据库只保存 token SHA256 摘要；随机 token 不包含个人信息；密码只保存 PBKDF2-HMAC-SHA256 盐化摘要（600000 次）。
- 密码重置、账号停用/身份字段或角色分配变化、角色权限变化均撤销相关会话。客户端退出清除本地状态，服务端撤销不依赖客户端删除。身份响应、错误及管理响应均 `Cache-Control: no-store`；不返回任何密码/会话摘要。

## 角色与管理

独立幂等初始化提供 `student` (`seat:reserve`)、`room-admin` (`room:manage`)、`operator` (`operations:read`)、`repair-admin` (`repair:dispatch`, `repair:report`)、`technician` (`repair:work`, `repair:report`)、`system-admin` (`identity:manage`, `room:manage`, `operations:read`)。系统管理员可调用既有 M1 配置接口，实际授权仍以 M1 契约为准。学生有非空 departmentId；其他身份可为 null。权限可组合，不从角色名称推断业务权限。

以下接口只接受具有 `identity:manage` 的有效用户会话；没有登录 401，缺权限 403：

- `GET /api/v1/auth/permissions` → `{items:[{id,description}]}`，列出已有服务理解的权限，不自行创造 M2 业务规则。
- `GET /api/v1/auth/roles` → `{items:[{id,name,permissions}]}`。
- `POST /api/v1/auth/roles`，`{id,name,permissions}` → 201 Role；id 为稳定 3–64 位小写字母数字及 `._-`，权限必须来自目录。
- `PATCH /api/v1/auth/roles/{roleId}`，非空部分 `{name?,permissions?}` → 200 Role。权限变化撤销所有持有该角色的用户会话。不能使最后一个有效身份管理员失去管理权。
- `GET /api/v1/auth/users` → `{items:[User]}`，只列管理所需字段，不含秘密。
- `POST /api/v1/auth/users`，`{username,password,displayName,departmentId,roles}` → 201 User。id 由服务生成。`roles` 为现存角色 ID 的非空唯一列表。
- `PATCH /api/v1/auth/users/{userId}`，非空部分 `{displayName?,departmentId?,roles?,active?}` → 200 User。不得停用最后一个有效身份管理员或移走其最后管理权限。
- `POST /api/v1/auth/users/{userId}/password`，`{password}` → 204，撤销此用户全部会话。首版也提供离线受控管理 CLI；HTTP 密码重置同样只允许身份管理员。

User 字段 `{id,username,displayName,departmentId,roles,active}`；角色/账号不做物理删除，保留稳定业务引用。管理更新串行化以保护最后管理员并发边界。重复 username/role id 为 409，未知角色/权限及无效字段为 422，未知资源 404；空 PATCH、额外字段、类型强制转换均拒绝。首版管理列表最多 5000 项，超出须明确报错而非静默截断。

## M3 维修人员目录

`GET /api/v1/repair-technicians` 携带当前用户 Bearer，仅 `repair:dispatch`。200 `{items:[{id,displayName,departmentId,permissions}]}`。只返回 active 账号且当前聚合权限含 `repair:work` 的人员；不重复、不暴露账号密码和 token；最多 5000 项。修改或禁用人员后下一次查询和会话验证立即反映；M3 对象级派单/维修/验收规则仍由 M3 执行。

## 配置、错误和兼容

D 服务使用独立 `D_DATABASE_URL` 和 D schema，版本化迁移 `002_identity.sql`；角色和账号通过单独命令初始化。配置/数据库故障 503，任何真实服务失败都不切换开发身份。错误采用 Problem `{type,title,status,code,detail}`，验证错误不回显密码或输入值。正常公开路径继续由既有 Vite/Nginx D 代理转发，管理接口同样由后端授权。

跨服务应通过 `/auth/me` 验证，禁止读取 D 表。D-02 在同一 D ASGI 内可使用本地 D-01 会话验证；若显式配置外部 `D_IDENTITY_URL`，保留真实 HTTP 适配与拒绝/故障行为。旧显式开发替身保持隔离，须由消费者各自的后续任务验收与清理，不自动启用。
