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
└── poc/                       # 6 项核心设计 PoC + Playwright 首屏测试套件与 JSON 实测报告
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
  - 后端：`.\mvnw.cmd test`（15 条 JUnit 单测：`CatalogTest` 2 + `AiPlannerTest` 13），以及 `backend/tests/` 的 `smoke.py`、`assets.py`、`workflow.py` 集成测试与 `poc/` 6 项 PoC 套件。

---

## 3.2 本地整栈运行与试用说明

> 提示：本系统以**根目录 `compose.yaml` 整栈启动**作为标准验收方式（包含 Caddy 入口、Vue 前端、Spring Boot 后端与 MySQL 8.4）。

### 3.2.1 一键启动整栈（Windows PowerShell / Linux Bash 通用）

1. **前置条件**：已安装并启动 Docker Desktop（或 Docker Engine + Compose v2）；如需运行 `seed.py` 或 PoC 脚本，本机具备 Python 3.10+。
2. **准备根环境变量**：在仓库根目录复制模板并设置两个不同的随机密码（建议 16–32 位字母数字）：
   ```powershell
   Copy-Item .env.example .env
   # 编辑 .env：设置 DB_PASSWORD 与 BOOTSTRAP_PASSWORD，本机 HTTP 调试保留 COOKIE_SECURE=false
   ```
   > 若希望快速体验全部业务数据，**不需手动向空库导 SQL**，可直接运行第 4 步 `test-data/seed.py`。
3. **构建并启动整栈**：
   ```powershell
   docker compose up --build -d
   docker compose ps
   # 确认 ingress / backend / db 均健康；访问 http://127.0.0.1:8080/
   ```
   > 注：整栈无需配置外部 `AI_API_KEY` 即可零报错启动；登录任意普通成员或库管员后，在「申请借用 → AI 建议 → API 设置」中填入自己的 DeepSeek Key 即可体验 BYOK 推荐（密钥仅留存在浏览器 `localStorage`）。
4. **导入可重复测试数据与试用账号（推荐）**：
   先在 `backend/.env` 配置相同的 `DB_PASSWORD`、`BOOTSTRAP_PASSWORD` 与 `COOKIE_SECURE=false`（`seed.py` 会在独立容器或 `backend/` 环境下重置库与证据卷）：
   ```powershell
   # 选项 A：空白基线（3 个账号 + 11 个型号目录，无项目与设备）
   python test-data/seed.py empty --yes

   # 选项 B：完整演示基线（3 账号 + 11 型号 + 31 台设备 + 12 个覆盖全流程的项目）
   python test-data/seed.py full --yes
   ```
   - 预置试用账号（密码均为 `.env` 中的 `BOOTSTRAP_PASSWORD`）：
     - `manager`（设备库管理员 `equipment_manager`）
     - `sysadmin`（系统管理员 `system_admin`）
     - `member1`（普通成员 `member`，11 个演示项目的设备负责人；`PRJ-0011` 特意由 `manager` 担任负责人以演示 BR-10 回避）
   - 若仅按 `backend/` 单独启动后端做接口调试（无前端 `ingress`），可在 `backend/` 执行 `docker compose up --build -d` 并用 `docker compose cp tests/catalog.sql db:/tmp/catalog.sql` 导入 11 条示例型号后配合 `frontend/` `pnpm dev` 联调。
5. **复现全部 6 项 PoC 实测**：
   ```powershell
   # 使用独立项目名 gfpoc 隔离运行，结束后自动清理测试容器与卷
   python poc/run_all.py
   ```
6. **停止整栈**：`docker compose down`（保留数据库与图片持久卷）或 `docker compose down -v`（清空数据重置）。

---

## 3.3 当前实现覆盖范围与明确留白边界

### 3.3.1 已完整涵盖的功能与非功能范围

- **端到端核心业务闭环**：账号管理（`P10`）→ 资产入库/配件/规格兼容/维保淘汰/受阻复核（`P2` / `P5`）→ 立项与实例勾选借用/重提修改（`P6` / `P7`）→ 逐件核查/调配确认/BR-10 回避/整单批准（`P3` / `P8`）→ 出库冻结快照/应急换机/归还申报签收（`P9` / `P4`）→ 完好/损坏/缺件验收/修订/遗失关闭/项目归档（`P4` / `P6`）。
- **核心非功能基线**：实例行锁并发控制、数据库生成列唯一索引、幂等重放先鉴权与防存在性探测、私有图片对象级鉴权、双网络容器隔离与持久化恢复、BYOK AI 网关与本地降级。

### 3.3.2 明确未涵盖（留白）的部分

| 未涵盖项目 | 当前真实状态与边界 | 对应说明出处 |
| :--- | :--- | :--- |
| **公网部署、域名与 TLS 证书** | 仓库已备生产 `deploy/Caddyfile`，但未购置主机/域名/证书，未执行公网压测 | `deploy/README.md`、`POC_REPORT.md` §6 |
| **AI 建议内容覆盖率人工评估** | 未构建人工标注的典型拍摄场景集，**未宣称满足** SRS §7.8.3「必要器材覆盖率 ≥90%」目标 | `POC_REPORT.md` §5 |
| **AI Token/费用计量与百元熔断** | `ai_call_log` 仅统计每日次数与状态，未解析 `usage` Token/费用，未实现总预算熔断 | `V4__ai.sql`、`POC_REPORT.md` §5 |
| **提前归还同日保护（`return_day_guard`）** | `V3`–`V5` 迁移与后端校验暂未创建 `return_day_guard` 冷却表与当日拦截逻辑，当前按直接缩减结束日释放占用（已于 `POC_REPORT.md` §5 披露） | `07-待解决议题与风险.md`、`POC_REPORT.md` §5 |
| **24h 临时图片物理清理定时任务** | 已实现未绑定超 24h 鉴权拒绝读取与绑定，但无后台 Cron 物理删除孤儿文件 | `Evidence.java`、`POC_REPORT.md` §5 |
| **审计表拆列与独立 DDL 数据库账号** | `asset_audit` 采用 6 列精简结构（`operation_id` 存于 `asset_command`）；Flyway 与业务共用 `gearflow` 账号 | `V2__assets.sql`、`POC_REPORT.md` §5 |
| **范围外与后期扩展边界** | 低值耗材数量库存（`ISSUE-20`）按范围决议排除出本期；线上修改已验收损坏结论的纠错审批工单（`ISSUE-06`）、多级审批（`ISSUE-13`）与主动提醒（`ISSUE-15`）未纳入本期；不支持窗口外提前/逾期特批出库（按 `ISSUE-10` 固定规则须改期重批） | `07-待解决议题与风险.md` |
