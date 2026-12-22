# GearFlow PoC 实证套件

本目录用于 GearFlow Assignment 3（Part III）的 5 项非 AI 核心架构设计概念验证（PoC）：并发与约束、幂等与版本、交接留证、权限审计、部署隔离/重启恢复、31 台与 80 台设备性能基线，以及 Playwright 首屏加载；在设置 `AI_API_KEY` 后，还会依次执行可选 PoC 6（AI 建议网关延迟、超时、配额并发、降级与密钥/提示词边界）与 PoC 7（14 场景 / 16 次真实调用 AI 内容质量探索性观测，非门禁）。所有脚本只使用 Python 3 标准库；前端测量复用 `frontend/node_modules` 中已安装的 Playwright，不新增 npm 依赖。

## 目录结构

```text
poc/
├─ common.py                         # HTTP 会话、SQL/Compose 辅助、PNG 生成、结果记录器
├─ poc_01_concurrency.py             # PoC 1：并发批准、整单回滚、数据库唯一约束
├─ poc_02_idempotency_version.py     # PoC 2：幂等重放、过期版本、降权重放
├─ poc_03_handover_evidence.py       # PoC 3：交接/证据解耦、异常验收 422、图片鉴权
├─ poc_04_authz_audit.py             # PoC 4：权限矩阵、BR-10、验收追加修订
├─ poc_05_deploy_recovery_perf.py    # PoC 5：部署隔离、重启恢复、性能与锁等待
├─ poc_06_ai_gateway.py              # PoC 6：AI 网关延迟、超时、配额并发、降级与密钥/提示词边界（需 AI_API_KEY）
├─ poc_07_ai_quality.py              # PoC 7：AI 建议内容质量探索性观测（14 场景 / 16 次非降级调用，需 AI_API_KEY，非门禁）
├─ measure_frontend_fcp.mjs          # Playwright：P1/P2/P6 首屏加载
├─ run_all.py                        # 一键运行 + JSON 驱动的 POC_REPORT.md 生成
├─ report_metadata.json              # 缺陷修复记录、未纳入项、边界观察（报告文本数据源）
└─ results/
   ├─ poc_01_concurrency.json
   ├─ poc_02_idempotency_version.json
   ├─ poc_03_handover_evidence.json
   ├─ poc_04_authz_audit.json
   ├─ poc_05_deploy_recovery_perf.json
   ├─ poc_05_frontend_perf.json
   ├─ poc_06_ai_gateway.json
   ├─ poc_07_ai_quality.json
   └─ POC_REPORT.md
```

## 前置条件

1. Docker Desktop / Docker Engine 与 Compose v2 可用。
2. Python 3.10+；本套件不依赖第三方 Python 包。
3. Node.js 22+，且 `frontend/node_modules` 已安装（`pnpm install`）。
4. Playwright Chromium 已安装：`cd frontend; pnpm exec playwright install chromium`。
5. 当前 shell 设置以下环境变量（不要在仓库中创建或提交 `.env`）：
   - `DB_PASSWORD`：MySQL 业务账号密码。
   - `BOOTSTRAP_PASSWORD`：空库首次启动时 `manager` 的初始密码。
   - 可选：`AI_API_KEY`：独立测试用的 DeepSeek API Key（BYOK，仅用于 PoC 6 与 PoC 7 的请求体；未设置时 `run_all.py` 跳过 PoC 6/7，结果报告仅保留已有 JSON）。不要把它写入 `.env`、脚本或结果文件。
   - 可选：`GF_POC_BASE_URL`（默认 `http://127.0.0.1:8080`）、`APP_PORT`（默认 `8080`）；如使用自定义兼容 OpenAI 网关，再设置 `AI_BASE_URL`、`AI_MODEL`、`AI_ALLOWED_HOSTS`（须为 HTTPS 且列入白名单）。
6. 端口 `127.0.0.1:8080` 未被其它进程占用。PoC 只操作 Compose 项目 `gfpoc`，不会触碰其它栈。

PowerShell 示例（把占位值替换为本地随机密码，命令历史中也不要保留真实密码）：

```powershell
$env:DB_PASSWORD = "replace-with-a-local-random-password"
$env:BOOTSTRAP_PASSWORD = "replace-with-another-local-random-password"
$env:GF_POC_BASE_URL = "http://127.0.0.1:8080"
$env:AI_API_KEY = "sk-your-dedicated-test-key"   # 仅跑 PoC 6/7 时需要
```

## 一键运行（推荐）

在仓库根目录 `GearFlow/`：

```powershell
python poc/run_all.py
```

默认流程：

1. `docker compose -p gfpoc down -v --remove-orphans` 清理旧测试栈；
2. `docker compose -p gfpoc up -d --build` 启动隔离整栈并等待入口就绪；
3. 依次运行 `poc_01` ～ `poc_04`；
4. 在 PoC 4 后重置一次 `gfpoc` 卷，使 PoC 5 从干净数据建立 **31 台 / 80 台** 基线；
5. 运行 `poc_05`；
6. 在规模 B 数据仍就绪时运行 `node poc/measure_frontend_fcp.mjs`；
7. 若设置了 `AI_API_KEY`，先运行 `poc_06_ai_gateway.py`（真实 DeepSeek 延迟采样、提示词注入边界、配额并发、超时降级与全库/日志零泄露扫描），随后重置至干净 31 台基线并运行 `poc_07_ai_quality.py`（14 场景 / 16 次非降级探索性内容观测）；
8. 从全部 JSON 生成 `poc/results/POC_REPORT.md`；
9. 最后执行 `docker compose -p gfpoc down -v --remove-orphans` 清理容器、网络与卷。

