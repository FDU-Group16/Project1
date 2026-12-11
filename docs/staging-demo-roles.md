# Staging 演示账号、角色与权限

北京时间 2026-12-11 17:57 核对了 staging 的 D-01 授权记录。14 个演示账号和另设的初始管理员均已启用，账号的院系、角色，以及 10 个预置角色持有的权限均与种子定义一致。以下操作范围取自课程需求，核对范围覆盖数据库授权，未逐项验收页面和业务操作。

开发环境的 `/test` 页面支持免密码切换下表账号。测试者首次从团队测试链接进入，在授权有效期内点击任一账号即可用其权限操作共享 staging 数据。[进入方式](deployment-staging.md#开发站免密码选角)

## 账号速查

2026-12-11 已在 staging 数据库更新下表 14 个账号的共用演示密码，并逐个通过 D-01 的密码校验。`stu-cs-01` 和 `sysadmin` 已分别完成登录、读取本人身份和退出。之前已登录的演示用户需要重新登录。

同一账号拥有多个角色时，权限取并集。表中的院系决定可预约房间的范围和一级审批的归属。

| 登录名 | 演示显示名 | 院系 | 实际角色 |
| --- | --- | --- | --- |
| `stu-cs-01` | 张同学 | 计算机学院（CS） | `STUDENT` |
| `stu-cs-02` | 李同学 | 计算机学院（CS） | `STUDENT` |
| `stu-ee-01` | 王同学 | 电子工程系（EE） | `STUDENT` |
| `leader-cs` | 赵同学 | 计算机学院（CS） | `STUDENT_LEADER` |
| `teacher-cs` | 陈老师 | 计算机学院（CS） | `TEACHER` |
| `approver-cs` | 刘老师 | 计算机学院（CS） | `TEACHER` + `DEPT_APPROVER` |
| `approver-ee` | 周老师 | 电子工程系（EE） | `TEACHER` + `DEPT_APPROVER` |
| `venue-admin` | 场地中心 | 行政与后勤（ADMIN） | `VENUE_ADMIN` |
| `room-admin` | 自习室管理员 | 行政与后勤（ADMIN） | `ROOM_ADMIN` |
| `ops-admin` | 运营专员 | 行政与后勤（ADMIN） | `OPS_ADMIN` |
| `dispatcher` | 物业调度 | 行政与后勤（ADMIN） | `DISPATCHER` |
| `tech-01` | 维修工甲 | 行政与后勤（ADMIN） | `TECHNICIAN` |
| `tech-02` | 维修工乙 | 行政与后勤（ADMIN） | `TECHNICIAN` |
| `sysadmin` | 系统管理员 | 行政与后勤（ADMIN） | `SYS_ADMIN` |

**初始管理员 `admin`** 属于行政与后勤（ADMIN），角色为 `SYS_ADMIN`。它由首次初始化创建，独立于上述 14 个演示账号。演示用的 `sysadmin` 与 `admin` 是两个登录名，目前持有相同角色。生产种子只初始化 `admin`，上述 14 人属于演示种子。

**两个院系审批账号如何使用**　`approver-cs` 和 `approver-ee` 都拥有 `TEACHER` 和 `DEPT_APPROVER`，有效权限为 `application:create`、`repair:report`、`approval:dept`。例如，`leader-cs` 提交整教室申请后，由 `approver-cs` 作一级审批，再由 `venue-admin` 作场地审批。`approver-ee` 负责电子工程系的一级任务。两级审批均禁止自批。

## 十种角色的职责与授权

| 预置角色 | 主要职责 | 该角色授予的全部权限 |
| --- | --- | --- |
| 学生 `STUDENT` | 预约个人座位，提交并跟进本人的报修。 | `seat:reserve`、`repair:report` |
| 学生组织负责人 `STUDENT_LEADER` | 办理个人座位和报修，也可代表学生组织申请整间教室。 | `seat:reserve`、`repair:report`、`application:create` |
| 教职工 `TEACHER` | 申请整间教室，提交并跟进本人的报修。 | `repair:report`、`application:create` |
| 院系审批人 `DEPT_APPROVER` | 处理本院系申请人的一级审批。演示账号同时承担教职工职责。 | `approval:dept` |
| 场地管理员 `VENUE_ADMIN` | 承接二级审批、处理场地同步问题，查看运营数据。 | `approval:venue`、`operations:read` |
| 教室管理员 `ROOM_ADMIN` | 维护房间和座位，管理现场签到。 | `room:manage` |
| 运营管理员 `OPS_ADMIN` | 查看运营统计，追踪房间、座位状态及其来源。 | `operations:read` |
| 物业调度员 `DISPATCHER` | 统筹全站报修工单，派单、改派并处理异常。 | `repair:dispatch`、`repair:report` |
| 维修工 `TECHNICIAN` | 处理指派给自己的维修任务，也可主动报修。 | `repair:work`、`repair:report` |
| 系统管理员 `SYS_ADMIN` | 维护用户、角色和系统参数，管理空间与座位，查看审计、通知投递与运营数据。 | `user:manage`、`role:manage`、`config:manage`、`audit:read`、`notification:admin`、`room:manage`、`operations:read` |

## 十四项权限的操作范围

| 权限 | 模块 | 可操作的对象与动作 |
| --- | --- | --- |
| `user:manage` | D-01 | 全站用户与院系。可重置用户密码。需求要求保留至少一个启用且拥有该权限的管理员，禁止自停用。 |
| `role:manage` | D-01 | 全站角色和授权。以固定目录组合权限，系统管理员角色保留用户管理和角色管理两项授权。 |
| `config:manage` | D-05、M1、M2、M3 | 修改各模块已开放的业务参数，例如预约和审批的配置。 |
| `audit:read` | D-04 | 查询全站操作审计，可按对象追踪操作历史。 |
| `notification:admin` | D-03 | 查看全站通知投递记录，以及各渠道的状态、次数和错误。 |
| `room:manage` | D-02、M1 | 管理全站房间与座位，打开签到屏。代签到限签到窗口内的预约，须填写理由。 |
| `seat:reserve` | M1 | 搜索全校开放或本院系开放、允许选座的房间及可用座位。可预约、取消本人预约、签到，并查询本人的预约历史和违约记录。 |
| `operations:read` | M1 等 | 查看全站运营统计、房间和座位状态，追溯状态变更的来源。 |
| `application:create` | M2 | 申请允许整室预约且全校开放或归本院系的房间，按状态撤回或取消本人申请。 |
| `approval:dept` | M2 | 处理申请人归属本院系的一级任务，可通过或驳回，禁止审批本人提交的申请。 |
| `approval:venue` | M2 | 处理各院系的二级场地审批，可通过或驳回并重试 M1 同步，禁止审批本人提交的申请。 |
| `repair:report` | M3 | 可对任意启用且未注销的房间报修。对本人提交的工单按状态执行取消、验收、评价。 |
| `repair:dispatch` | M3 | 查看全站工单，可派单、改派、代验收、关闭无效工单及重试同步。 |
| `repair:work` | M3 | 处理当前指派给本人的工单，可开始维修并登记完工。 |

## 核对依据

部署提交为 `c7692bb349051b6bf97b4c00f0ea68267a552068`。通过一个只读事务比对了这 15 个指定登录名的状态、院系与角色，以及预置角色的权限集合。角色定义可由有权的管理员变更，表中记录的是上述时间点的结果。

角色编码、授权和演示账号分别取自 [D-01 角色目录](https://github.com/FDU-Group16/Project1/blob/c7692bb349051b6bf97b4c00f0ea68267a552068/services/d/identity/catalog.py) 和 [D-01 账号种子](https://github.com/FDU-Group16/Project1/blob/c7692bb349051b6bf97b4c00f0ea68267a552068/services/d/identity/seed.py)。房间、审批和工单的数据范围见 [需求总则 §6.1–6.4](https://github.com/FDU-Group16/Project1/blob/c7692bb349051b6bf97b4c00f0ea68267a552068/docs/requirements/00-需求说明与模板.md) 和 [D 公共层需求](https://github.com/FDU-Group16/Project1/blob/c7692bb349051b6bf97b4c00f0ea68267a552068/docs/requirements/D-公共层.md)。
