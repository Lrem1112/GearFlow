# 工件 3：原型与概念验证（Prototype and PoC）

> **仓库地址**：`https://github.com/Lrem1112/GearFlow`（代码实现基线：`fb9f972`）  
> **线上部署状态**：无公网在线实例；提供一键可复现的本地 Docker Compose 整栈与可重复测试数据生成器（`test-data/seed.py`）。

---

## 3.1 代码库结构与实现盘点

GearFlow Part III 已建成前后端分离、同源反代、持久化隔离的可运行原型，核心工程模块与契约对应关系如下：

```text
GearFlow/
├── compose.yaml               # 根目录整栈编排（ingress + backend + db，双网络隔离）
├── .env.example               # 整栈环境变量模板（含 6 项可选 AI_* 变量）
├── api/openapi.yaml           # OpenAPI 3.0.3 单一契约（54 路径 / 59 操作 / 77 Schema）
├── deploy/                    # Caddyfile（正式 HTTPS）与 Caddyfile.local（本机 HTTP）
├── frontend/                  # Vue 3.5 + TS 5.9 + Vite 7.1 前端（P0–P10 共 11 屏，26 条单测 + E2E）
├── backend/                   # Java 21 + Spring Boot 4.1.3 后端（11 控制器 59 映射，Flyway V1–V5，15 条单测）
├── test-data/                 # 可重复测试数据集脚本（seed.py empty / full）
└── poc/                       # 自动化 PoC 验证套件（PoC 1–6 + 配套分支补充的 PoC 7 AI 质量实测）与 JSON 实测报告
```

### 3.1.1 后端接口与控制器盘点（54 路径 / 59 HTTP 操作）

经核对 `api/openapi.yaml` 与 `backend/src/main/java/cn/gearflow/` 全部 11 个 MVC 控制器，59 个 HTTP 端点已全部落地，按契约模块分组如下：

| 契约模块 | OpenAPI 操作数 | 对应 Java 控制器 | 覆盖的核心能力 |
| :--- | :---: | :--- | :--- |
| **Auth** | 8 | `Auth.java` (5) + `AdminApi.java` (3) | CSRF 令牌下发、登录、会话恢复、启用账号查询、退出登录；系统管理员用户列表、创建与编辑停用 |
| **Admin** | 2 | `AdminApi.java` (2) | 管理员四类待办统计总览（`/api/admin/overview`）与游标分页待办抽屉（`/api/admin/todos`） |
| **Projects** | 14 | `Projects.java` (14) | 收件箱、立项、详情/设备/批次查询、初始/追加申请、修改、重提、退回草稿、取消明细、拍摄完成与归档 |
| **Review** | 7 | `Reviews.java` (7) | 逐行/批量核查、取消核查、调配换机、负责人确认、整单批准与驳回（含 BR-10 回避校验） |
| **Handover** | 5 | `Handovers.java` (5) | 逐件出库（含配件快照冻结）、两阶段应急换机、归还申报、实物签收、补录归还总体留证 |
| **Inspection** | 5 | `Inspections.java` (5) | 逐件/批量验收、追加式验收修订、遗失登记与负责人确认关闭 |
| **Assets** | 15 | `Assets.java` (10) + `Catalog.java` (3) + `Disruptions.java` (2) | SPU 型号与结构化规格校验、SKU 入库与生命周期命令（维修/淘汰/配件）、受阻预约收件箱与复核放行 |
| **Files** | 2 | `Evidence.java` (2) | 多用途图片上传（`baseline`/`handover_general`/`inspection_general`/`damage_closeup`，≤5 MB）与对象级鉴权读取 |
| **AI** | 1 | `AiApi.java` (1) + `AiPlanner.java` | BYOK 选型建议网关（SSRF 白名单、每日配额行锁、虚拟线程预算超时、本地目录规则降级） |
| **合计** | **59** | **11 控制器（59 HTTP 映射）** | 100% 对齐 `api/openapi.yaml` 54 条路径 / 77 个 Schema |

### 3.1.2 数据库迁移与数据对象盘点（Flyway `V1`–`V5`）

