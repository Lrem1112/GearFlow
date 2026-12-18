# GearFlow 后端

Java 21、Spring Boot 4.1.3、Spring MVC、JDBC、Flyway、MySQL 8.4。与 #36 的同源 /api 契约对齐。已覆盖契约全部 59 个操作：认证与账号管理、管理员总览/待办、项目与申请、核查与审批、出库/归还、验收与遗失、资产台账、文件与 AI 建议。

## 本地运行

在 backend 目录创建仅本机使用的 .env 文件，设置 DB_PASSWORD 和 BOOTSTRAP_PASSWORD 为两个不同的随机密码（至少 12 个字符，至多 72 字节），本机 HTTP 调试另设 COOKIE_SECURE=false。运行以下命令。

```sh
docker compose up --build -d
docker compose logs -f app
```

访问 http://127.0.0.1:8080/actuator/health 查看 UP。数据库仅容器内可见。空库首次启动时提供 BOOTSTRAP_PASSWORD 才会创建器材管理员 manager，之后移除该变量并重建应用容器。重复启动不会重置密码。正式部署保留安全 Cookie 默认值，并使用 HTTPS 同源反代。切勿提交 .env。

本地已有 MySQL 时，创建 gearflow 库和仅有该库权限的 gearflow 用户，设置环境变量 DB_PASSWORD、DB_HOST、DB_PORT。使用 JDK 21 执行 ./mvnw verify 和 ./mvnw spring-boot:run（Windows 使用 .\mvnw.cmd）。迁移位于 src/main/resources/db/migration，合并前检查版本号冲突。

## 联调

- POST /api/auth/login 使用 JSON 字段 account、password。登录后保存 JSESSIONID，读取 XSRF-TOKEN Cookie 作为后续写请求的 X-XSRF-TOKEN 请求头。
- GET /api/auth/csrf 补发令牌。GET /api/auth/me 恢复登录态。GET /api/accounts 列出启用账号。POST /api/auth/logout 注销。
- 会话存于 MySQL，空闲 30 分钟失效。新控制器通过 @RequestAttribute("actor") 获取当前用户并检查业务权限。
- 在隔离的本机 HTTP 环境中，将首次启动密码设置到当前终端的 BOOTSTRAP_PASSWORD 环境变量，执行 python tests/smoke.py。脚本仅使用 Python 3 标准库，检查登录、令牌轮换、未授权访问和退出。

## 资产模块联调

本模块对应 #36 的 Assets 分组。所有请求需要会话。写入资产、规格、配件和复核记录需要 equipment_manager 权限。业务写请求使用 UUID v4 格式的 Idempotency-Key，同一意图重试时保留原键。相同键、不同参数或目标将返回 409。配件删除兼容契约中未带键的调用。规格比对是只读 POST，仅检查登录和 CSRF。

### 从空库开始

空库不预置型号或设备。联调时可在 backend 目录执行以下命令，导入来自 #38 前端示例的 11 条型号。已有型号不会被覆盖。示例规格只用于功能测试。

```sh
docker compose cp tests/catalog.sql db:/tmp/catalog.sql
docker compose exec db sh -c 'MYSQL_PWD="$MYSQL_PASSWORD" mysql -ugearflow gearflow < /tmp/catalog.sql'
```

1. GET /api/equipment-types 选择型号。POST /api/files 使用 multipart 字段 file 和 purpose=baseline 上传 JPEG 或 PNG（最大 5 MB、2400 万像素）。返回 evidence_id。未绑定照片仅上传者可在 24 小时内读取；绑定后按业务对象授权：器材管理员可读取全部业务照片，项目成员可读取本项目的交接/验收证据。私有卷路径为 /app/private-evidence。
2. POST /api/assets 传 asset_code、type_id、storage_location、condition、serial_number、note、evidence_id。与 #38 保持一致，入库需要外观图。GET /api/assets/{asset_code} 查询详情，后续写操作使用 instance_id。编号和序列号唯一，设备弃用后保留。
3. 变更设备状态时带上 version 对应的 expected_version，更新型号规格时带上 spec_revision 对应的 expected_revision。后台在实例锁内复核状态和传入的版本。损坏登记可绑定 purpose=damage_closeup 的照片。
4. 维修完成只更新物理状态。GET /api/disruptions?status=open 列出待复核记录。POST /api/disruptions/{id}/review-recovery 逐条检查设备状态、预约有效性、结束日期和闭区间冲突。

