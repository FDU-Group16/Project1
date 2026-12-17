# M3 工单接口 v1（本轮实现基线）

M3 维护工单生命周期及其事务发件箱。用户与房间由 D 提供，房间维修状态通过 M1 的房间下架接口写回。

## HTTP 与对象

基础路径 `/api/m3/v1`；JSON 字段 camelCase；时间 UTC RFC3339 Z；Bearer 身份。除 `/context` 外均需身份。Web 使用共享登录；M3 通过 D-01 HTTP 逐请求验证身份，再以同一用户令牌访问 D-02 房间目录。服务按 D-01 返回的权限逐项授权。见 [D 目录接口](m3-directory-dependencies.md)。

- `GET /context` → `{mode}`，标识运行模式。
- `GET /me` → `{id,name,role}`，role 为 reporter/admin/technician，取可信权限的展示优先级 dispatch > work > report；多权限操作用完整权限集合校验，不能仅根据前端 role 授权。
- `GET /rooms` → `{items:[{id,name}]}`；`GET /technicians` → `{items:[{id,name,role}]}`，维修人员目录仅管理员可查。
- `GET /work-orders?status=&roomId=&view=&q=` → `{items: WorkOrder[]}`，view 为 all/mine/assigned/acceptance/overdue，先执行对象权限过滤再筛选，q 支持编号及标题等关键词。
- `POST /work-orders`：需要 `repair:report`；`Idempotency-Key` 必填，长度 1–128，去除首尾空白后须为非空可打印 ASCII；请求 `{roomId,category,title,description}`；category 为 facilities/electrical/environment/other/NETWORK（网络与多媒体）。标题 1–120 字、描述 1–4000 字（去除首尾空白后）；成功 201，幂等回放 200。
- `GET /work-orders/{id}` → `WorkOrder`。
- `POST /work-orders/{id}/{action}`：所有动作必填整数 `version>=1`，成功返回最新 `WorkOrder`。动作参数见下。

`WorkOrder`：`{id,code,roomId,roomName,category,title,description,reporterId,reporterName,assigneeId,assigneeName,status,version,createdAt,updatedAt,dueAt,escalated,rating,sync,history,allowedActions}`。
编号 `code` 为 `WO-YYYYMMDD-NNNN`，按北京时间日期从 0001 起分配，重放创建请求沿用原编号；路径及来源标识使用稳定的 `id`。

`rating` 为 null 或 `{score,comment,createdAt}`；`sync` 为 null 或 `{status,attempts,error,retryable}`，status 为 pending/processing/succeeded/failed；`history` 为 `[{id,action,actorId,actorName,note,createdAt}]`；`allowedActions` 为当前用户可执行的动作字符串列表。无受派人/时限时相应字段为 null。

错误统一 `{error:{code,message}}`；401 无身份、403 无权限、404 不存在或不可见、409 版本/状态/幂等冲突、422 无效参数、503 外部依赖未就绪。不返回异常堆栈/令牌。

## 动作、权限及状态

状态：SUBMITTED → ASSIGNED → BLOCK_PENDING → IN_PROGRESS → PENDING_ACCEPTANCE → RELEASE_PENDING → CLOSED；开始维修前可 CANCELLED。

- assign：管理员，SUBMITTED/ASSIGNED/IN_PROGRESS，`assigneeId` 必填。重派不重置截止时间，旧维修员即时撤权。
- start：当前维修人员，ASSIGNED；创建 ACTIVE 版本 1 outbox，进入 BLOCK_PENDING；有效 M1 回执后 IN_PROGRESS。
- complete：当前维修人员，IN_PROGRESS，`note` 必填；进入 PENDING_ACCEPTANCE，停止 SLA，保留房间 ACTIVE。
- accept：原报修人或管理员，PENDING_ACCEPTANCE；管理员代验 `note` 必填。历次实际维修参与者均不得验收。创建 RELEASED 版本 2，进入 RELEASE_PENDING；有效回执后 CLOSED。
- reject：与 accept 同权限，`note` 必填；返回 IN_PROGRESS，保持 ACTIVE，重新开始 48 小时 SLA。
- cancel：原报修人或管理员，SUBMITTED/ASSIGNED，`note` 必填。
- rate：原报修人，CLOSED，仅一次；`score` 为整数 1–5，`comment` 可选最长 2000 字。
- retry-sync：管理员，仅暂时错误重试耗尽，沿用原来源/版本/完整载荷。

一般 note 最长 2000 字；未知字段拒绝。SLA：创建起 24h 未派单、首次派单起 48h 未完工（包括等待下架），`now>=dueAt` 每阶段只升级一次并记入管理员待办和历史；重派不延长；返工为新阶段。

## M1 与恢复

工单变化、历史、幂等及 outbox 同事务写入；网络请求不放在数据库事务内。worker 使用持久租约。HTTP 适配使用现有 M1 契约、服务 Bearer、稳定关联 ID；校验完整回执、UTC时间及 appliedAt。网络异常/502/503/504最多自动尝试5次（1/5/30/120秒退避），其他错误停止。重启后恢复租约，连续崩溃仍计入尝试预算。

同房间每张工单拥有独立来源；释放仅释放本工单，不操作 M1/M2 的表或内部代码。

## D 通知与审计

工单提交、派单/改派、开工、完工、返工、关闭、超时及同步失败产生 D-03 通知。开工与关闭以 M1 确认回执为准。通知正文包含工单编号，链接为 `/m3/orders/{id}`。调度员名单由 D-01 按 `repair:dispatch` 查询，单个事件去重后按收件人投递。

创建、派单、改派、开始、完工、验收、代验、返工、取消、评价、升级与手动重试产生 D-04 审计。worker 以 `D_M3_TOKEN` 投递持久化发件箱，重试沿用原 `eventId`。
