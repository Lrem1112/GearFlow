# GearFlow 前后端 API 契约与接口规约

> **目录定位**：GearFlow 第三部分（设计细化与实现）前后端唯一接口契约。  
> **规范文件**：[`openapi.yaml`](openapi.yaml)（OpenAPI 3.0.3 机器可读契约，覆盖全部数据模型、错误码与 59 个接口操作 / 54 个路径）。  
> **上游依据**：[`02-系统架构与关键决策.md`](../docs/设计工件/02-系统架构与关键决策/02-系统架构与关键决策.md)（§4.4–§4.8）、[`03-设计模型.md`](../docs/设计工件/03-设计模型/03-设计模型.md)、[`04-更新后的需求规格说明.md`](../docs/设计工件/04-更新后的需求规格说明/04-更新后的需求规格说明.md)（SRS v1.3）及前端原型 `frontend/src/api/index.ts`、`frontend/src/types/entities.ts`。

---

## 一、通用技术协议（前后端对齐基线）

| 编号 | 议题 | 约定 |
| :---: | :--- | :--- |
| **P1** | **命名风格** | 全链路统一 **`snake_case`**（与前端领域实体及 Read Model 一致）；Spring Boot 统一配置 `spring.jackson.property-naming-strategy=SNAKE_CASE` |
| **P2** | **同源与认证** | 同源 `/api` 前缀；服务端 Session Cookie（`HttpOnly` + `SameSite=Lax`，HTTPS 下 `Secure`）；启动调 `GET /api/auth/me` 恢复登录态；状态变更请求从 `XSRF-TOKEN` Cookie 读取并发送请求头 **`X-XSRF-TOKEN`** |
| **P3** | **操作幂等** | 变更接口通过请求头 **`Idempotency-Key: <uuid-v4>`** 传递 `operation_id`（同一用户意图重试复用同键；修改内容或重新操作生成新键）；服务端按 `(actor_id, action, operation_id)` 去重；重放附响应头 `X-Idempotency-Replayed: true`；同键异参返回 `409 IDEMPOTENCY_CONFLICT` |
| **P4** | **并发版本与刷新** | 申请级写命令传 `expected_version`，明细/验收/资产级写命令传 `expected_revision`（或 `expected_version`）；版本过期或状态已被他人推进时返回 HTTP `409`（`CONFLICT_VERSION` / `BATCH_STATE_INVALID`）并附 `current_version` 与 `latest_state` 供前端自动刷新 |
| **P5** | **时间与业务编号** | 自然日统一 `YYYY-MM-DD`（`Asia/Shanghai`）；时间戳统一 ISO-8601 带 `+08:00` 偏移；项目/申请/设备路由优先使用稳定业务编号（`PRJ-XXXX`、`REQ-XXXX`、`CAM-XXXX`） |
| **P6** | **文件与 AI 边界** | 图片经 `POST /api/files`（`multipart/form-data`，上限 5 MB）上传至私有卷，经 `GET /api/files/{evidence_id}` 对象鉴权读取；AI 建议仅作为只读规划器运行（20s 超时降级），不具备任何业务写权限 |

---

## 二、Part III 业务口径收口摘要（与 Part II 待裁定项对齐）

本契约已同步作业 2 遗留评审事项与教师反馈新增项的最终裁定口径：