| 迁移脚本 | 新增表 / 视图 / 约束 | 核心作用 |
| :--- | :--- | :--- |
| `V1__identity.sql` | 3 表：`SPRING_SESSION`、`SPRING_SESSION_ATTRIBUTES`、`account` | 账号与 BCrypt 哈希、全局角色、停用状态及 JDBC 会话持久化 |
| `V2__assets.sql` | 8 表 + 1 视图：`equipment_type`、`equipment_instance`、`accessory`、`asset_evidence`、`asset_command`、`asset_audit`、`reservation`、`reservation_disruption`；视图 `disruption_inbox` | SPU/SKU 两级台账、结构化规格、幂等命令缓存、追加式审计、自然日闭区间预约与受阻收件箱 |
| `V3__workflow.sql` | 14 表：`project`、`project_member`、`borrow_request`、`borrow_line`、`lead_confirmation`、`handover_record`、`handover_evidence`、`accessory_snapshot`、`return_declaration`、`return_declaration_line`、`inspection_record`、`loss_closure`、`emergency_swap`、`id_sequence` | 全借还工作流状态、修订历史、配件冻结快照、两阶段应急换机、多态证据与单号分配器 |
| `V4__ai.sql` | 1 表：`ai_call_log` | 按账号与自然日统计每日调用额度（`outcome` / `http_status` / `latency_ms`），不存密钥与提示词正文 |
| `V5__request_pending_slot.sql` | 修改 `borrow_request`：新增 `STORED GENERATED` 列 `pending_slot` 与唯一索引 `uq_request_project_pending` | 在数据库层兜底“同一项目至多一张待审批申请”（`pending_approval` 为 1，其余为 `NULL`） |

### 3.1.3 前端界面与自动化测试盘点

- **11 屏业务页面（`frontend/src/views/`）**：`Login`（P0）、`Dashboard`（P1）、`Assets`（P2）、`Review`（P3）、`Inspect`（P4）、`AssetHistory`（P5）、`Projects`（P6）、`Apply`（P7）、`ConfirmDrawer`（P8）、`Handover`（P9）、`Users`（P10），全部在单一路由下适配桌面与 390px 移动窄屏。
- **自动化验证底座**：
  - 前端：`pnpm typecheck`、`pnpm build`、`pnpm test:unit`（5 个测试文件共 26 条单测：`auth-router.spec.ts` 5、`dashboard.spec.ts` 3、`http.spec.ts` 8、`idempotency.spec.ts` 3、`mock-gates.spec.ts` 7）、`pnpm test:e2e`（Playwright Mock 双视口 + 本地 OpenAPI 契约故障注入服务）；
  - 后端：`.\mvnw.cmd test`（15 条 JUnit 单测：`CatalogTest` 2 + `AiPlannerTest` 13），以及 `backend/tests/` 的 `smoke.py`、`assets.py`、`workflow.py` 集成测试与 `poc/` 自动化 PoC 套件（含配套分支 `feat/poc-ai-quality` 新增的 `poc_07_ai_quality.py` 14 场景 AI 内容质量实测）。

---

## 3.2 本地整栈运行与试用说明

> 提示：本系统以**根目录 `compose.yaml` 整栈启动**作为标准验收方式（包含 Caddy 入口、Vue 前端、Spring Boot 后端与 MySQL 8.4）。

### 3.2.1 一键启动整栈（Windows PowerShell / Linux Bash 通用）

1. **前置条件**：已安装并启动 Docker Desktop（或 Docker Engine + Compose v2）；如需运行 `seed.py` 或 PoC 脚本，本机具备 Python 3.10+。
2. **方式 A：根目录 `compose.yaml` 整栈启动（含前端 `ingress` + 后端 + MySQL，标准验收方式）**：
   在仓库根目录复制模板并设置两个不同的随机密码（建议 16–32 位字母数字）：
   ```powershell
   Copy-Item .env.example .env
   # 编辑 .env：设置 DB_PASSWORD 与 BOOTSTRAP_PASSWORD，本机 HTTP 调试保留 COOKIE_SECURE=false
   docker compose up --build -d
   docker compose ps
   # 确认 ingress / backend / db 均健康；访问 http://127.0.0.1:8080/
   ```
   > 注：整栈无需配置外部 `AI_API_KEY` 即可零报错启动；空库如需导入 11 条示例型号，可在启动后执行 `Get-Content backend/tests/catalog.sql -Raw | docker compose exec -T db sh -c 'MYSQL_PWD="$MYSQL_PASSWORD" mysql -ugearflow gearflow'`。登录任意普通成员或库管员后，在「申请借用 → AI 建议 → API 设置」中填入 DeepSeek Key 即可体验 BYOK 推荐（密钥仅留存在浏览器 `localStorage`）。