### 跨模块接入点

- 审批通过时由审批模块写入 reservation。按 instance_id 排序锁定 equipment_instance，再校验档期和写入预约。此表的 valid 状态表示已审批待出库，checked_out 表示已出库，released 不占用档期。
- 交接模块在同一事务锁定实例后检查受阻记录、日期窗口及物理状态，出库时复制 accessory 为快照。取消预约更新为 released 后关闭受阻记录。损坏验收和遗失写入 markAffected，事件名分别为 damage_inspection 和 loss。
- 收件箱由 `change_confirmation`（待负责人确认的调配）、`loss_confirmation`（待确认遗失）和 `reservation_disrupted`（受阻预约）实时聚合，按 target_user_id 过滤，不额外建表。
- 资产详情的 handovers、inspections、loss_closure、disruptions 已由 V3 工作流表接入。文件接口支持四类用途（baseline / handover_general / inspection_general / damage_closeup），交接与验收照片按项目成员对象鉴权读取。未绑定的过期文件已禁止读取和绑定，磁盘清理需接入统一清理任务。

## 工作流模块（V3）

本分支基于 `feat/asset-lifecycle`（内容包含 #39 与 #40），合并顺序为 #39 → #40 → 本分支。`V3__workflow.sql` 新增 project、project_member、borrow_request、borrow_line、lead_confirmation、handover_record、handover_evidence、accessory_snapshot、return_declaration、inspection_record、loss_closure、emergency_swap 与 id_sequence，并把 asset_evidence 扩展为多态证据（target_type）。

- 立项与申请：`POST /api/projects`、`requests/initial`、`requests/supplement`、`PUT /api/requests/{id}`、`resubmit`、`reopen-draft`。BR-30 通过同项目 pending_approval 唯一性保证。
- 核查与审批：BR-10 在服务端强制校验（操作者不能是本项目设备负责人）；整单批准在实例行锁内校验核查、调配确认、可用性与档期后写入 reservation。
- 交接与验收：出库校验 `planned_start <= today <= planned_end`、受阻状态与有效预约；归还包括负责人申报、库房签收、补录留证；验收区分完好/损坏/缺件，损坏照片必须带 damage_closeup。交接/归还照片必须 `purpose=handover_general` 且上传 24 小时内；过期文件不能绑定。
- 状态收口：初始申请被驳回时项目进入 `rejected`，`reopen-draft` 回 `draft`、`resubmit` 直接回 `pending_approval`；追加申请也可 `reopen-draft` 后由 `resubmit` 提交，避免草稿无出口。
- 管理员：`/api/admin/users`（system_admin）、`/api/admin/overview`、`/api/admin/todos`（equipment_manager）；AI 建议只从 equipment_type 目录选型，不臆造型号，详见下节。
- 账号创建接口的 `password` 在契约中是可选项；未提供时服务端生成一次性初始密码并在响应的 `initial_password` 字段返回。

## AI 建议（V4 / DeepSeek）

