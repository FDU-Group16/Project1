# D-02 房间与座位主数据契约 v1.0.0

本版本对应 M1A-2。公开与内部接口路径沿用 [OpenAPI](d-master-data.openapi.json)，时间按 Asia/Shanghai 解释。读取响应在原字段基础上增加字段，写入按 v1.0.0 校验。

## 房间与座位

- 房间新增 code、building、floor、roomType、capacity、seatReservable、roomReservable、facilities。登记需要除 facilities 外的七个扩展字段。编码全局唯一，创建后不可更改，注销后保留。重复登记编码返回 409 ROOM_CODE_TAKEN。房间名称在新建或修改时最多 60 字符。院系由 D-01 目录验证，null 表示全校开放。
- 座位写入使用 socketType（NONE、FIXED、RAIL），默认 NONE。hasSocket 是从类型派生的只读响应字段，保留一个版本周期。座位编号新写入时 1–10 字符，在本房间内唯一且注销后保留，冲突返回 409 SEAT_NUMBER_TAKEN。
- PATCH 只更新所传字段。停用可恢复，注销不可恢复并级联注销座位。重复注销保留结果。已注销房间无法修改或新增座位，返回 409 ROOM_RETIRED。

## 公开和内部查询

- 房间列表支持 building、roomType、seatReservable、roomReservable、minCapacity、facility，按楼宇和编码排序。
- room:manage、operations:read、approval:venue、repair:dispatch 可见所有状态的房间与座位。repair:report 可见全部启用房间。application:create 可见全校及本院系启用且允许整室申请的房间。seat:reserve 可见全校及本院系启用且允许座位预约的房间及其中启用的座位。持有多种权限时按可见范围的并集处理。
- 院系限制返回 403 ROOM_FORBIDDEN，停用、注销或不存在的房间对无全量权限者返回 404 ROOM_NOT_FOUND。只具有整室申请或报修权限时，座位列表为空。
- 两个内部房间查询接受 D_M1_TOKEN、D_M2_TOKEN 或 D_M3_TOKEN，返回所有状态及其座位。令牌错误返回 401 SERVICE_TOKEN_INVALID，所有允许的令牌均未配置时返回 503 SERVICE_TOKEN_NOT_CONFIGURED。

## 迁移和兼容

004 迁移保留房间和座位 ID 与旧列。通常按 ID 的前八位回填房间编码，统一大写。老数据的前缀发生冲突时以保留的序列编号补齐，容量按座位数回填并约束到 1–500。座位插座的两列在数据库层同步，支持旧版本应用写入 has_socket。新管理页面随当前 API 一起发布。

同事务 D-04 审计由 M1A-3 验收，停用前的预约占用查询和取消依赖延期的 X-08/X-09。
