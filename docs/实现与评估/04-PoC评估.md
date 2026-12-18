# 工件 4：概念验证评估（PoC Evaluation）

> **实测数据来源**：[`poc/results/POC_REPORT.md`](../../poc/results/POC_REPORT.md) 与 `poc/results/poc_01..06*.json`（由 `poc/run_all.py` 从实测 JSON 自动渲染并完成密钥泄露扫描；数据截止 `2026-12-17T00:31:16+08:00`）。本文所有数据均取自真实运行结果，不外推未测量条件。

---

## 4.1 评估的问题、设计与假设

承接 Part II [06-待解决议题与风险.md §8.3](../设计工件/06-待解决议题与风险/06-待解决议题与风险.md#L49-L63) 与 ADR-SDD-01～09，本阶段设计了 **6 项可复现概念验证（PoC 1–6 + Playwright 首屏基线）共 31 条用例**，重点检验以下 6 个核心设计假设：

1. **PoC 1（并发批准与唯一性约束）**：`READ COMMITTED` + 按主键升序实例行锁 + 锁内闭区间重查 + `V5` 生成列唯一索引，能否在并发争用与同单冲突下保证「至多一单成功、整单回滚、每项目至多一张待审批」。
2. **PoC 2（幂等重放与过期版本控制）**：`asset_command` + 预期版本号能否阻止重复写入与旧版本覆盖他人状态，且在账号降权/停用后不因命中幂等缓存而越权泄露结果。
3. **PoC 3（交接与证据解耦）**：文件上传失败（伪造格式、截断图、超 5 MB）与应急换机第 2 阶段失败时，能否保留已发生的实物接收事实；异常验收在字段/特写缺失时是否严格返回 422；私有图片 `/api/files/{id}` 能否阻断非成员与系统管理员访问。
4. **PoC 4（权限边界与追加审计）**：全局角色 × 项目身份双维度矩阵、BR-10 审批回避（含应急换机）与验收追加修订（保留原结论链）是否生效，且审计与命令表零明文密码泄露。
5. **PoC 5（部署隔离、重启恢复与性能基线）**：`ingress_net` / `data_net (internal)` 双网隔离是否阻断 `ingress` 直连 MySQL；容器强制重建与 `down/up` 后业务表、会话 Cookie 与私有图片 SHA-256 是否 100% 一致；规模 A（31 台）/ 规模 B（80 台）是否满足 SRS §7.3 响应目标。
6. **PoC 6（AI 建议网关 BYOK 与韧性）**：接入真实兼容 OpenAI 模型后，能否满足 SRS §7.3（P95 ≤ 15s）与 §7.8 安全边界（SSRF 白名单、提示词注入校验、25 并发每日配额原子性、1s 超时平滑降级及服务端/数据库零密钥落盘）。

---

## 4.2 评估方法与实验环境

- **实测环境**：Windows 11（16 核），Docker Server 29.9.3 / Compose v5.7.1，隔离项目名 `gfpoc`，根目录整栈容器拓扑（`ingress` Caddy 2.9.1 + `backend` Spring Boot 4.1.3 / Java 21 + `db` MySQL 8.4）。
- **测试工具与防偏差设计**：
  - `poc/poc_01..06*.py` 仅使用 Python 3.14 标准库，直接通过 `ingress` 真实 HTTP 入口并发施压（`ThreadPoolExecutor` + `threading.Barrier` 同步起跑）并结合容器内 SQL 验证；
  - `poc/measure_frontend_fcp.mjs` 使用 Playwright 在同一 `BrowserContext` 下对 P1 / P2 / P6 执行 `N=10` 测量（记录热静态资源缓存下的 `appReady`、DCL 与 `load` P95）；
  - `poc/run_all.py` 在渲染报告后自动扫描结果目录，阻断密码与 `AI_API_KEY` 明文落盘。

---

## 4.3 评估结果总览（31/31 PASS）

| PoC | 验证主题 | 用例数 | 通过率 | 核心实测数据 |
| :--- | :--- | :---: | :---: | :--- |
| **PoC 1** | 并发批准与单待审批约束 | 5 | **5/5 (100%)** | 5 轮双人并发均恰好 `1×200 + 1×409 (GATE_CONFLICT)`；多明细部分不可用/同单重叠整单返 409 且 0 预约；相邻非重叠双批准 200；MySQL 直插重复 pending 触发 `ERROR 1062 (uq_request_project_pending)` |
| **PoC 2** | 幂等重放与过期版本 | 5 | **5/5 (100%)** | 顺序与并发同键重放均仅写 1 行（`X-Idempotency-Replayed: true`）；同键改参返 `409 IDEMPOTENCY_CONFLICT`；旧版本返 `409 CONFLICT_VERSION` 附最新状态；降权/停用重放返 `403 FORBIDDEN / AUTH_ACCOUNT_DISABLED`，0 缓存泄露 |
| **PoC 3** | 交接与证据解耦 | 4 | **4/4 (100%)** | 伪 PNG/截断图（400）/超 5.2MB（413）拒收后设备与明细保持 `awaiting_inspection`；应急换机 3 类阶段 2 失败均保留 `receive=1` 并支持同键/新键重试成功；7 类异常缺失全返 `422`；11 场景私有图鉴权全部符合预期 |
| **PoC 4** | 权限边界与追加修订 | 4 | **4/4 (100%)** | 18 项 RBAC 矩阵全过；BR-10 在核查/批量/调配/批准/驳回及应急换机 6 入口全返 `403`；验收修订形成 `INS-0004 (v1)` → `INS-0005 (v2)` 不可变链；9 类审计覆盖且 8 项敏感信息检查全 0 命中 |
| **PoC 5** | 部署隔离、恢复与性能 | 6 | **6/6 (100%)** | `data_net` 彻底隔离 `ingress`（解析/直连 `db:3306` 均失败）；重启前后 24 张业务表行数、Session Cookie 与 5 份证据 SHA-256 100% 一致；规模 B 常规只读 P95 ≤ 35.82 ms、10 并发 ≤ 56.90 ms、写流转 ≤ 58.38 ms、~4.5MB 上传 139.80 ms、热点 10 线程锁争用 `1×200 (34.92 ms) + 9×409 (P95 62.69 ms)`；Playwright `appReady` P95：P1 1182.06 ms、P2 203.08 ms、P6 911.94 ms |
| **PoC 6** | AI 网关（DeepSeek BYOK） | 7 | **7/7 (100%)** | 官方 `deepseek-flash` N=20 采样全部成功（0 降级，**P95 9069.76 ms** ≤ 15s）；提示词注入 3/3 命中目录且伪造型号不可采纳；25 并发配额恰好 `20×200 + 5×429`；16 项输入/SSRF 矩阵全过；`AI_TIMEOUT_SECONDS=1` 实测 `1092.94 ms` 超时降级；全库 `mysqldump`（72,911 B）与容器日志密钥/canary/系统提示词扫描 0 命中 |
| **合计** | **全量 PoC 套件** | **31** | **31/31 (100%)** | 全量通过，并驱动修复 `FIX-01`～`FIX-09` 共 9 项真实代码缺陷 |

---

## 4.4 PoC 暴露的真实缺陷与对最终方案的启示

PoC 过程并非“只跑通快乐路径”，而是通过并发交错、对抗性代码审查与真实模型采样挖出了 **9 项必须修正的真实工程缺陷（`FIX-01`～`FIX-09`）**，对系统最终形态产生决定性影响：

| 缺陷编号 | 暴露根因（如何发现） | 修复方案与架构启示 |
| :--- | :--- | :--- |
| **`FIX-01`** | `Workflow.conflicts()` 把所有待审批明细互相计入冲突，导致两个不同项目同时待审同一台设备时形成**双向 409 活锁**（PoC 1 初测暴露） | pending 冲突只限当前 `request_id` 内部重查，跨项目仅由已批准 `reservation` 互斥；并发控制不能靠“在审批前提前占锁”代替实例行锁 |
| **`FIX-02`** | `Inspections.doInspect()` 未判空直接 `Set.of(...).contains(null)` 引发 500 NPE（PoC 3 异常门禁探测暴露） | 显式判空返回可解释的 `422 GATE_DAMAGE_INCOMPLETE` / `GATE_RESPONSIBILITY_REQUIRED` |
| **`FIX-03`** | 仅靠应用层先查后写 `borrow_request` 无法兜底并发补充提交（架构对账暴露） | 落地 `V5__request_pending_slot.sql`（`STORED GENERATED` 列 + 唯一索引 `uq_request_project_pending`），以数据库不变量为最后防线 |
| **`FIX-04`** | `Workflow.cmd()` 先命中幂等缓存后鉴权，账号降权或停用后复用旧 `Idempotency-Key` 仍能拿到原结果（对抗性审查暴露） | **启示**：幂等缓存绝不能绕过当前会话的实时权限校验，必须先鉴权再查缓存 |
| **`FIX-05`** | `Handovers.checkout()` 直接锁 `borrow_line → equipment_instance`，与 `approve()`/`doInspect()` 的 `borrow_request → borrow_line → equipment_instance` 锁序相反，存在 AB-BA 死锁隐患（对抗性审查暴露） | 在 `checkout()` 先按升序锁定关联 `borrow_request`，全系统写路径遵循统一加锁偏序 |
| **`FIX-06`** | `Workflow.cmdIndependent()` 先写 `asset_command` 后鉴权，导致 403 请求留脏行；`Reviews`/`emergencySwap` 先查目标单据再校验库管角色导致 404 vs 403 存在性探测（对抗性审查暴露） | 鉴权移入事务首行（早于写入幂等行与读取业务主键），阻断越权探测与脏行残留 |
| **`FIX-07`** | `Inspections.amend()` 未校验责任人枚举且对非字符串入参直接 `.asString()` 导致 500（对抗性审查暴露） | 补齐类型校验（`400 FORM_INVALID`）与 `no_fault`/`user` 分支约束（`422`/`404`） |
| **`FIX-08`** | DeepSeek 官方接口 ~0.3s 即返回 chunked 响应头，JDK `HttpRequest.timeout` 仅覆盖响应头而不覆盖响应体读取，导致 `AI_TIMEOUT_SECONDS=1` 仍阻塞 5–6s（PoC 6 官方接口实测暴露） | **关键工程发现**：用 Java 21 虚拟线程读取响应体并按剩余预算 `future.get(remaining)` 等待，确保服务端硬超时在 1.09s 内稳定生效并降级 |
| **`FIX-09`** | `deepseek-flash` 等推理型模型先输出 `reasoning_content`，旧 `max_tokens=900` 被推理过程耗尽，导致真实调用约 29%（7/24）返回 `finish_reason=length` 空正文（PoC 6 官方接口实测暴露） | 提高 `AiPlanner.MAX_TOKENS = 4096` 并锁定单测，将真实采样降级率从 29% 降至 0%（20/20 成功） |

### 4.4.1 评估边界与模型对比启示

- **模型延迟敏感性**：PoC 6 先在某自定义代理（`DeepSeek-V4.1-Flash`）测得连续 3 次超时（单次探测 ~28s），如实记录不达标后切换为 DeepSeek 官方 `deepseek-flash` 才满足 P95 ≤ 15s（9069.76 ms）。说明 AI 网关必须在设计上允许切换兼容端点（`AI_BASE_URL`）且默认具备平滑本地降级能力。
- **测量局限声明**：所有耗时数据均为本机 Docker Desktop 回环同源环境测得，不可外推为公网 SLA；Playwright 为静态资源热缓存口径；PoC 6 聚焦延迟、超时、配额并发与安全边界，**尚未构建人工标注典型场景集，因此不宣称已验证 SRS §7.8.3「必要器材覆盖率 ≥90%」**。