3. **方式 B：预置全流程测试数据集联调（`backend/` + `test-data/seed.py` + 前端 `pnpm dev`）**：
   `test-data/seed.py` 针对 `backend/compose.yaml` 操作并占用 `127.0.0.1:8080`；**运行前请先停止方式 A 的根目录整栈**（`docker compose down`）以免 8080 端口冲突。先在 `backend/.env` 配置 `DB_PASSWORD`、`BOOTSTRAP_PASSWORD` 与 `COOKIE_SECURE=false`，再执行：
   ```powershell
   # 选项 1：空白基线（3 个账号 + 11 个型号目录，无项目与设备）
   python test-data/seed.py empty --yes

   # 选项 2：完整演示基线（3 账号 + 11 型号 + 31 台设备 + 12 个覆盖全流程的项目）
   python test-data/seed.py full --yes
   ```
   随后在 `frontend/` 执行 `pnpm dev --host 127.0.0.1` 访问本地开发页。预置试用账号（密码均为 `backend/.env` 中的 `BOOTSTRAP_PASSWORD`）：
   - `manager`（设备库管理员 `equipment_manager`）
   - `sysadmin`（系统管理员 `system_admin`）
   - `member1`（普通成员 `member`，11 个演示项目的设备负责人；`PRJ-0011` 特意由 `manager` 担任负责人以演示 BR-10 回避）
4. **复现自动化 PoC 验证套件**：
   在当前终端设置 `DB_PASSWORD` 与 `BOOTSTRAP_PASSWORD`（先停止占用 8080 的其他容器）；若需连同运行 PoC 6（AI 网关）与配套分支 `feat/poc-ai-quality` 中的 PoC 7（AI 质量探索性观测），另须设置 `AI_API_KEY`（未设时仅运行 PoC 1–5 与 Playwright 首屏）：
   ```powershell
   # 使用独立项目名 gfpoc 隔离运行，结束后自动清理测试容器与卷
   python poc/run_all.py
   ```
5. **停止整栈**：`docker compose down`（保留数据库与图片持久卷）或 `docker compose down -v`（清空数据重置）。

---

## 3.3 当前实现覆盖范围与明确留白边界

### 3.3.1 已完整涵盖的功能与非功能范围

- **端到端核心业务闭环**：账号管理（`P10`）→ 资产入库/配件/规格兼容/维保淘汰/受阻复核（`P2` / `P5`）→ 立项与实例勾选借用/重提修改（`P6` / `P7`）→ 逐件核查/调配确认/BR-10 回避/整单批准（`P3` / `P8`）→ 出库冻结快照/应急换机/归还申报签收（`P9` / `P4`）→ 完好/损坏/缺件验收/修订/遗失关闭/项目归档（`P4` / `P6`）。
- **核心非功能基线**：实例行锁并发控制、数据库生成列唯一索引、幂等重放先鉴权与防存在性探测、私有图片对象级鉴权、双网络容器隔离与持久化恢复、BYOK AI 网关与本地降级。

### 3.3.2 明确未涵盖（留白）的部分

| 未涵盖项目 | 当前真实状态与边界 |
| :--- | :--- |
| **公网部署与 HTTPS** | 已备 `deploy/Caddyfile`，本阶段仅在本地回环 HTTP 验收，未购置主机/域名与证书 |
| **高频拍摄套件预设与上下文感知 AI** | 未实现固定拍摄场景的一键套件模板；AI 网关当前仅传 4 字段静态型号表，未注入 `structured_specs`、实时库存上限与项目已选清单，且缺少费用熔断 |
| **提前归还同日保护（`ISSUE-08`）** | `V3`–`V5` 未创建 `return_day_guard` 冷却表，当前按缩减结束日释放库存 |
| **运维清理与账号隔离** | 24h 过期未绑定图片已禁读但缺物理清理 Job；`asset_audit` 维持 6 列精简结构；Flyway 与运行时共用数据库账号 |
| **范围外边界** | 低值耗材数量库存（`ISSUE-20`）、线上覆写已验收损坏结论（`ISSUE-06`）、窗口外特批出库（`ISSUE-10`）、多级审批（`ISSUE-13`）与主动提醒（`ISSUE-15`）均未纳入本期 |