`POST /api/ai/suggestions` 是「自带密钥（BYOK）」网关：**请求体必须携带 `api_key`（`project_id` 为可选：新建立项表单可不传，传入时校验设备负责人与可编辑项目状态）**（`base_url`、`model` 可覆盖默认值），否则返回 400 `AI_KEY_REQUIRED`；后端不再提供服务器级默认 key。仅**草稿/活跃/待审可编辑项目的设备负责人**（或新建项目填报阶段的非系统管理员）可调用（UC-11 / CR-16），`base_url` 强制 HTTPS 且 host 必须在 `AI_ALLOWED_HOSTS` 白名单内（拒绝回环、私网与链路本地地址，防止 SSRF）。前端在「AI 建议」抽屉的「API 设置」里填写，key 仅保存在浏览器 localStorage，但会随请求体发送到服务端代理转发——服务端不持久化、不记日志。可配置的环境变量：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `AI_BASE_URL` | `https://api.deepseek.com` | 兼容 OpenAI 协议的服务地址，自动拼接 `/chat/completions` |
| `AI_MODEL` | `deepseek-chat` | 默认模型名；请求体 `model` 可覆盖（最长 64 字符） |
| `AI_TIMEOUT_SECONDS` | `15` | 单次调用超时（1–15 秒，需小于前端 20 秒超时） |
| `AI_DAILY_QUOTA` | `20` | 单账号每日调用上限（按 Asia/Shanghai 自然日）；`<=0` 表示不限制 |
| `AI_ALLOWED_HOSTS` | `api.deepseek.com` | 逗号分隔的允许调用域名白名单（客户端 `base_url` 只能指向这些 host） |
| `AI_CONNECT_TIMEOUT_SECONDS` | `5` | 连接超时（1–15 秒） |

- 发送给模型的只有拍摄描述与器材类型目录的最小字段（`type_id`、`category_code`、`name`、`model`），不含项目名、账号、规格等其他数据。
- `HttpRequest.timeout` 只覆盖到响应头返回；响应体读取在虚拟线程中按同一 `AI_TIMEOUT_SECONDS` 剩余预算限时，覆盖 DeepSeek 官方接口提前返回 chunked 响应头、随后才流式输出响应体的场景。
- `max_tokens` 固定为 4096，为 `deepseek-flash` 等推理型模型的 `reasoning_content` 预留预算，避免 `finish_reason=length` 截断 JSON。
- 模型输出在服务端按 `equipment_type` 校验：目录外型号 `matched=false`（前端不可一键采纳），命中的 `LEN`/`BAT` 相对首个命中 `CAM` 用 `Catalog.compare` 计算 `compatibility`，`suggestion_id` 由服务端重编号。降级规划器同样保留 `compatibility="unknown"`，与 LLM 路径保持一致的「未知兼容性禁止一键采纳」门禁。
- 调用失败（无 key / 超时 / 网络异常 / 非 2xx / 输出无法解析）不会阻塞手动选型：无 key 直接 400 `AI_KEY_REQUIRED`，其余失败回退到确定性目录规划器并返回 `degraded=true` 与中文 `degrade_reason`，不自动重试；失败的调用同样计入每日配额。
- 每日配额在短事务内原子检查并预留（`account` 行锁串行化同一账号的并发请求），外部调用前先写入 `pending`、调用后兜底更新结果，避免并发突破额度或残留 `pending`。`HttpClient` 为应用级单例，单次响应体读取上限 2 MB。
- `V4__ai.sql` 新增 `ai_call_log` 记录每次真实模型调用的账号、模型、结果、HTTP 状态与耗时（不记录提示词、描述、响应正文或密钥）；达到配额返回 429 `AI_QUOTA_EXCEEDED`。

### 验证

Maven test 运行规格单元测试。真实接口测试只在隔离的本地 Compose 项目执行，须在终端设置 DB_PASSWORD、BOOTSTRAP_PASSWORD、COOKIE_SECURE=false 及独立的 COMPOSE_PROJECT_NAME=gfaccept，确保本机 8080 端口空闲。使用测试专用密码。

```sh
docker compose up --build -d
# 等待 /actuator/health 返回 UP
python tests/smoke.py
python tests/assets.py
python tests/workflow.py
docker compose down
```

资产测试会导入型号、写入设备和模拟预约，并创建临时成员账号测试权限和停用行为，测试结束后移除该账号。工作流测试覆盖立项→提交→核查→调配确认→审批→出库→归还→签收→验收→完成→归档，以及 BR-10、驳回重提、遗失关闭、应急换机、账号管理与 AI 建议。不得连接共享库或生产库。AI 建议的集成断言不依赖公网：无 key 拒绝、SSRF 白名单拦截、非负责人拒绝、非草稿项目门禁均在本地完成；只有设置了 `AI_API_KEY` 时才真实调用模型（结果不再完全确定），未设置时跳过该段。