1. **新建项目与追加申请（CR-02 / CR-09 / BR-30）**：支持 `POST /api/projects` 从零建项（系统生成 `PRJ-XXXX`，`system_admin` 不可担任负责人）；活跃项目只要当前无 `pending_approval` 申请，即可通过 `POST /api/projects/{project_code}/requests/supplement` 发起追加，无需等待已借设备归还。
2. **终审前增删改与驳回重提（CR-05 / CR-14 / BR-29）**：`pending_approval` 期间（初始与追加均适用），负责人在首次终审前可通过 `PUT /api/requests/{request_id}` 直接增删改清单（申请 `version` +1，受影响行核查重置为 `unreviewed`，旧确认失效）；若取消全部明细则申请转 `cancelled`，不再另设“撤回回草稿”按钮。驳回后（初始与追加均适用）支持 `POST /api/requests/{request_id}/resubmit` 原 REQ 编号重提。
3. **审批回避与批量核查（BR-10 / ISSUE-14）**：`recordReview`、`clearReview`、`batchReview`、`requestChange`、`approveBatch`、`rejectBatch` 均在服务端强制校验 BR-10（操作者不能为本项目设备负责人）；保留 `batchReview` 能力，正式关闭“库管委派”（沿用共享待办池）。
4. **出库日期门禁与部分取消（ISSUE-10）**：仅当 `planned_start <= today <= planned_end`（`Asia/Shanghai`）时允许出库，禁止提前取机与逾期出库（`422 OUT_OF_BOOKING_WINDOW`）；待审批期间部分明细取消后，终审仅校验剩余有效明细，全部取消则申请转 `cancelled`。
5. **提前归还同日再借口径（ISSUE-08）**：设备未归还/未验收释放前，闭区间同日仍算冲突；一旦实际归还并验收完好释放（设备恢复 `available`、原预约 `released`），**当刻起即可重新预约与借出**，不设额外的 `return_day_guard` 冷却封锁。
6. **验收历史资料追加修订（ISSUE-06）**：`POST /api/inspections/{inspection_id}/amend` 仅允许修订描述、责任说明与补充照片（生成新 `InspectionRecord` 版本链），严禁修改 `result` 或 `severity`；若事后发现漏检损坏，走库内损坏登记。
7. **资产生命周期与配件（ISSUE-22 / P2 & P5）**：补齐外观基准图更新（`PUT /api/assets/{instance_id}/baseline`）、在库损坏登记（`POST /api/assets/{instance_id}/internal-damage`）、区分 `damage_scrap`（待维修报废）与 `obsolete`（可使用淘汰），以及随附配件增删改接口。
8. **SPU 结构化规格与兼容性（CR-17 / ISSUE-21）**：通过 `EquipmentType.structured_specs`（按 `CAM` / `LEN` / `BAT` 等类别固定校验，`video_modes` 与 `video_modes_complete` 严格区分）及 `POST /api/compatibility/check` 返回三态结果（`match` / `mismatch` / `unknown`）。
9. **现场故障应急换机（CR-18 / UC-12 方案 A）**：`POST /api/handovers/emergency-swap` 允许非项目负责人的库管在获得负责人现场确认后，接收故障机转 `awaiting_inspection`（保留旧占用待定损释放），同时免追加单审批直接出库同 SPU 可用备用机并承继原周期（备用机失败时不回滚故障机接收）。
10. **设备不可用致未来预约受阻（ISSUE-17）**：设备因损坏验收、库内损坏、报废、淘汰或遗失转为不可用时，允许提交状态变更并在同事务标记受影响未来预约为 `open` 受阻记录，纳入收件箱提醒（`reservation_disrupted`）；维修恢复后须经 `POST /api/disruptions/{disruption_id}/review-recovery` 逐笔复核放行。

---

## 三、统一错误响应与错误码索引

### 3.1 错误响应信封

```json
{
  "code": "CONFLICT_VERSION",
  "message": "清单已变更为 v4，请刷新最新核查状态后再试",
  "request_id": "req-9f3c2a1b",
  "current_version": 4,
  "latest_state": {
    "request_id": "REQ-0002",
    "request_status": "approved",
    "version": 4
  }
}
```

### 3.2 标准错误码（`ErrorCode`）