复用当前正在运行的 `gfpoc`（不自动启动/清理）：

```powershell
python poc/run_all.py --skip-compose
```

`--skip-compose` 不会重置现有数据；如果该栈已被 PoC 1–4 使用，PoC 5 的规模 A 可能大于 31 台。需要严格 31 台基线时，请使用默认完整流程。

仅从现有 JSON 重新生成报告（不启动栈、不跑用例）：

```powershell
python poc/run_all.py --report-only
```

## 单脚本运行

```powershell
# 启动整栈（只发布 127.0.0.1:8080）
docker compose -p gfpoc up -d --build
docker compose -p gfpoc ps

# 单独跑 PoC 5（会真实执行 backend force-recreate 与 down/up，不带 -v）
python poc/poc_05_deploy_recovery_perf.py

# 规模 B 数据仍在时，测 P1/P2/P6 首屏
node poc/measure_frontend_fcp.mjs

# 只重生成报告
python poc/run_all.py --report-only

# 清理
docker compose -p gfpoc down -v
```

`poc_05_deploy_recovery_perf.py` 内部会：

- 检查 `docker compose -p gfpoc ps`：只有 `ingress` 发布 `127.0.0.1:8080->80/tcp`，`backend` / `db` 无宿主机端口；
- 检查 `ingress_net` / `data_net` 归属与 `data_net.Internal=true`，并在 `ingress` 内验证 `db:3306` 不可解析/连接；
- 验证 SPA 深链接返回 HTML，`/api` 与 `/api/nomatch` 未登录 401 JSON、登录后 404 JSON；
- 构造 baseline → 出库 handover → 归还 → 异常验收 `INS v1` → 追加修订 `INS v2` 的完整业务链；
- 复用重建前 Cookie 验证 Spring Session JDBC，并在整栈 `down` + `up -d` 后比对核心表行数、验收链、全部已绑定图片 SHA-256 与私有卷文件数；
- 在 31 台与 80 台设备规模下测量只读、并发只读、提交、审批/出库/验收、热点锁等待，并在规模 B 测量 3 档真实 PNG 上传。

前端脚本会读取 `poc/results/poc_05_deploy_recovery_perf.json` 的规模 B 计数做前置断言；若该文件不存在或未达到 80 台/20+ 项目，会直接失败，避免把非规模 B 的数字写进报告。

## 结果文件说明

| 文件 | 内容 |
| --- | --- |
| `poc/results/poc_01_concurrency.json` | 5 轮跨项目同实例并发批准、整单回滚、同单重复明细、生成列唯一索引直测 |
| `poc/results/poc_02_idempotency_version.json` | approve/checkout/inspect 顺序重放、同键并发、改参 409、过期版本、降权/停用重放 |
| `poc/results/poc_03_handover_evidence.json` | 上传失败不回滚接收、应急换机两阶段、异常验收 422、图片鉴权矩阵与 SHA-256 |
| `poc/results/poc_04_authz_audit.json` | 双维度权限矩阵、BR-10 回避、验收 v1→v2 修订链、审计敏感信息扫描 |
| `poc/results/poc_05_deploy_recovery_perf.json` | C5-1 隔离/分流、C5-2 重建/重启与 SHA-256、C5-3 31 vs 80 性能与热点锁等待 |
| `poc/results/poc_05_frontend_perf.json` | P1/P2/P6 各 N=10 的 DCL / load / appReady 与 console/pageerror |
| `poc/results/poc_06_ai_gateway.json` | C6-0 配置、C6-1 20 次真实延迟与结构校验、C6-2 注入边界、C6-3 配额并发、C6-4 降级/权限/SSRF 矩阵、C6-5 超时降级、C6-6 零落库/零日志扫描 |
| `poc/results/poc_07_ai_quality.json` | 14 场景 / 16 次非降级探索性观测：C7-1 7 场景品类试跑、C7-2 篮球赛 3 次可重复性与耗时、C7-3 规格敏感度（含未匹配项与 compatibility）、C7-4 全量越界与追加观测、C7-5 全局汇总与零泄露校验（非门禁） |
| `poc/results/POC_REPORT.md` | 完全由上述 JSON + `report_metadata.json` 生成的汇总报告（含各 JSON 独立 `finished_at` 时间戳） |

## 安全与清理

- 结果 JSON/Markdown 只记录账号、状态、耗时、哈希等证据；`BOOTSTRAP_PASSWORD` / `DB_PASSWORD` / `AI_API_KEY` 不会写入结果。`run_all.py --report-only` 及完整流程结束前都会扫描结果目录，发现真实密钥即失败。
- PoC 6 只把 `AI_API_KEY` 放进发往 `/api/ai/suggestions` 的请求体（BYOK），后端不持久化；脚本额外扫描 MySQL 全库 dump、backend + ingress 日志、容器环境变量与响应体，确认 Key 与注入 canary 命中均为 0，结果里只保存摘要哈希。
- 所有测试容器、网络与卷都在 Compose 项目 `gfpoc` 下；默认流程结束会执行 `docker compose -p gfpoc down -v --remove-orphans`。
- `--skip-compose` 不会自动清理，便于连续调试；调试结束请手动执行 `docker compose -p gfpoc down -v`。
- PoC 5 的整栈重启只执行 `down` / `up -d`，**绝不带 `-v`**，以验证 MySQL 与私有卷持久化。