| HTTP | `code` | 适用场景 |
| :---: | :--- | :--- |
| 400 | `FORM_INVALID` | 字段格式、长度、日期范围、数量等基础校验失败 |
| 400 | `REASON_REQUIRED` | 驳回、遗失、弃用、库内损坏、验收修订缺少原因说明 |
| 401 | `AUTH_REQUIRED` | 未登录或 Session 已失效 |
| 401 | `AUTH_INVALID_ACCOUNT` | 账号或密码错误 |
| 403 | `AUTH_ACCOUNT_DISABLED` | 账号已被停用 |
| 403 | `FORBIDDEN` | 角色越权、非本项目负责人、违反 BR-10 审批回避、无对象读权 |
| 403 | `CSRF_INVALID` | 缺失或无效的 `X-XSRF-TOKEN` |
| 404 | `NOT_FOUND` | 目标对象或文件不存在（或无权访问） |
| 409 | `CONFLICT` | 账号名或资产编号重复 |
| 409 | `CONFLICT_VERSION` | `expected_version` / `expected_revision` 过期（附 `current_version` 与 `latest_state`） |
| 409 | `IDEMPOTENCY_CONFLICT` | 同一 `Idempotency-Key` 复用于不同业务内容或目标 |
| 409 | `PROJECT_STATE_INVALID` | 项目当前状态不允许该操作 |
| 409 | `BATCH_STATE_INVALID` | 申请批次状态不允许该操作（附 `latest_state`） |
| 409 | `LINE_STATE_INVALID` | 明细或设备物理状态不允许该操作 |
| 409 | `GATE_PENDING_REQUEST` | 同项目已存在 `pending_approval` 申请（BR-30） |
| 409 | `GATE_CONFLICT` | 档期闭区间重叠或本单内部同实例区间重叠 |
| 409 | `GATE_AVAILABILITY` | 设备当前物理状态非 `available` |
| 409 | `GATE_REVIEW_INCOMPLETE` | 仍有明细未核查通过 |
| 409 | `GATE_CONFIRMATION_PENDING` | 仍有调配/增补待负责人确认 |
| 409 | `GATE_OPEN_LINES` | 仍有未终结明细或未归还设备，禁止结束或归档 |
| 409 | `RESERVATION_DISRUPTED` | 预约处于受阻状态（ISSUE-17），禁止出库 |
| 413 | `PAYLOAD_TOO_LARGE` | 上传文件超出 5 MB 限制 |
| 422 | `OUT_OF_BOOKING_WINDOW` | 早于 `planned_start` 或晚于 `planned_end`（ISSUE-10），禁止出库 |
| 422 | `GATE_EMPTY` | 提交清单或选中列表为空 |
| 422 | `GATE_EVIDENCE_REQUIRED` | 缺少交接总体照/位置、基准图或有效的特写证据 |
| 422 | `GATE_DAMAGE_INCOMPLETE` | 异常验收缺少损坏等级或损坏描述 |
| 422 | `GATE_RESPONSIBILITY_REQUIRED` | 异常验收缺少责任结论或具体责任人 |
| 422 | `SPEC_INVALID` | SPU 结构化规格参数不合法（CR-17） |
| 429 | `AI_QUOTA_EXCEEDED` | AI 每日额度或预算已达上限 |
| 504 | `AI_TIMEOUT` | 外部 AI 服务超时或调用失败 |
| 500 | `UNKNOWN` | 未预期服务端异常（附 `request_id`） |

---

## 四、接口总览（共 59 个操作 / 54 个路径，完整 Schema 见 `openapi.yaml`）

| 模块 | 端点范围 | 操作数 |
| :--- | :--- | :---: |
| 认证与系统账号 | `/api/auth/login\|logout\|me\|csrf`、`/api/accounts`、`/api/admin/users*` | 8 |
| 管理员总览与收件箱 | `/api/admin/overview`、`/api/admin/todos`、`/api/inbox` | 3 |
| 项目、申请与审批 | `/api/projects*`、`/api/requests*`、`/api/lines/{line_id}/review\|propose-change\|cancel`、`/api/confirmations*` | 20 |
| 交接、换机与验收 | `/api/handovers/*`、`/api/lines/{line_id}/inspect\|loss-*`、`/api/lines/inspect-batch`、`/api/inspections/{id}/amend` | 10 |
| 资产、配件、规格与受阻 | `/api/assets*`、`/api/accessories/*`、`/api/equipment-types*`、`/api/compatibility/check`、`/api/disruptions*` | 15 |
| 文件与 AI 建议 | `/api/files`、`/api/files/{evidence_id}`、`/api/ai/suggestions` | 3 |
