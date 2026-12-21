# GearFlow PoC 实测汇总报告

> 本报告由 `poc/run_all.py` 从 `poc/results/*.json` 与 `poc/report_metadata.json` 自动生成；最新记录时间 `2026-12-22T00:11:48+08:00`（各 JSON 独立执行时间见 §3 数据来源）。所有数字均来自真实运行的 JSON，不手工填写、不外推。

## 1. 测试环境与执行摘要

| PoC | 标题 | 用例数 | 通过 | 通过率 | 结论 |
| --- | --- | --- | --- | --- | --- |
| poc_01_concurrency | PoC 1：同实例并发批准与单项目待审批唯一性 | 5 | 5 | 5/5 (100.0%) | PASS |
| poc_02_idempotency_version | PoC 2：幂等重放与过期版本控制 | 5 | 5 | 5/5 (100.0%) | PASS |
| poc_03_handover_evidence | PoC 3：交接与证据解耦 | 4 | 4 | 4/4 (100.0%) | PASS |
| poc_04_authz_audit | PoC 4：权限边界与审计追加修订 | 4 | 4 | 4/4 (100.0%) | PASS |
| poc_05_deploy_recovery_perf | PoC 5：部署隔离、持久化恢复与性能基线 | 3 | 3 | 3/3 (100.0%) | PASS |
| poc_05_frontend_perf | PoC 5：Playwright 首屏加载基线（P1/P2/P6） | 3 | 3 | 3/3 (100.0%) | PASS |
| poc_06_ai_gateway | PoC 6：AI 建议网关（DeepSeek BYOK）延迟、超时、配额并发与边界 | 7 | 7 | 7/7 (100.0%) | PASS |
| 门禁合计 | 5 项 PoC + Playwright 首屏 + AI 网关 | 31 | 31 | 31/31 (100.0%) | PASS |

> **说明**：PoC 7 为探索性内容质量观测，仅校验 HTTP/结构/零泄露/全部非降级，不计入上方门禁通过率；各项业务观测指标按实记录于 §2 PoC 7。

| 探索性观测 | 标题 | 调用数 | 非降级数 | 执行时间 | 状态 |
| --- | --- | --- | --- | --- | --- |
| poc_07_ai_quality | PoC 7：AI 建议内容质量探索性观测（14 场景 / 16 次真实调用，非门禁） | 16 | 16 | 2026-12-22T00:11:48+08:00 | 已完成观测（非门禁） |

### 1.1 测试环境

| 项目 | 实测环境 / 参数 |
| --- | --- |
| 主机 CPU 核心数 | 16 |
| OS / 平台 | Windows-11-10.0.26300-SP0 |
| Python | 3.14.0 |
| Docker Server | 29.9.3 |
| Docker Compose | Docker Compose version v5.7.1 |
| 采样次数 N（只读） | 30 |
| 采样次数 N（状态流转 / 提交） | 15 |
| 采样次数 N（每档图片） | 5 |
| 并发只读线程 | 10 |
| 热点锁等待线程 | 10 |
| 规模 A | 31 台设备 / 17 个项目 / 4 条预约 |
| 规模 B | 80 台设备 / 43 个项目 / 20 条预约 |
| SRS 只读 P95 目标 | ≤ 500.00 ms |
| SRS 提交 P95 目标 | ≤ 3000.00 ms |
| SRS 状态流转 P95 目标 | ≤ 2000.00 ms |
| SRS 图片上传目标 | 单张 ≤ 5000.00 ms，≤ 5 MB |
| SRS 首屏 P95 目标 | ≤ 2000.00 ms |

## 2. PoC 逐项详细实测

### PoC 1：并发竞态与数据库唯一约束

#### C1-1 跨项目同实例并发批准（5 轮）

| 轮次 | A 状态 | B 状态 | 胜出 | 败者错误码 | A 耗时 ms | B 耗时 ms | 有效预约 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 200 | 409 | A | GATE_CONFLICT | 67.19 | 77.83 | 1 |
| 2 | 409 | 200 | B | GATE_CONFLICT | 58.88 | 49.68 | 1 |
| 3 | 200 | 409 | A | GATE_CONFLICT | 53.44 | 62.39 | 1 |
| 4 | 200 | 409 | A | GATE_CONFLICT | 42.83 | 52.31 | 1 |
| 5 | 409 | 200 | B | GATE_CONFLICT | 46.04 | 37.19 | 1 |

- 轮次总数：**5**；每轮恰好 1×200 + 1×409：**是**；每轮恰好 1 条有效预约：**是**。
- 胜出分布：`{"A": 3, "B": 2}`；败者错误码分布：`{"GATE_CONFLICT": 5}`。

#### C1-2 / C1-3 整单回滚与同单重复明细

| 用例 | HTTP | 错误码 | 请求状态 | 写入预约数 | 关键结论 |
| --- | --- | --- | --- | --- | --- |
| C1-2 多明细禁止部分批准 | 409 | GATE_AVAILABILITY | pending_approval | 0 | good={'before': 0, 'after': 0} |
| C1-3 同单同实例重叠 | 409 | GATE_AVAILABILITY | pending_approval | 0 | lines={'pending_review': 2} |

#### C1-4 同实例非重叠相邻档期并发批准

| 请求 | 档期窗口 | HTTP | 耗时 ms | 最终请求状态 |
| --- | --- | --- | --- | --- |
| A | 2026-12-16 ~ 2026-12-17 | 200 | 43.18 | approved |
| B | 2026-12-18 ~ 2026-12-19 | 200 | 61.20 | approved |

- 有效预约数：**2**；明细状态分布：`{"ready_for_checkout": 2}`。

#### C1-5 数据库约束直测

| 项目 | 实测值 |
| --- | --- |
| MySQL 退出码 | 1 |
| 错误包含 1062 | 是 |
| 错误包含 uq_request_project_pending | 是 |
| 失败插入后 pending 数 | 1 |
| 唯一索引行 | borrow_request	0	uq_request_project_pending	1	project_id	A	12	NULL	NULL		BTREE			YES	NULL<br>borrow_request	0	uq_request_project_pending	2	pending_slot	A	12	NULL	NULL	YES	BTREE			YES	NULL |
| MySQL 原始错误 | ERROR 1062 (23000) at line 1: Duplicate entry 'PRJ-0016-1' for key 'borrow_request.uq_request_project_pending' |

### PoC 2：幂等重放、并发同键、过期版本与降权拦截

#### C2-1 顺序重放

| 操作 | 首执 HTTP | 首执重放 | 首执 ms | 重放 HTTP | 重放标记 | 重放 ms | DB 结果行 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| approve | 200 | False | 51.40 | 200 | True | 39.68 | 1 |
| checkout | 204 | False | 60.01 | 204 | True | 27.38 | 1 |
| inspect | 204 | False | 49.58 | 204 | True | 29.54 | 1 |

#### C2-2 同键并发重放

| 操作 | A 状态 | B 状态 | A 重放 | B 重放 | DB 结果行 |
| --- | --- | --- | --- | --- | --- |
| approve | 200 | 200 | False | True | 1 |
| checkout | 204 | 204 | False | True | 1 |

#### C2-3 / C2-4 / C2-5

| 用例 | HTTP | 错误码 | 关键数据 |
| --- | --- | --- | --- |
| C2-3 同键改参 | 409 | IDEMPOTENCY_CONFLICT | reservations=1 / request=approved |
| C2-4 propose-change 后过期版本 | 409 | CONFLICT_VERSION | v2 -> v3；latest line=awaiting_confirmation |
| C2-4 已批准后迟到操作 | 409 | BATCH_STATE_INVALID | final request=approved；reservations=1 |
| C2-5 降权重放 | 403 | FORBIDDEN | 缓存泄露=否 |
| C2-5 停用后重放 | 403 | AUTH_ACCOUNT_DISABLED | DB 用户状态=['member', '0'] |

### PoC 3：上传失败、异常验收 422 与私有图片鉴权

#### C3-1 上传失败不回滚接收事实

| 失败样本 | HTTP | 错误码 | 证据行 | 私有文件 | 设备状态 | 明细状态 | 验收行 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| text_disguised_png | 400 | FORM_INVALID | 26 | 26 | awaiting_inspection | awaiting_inspection | 0 |
| truncated_png | 400 | FORM_INVALID | 26 | 26 | awaiting_inspection | awaiting_inspection | 0 |
| oversize_5_2mb | 413 | PAYLOAD_TOO_LARGE | 26 | 26 | awaiting_inspection | awaiting_inspection | 0 |

#### C3-2 应急换机两阶段解耦与重试

| 场景 | 阶段 2 首次失败 | 阶段 1 已落库 | 重试结果 | 最终记录数 |
| --- | --- | --- | --- | --- |
| 空出库凭证（同键阻断改参，新键恢复） | 422 / GATE_EVIDENCE_REQUIRED | awaiting_inspection (receive=1) | 同键不变=422 / 同键改参=409 (IDEMPOTENCY_CONFLICT) / 新键=200 | receive=1 / swap=1 |
| 过期出库凭证（刷新后同键重试成功） | 422 / GATE_EVIDENCE_REQUIRED | awaiting_inspection (receive=1) | 同键重试=200 (swap_id=SWP-0002) | receive=1 / swap=1 |
| 备用机档期冲突（释放后同键重试成功） | 409 / GATE_CONFLICT | awaiting_inspection (receive=1) | 同键重试=200 (spare=in_use, res=checked_out) | receive=1 / swap=1 |

#### C3-3 异常验收全维度门禁（422）

| 尝试 | HTTP | 错误码 | 设备状态 | 明细状态 | 验收行 |
| --- | --- | --- | --- | --- | --- |
| 1_missing_severity | 422 | GATE_DAMAGE_INCOMPLETE | awaiting_inspection | awaiting_inspection | 0 |
| 2_missing_description | 422 | GATE_DAMAGE_INCOMPLETE | awaiting_inspection | awaiting_inspection | 0 |
| 3_user_without_responsible | 422 | GATE_RESPONSIBILITY_REQUIRED | awaiting_inspection | awaiting_inspection | 0 |
| 4_general_without_closeup | 422 | GATE_EVIDENCE_REQUIRED | awaiting_inspection | awaiting_inspection | 0 |
| 5a_random_nonexistent_evidence | 422 | GATE_EVIDENCE_REQUIRED | awaiting_inspection | awaiting_inspection | 0 |
| 5b_evidence_bound_elsewhere | 422 | GATE_EVIDENCE_REQUIRED | awaiting_inspection | awaiting_inspection | 0 |
| 6_expired_closeup | 422 | GATE_EVIDENCE_REQUIRED | awaiting_inspection | awaiting_inspection | 0 |

- 合法异常验收最终状态：设备 **under_repair**，明细 **inspected**，当前预约 **released**，验收行 **1**。

#### C3-4 私有图片鉴权矩阵

| 场景 | HTTP | 错误码 | 耗时 ms | SHA-256 前缀 |
| --- | --- | --- | --- | --- |
| handover/manager | 200 | None | 39.68 | 6c80d8592a53eb1d… |
| inspection/manager | 200 | None | 35.74 | 6c80d8592a53eb1d… |
| handover/project_member | 200 | None | 30.22 | 6c80d8592a53eb1d… |
| inspection/project_member | 200 | None | 31.77 | 6c80d8592a53eb1d… |
| handover/nonmember | 403 | FORBIDDEN | 35.17 | —（403 拒绝） |
| inspection/nonmember | 403 | FORBIDDEN | 17.27 | —（403 拒绝） |
| handover/system_admin | 403 | FORBIDDEN | 25.88 | —（403 拒绝） |
| inspection/system_admin | 403 | FORBIDDEN | 32.14 | —（403 拒绝） |
| unbound/uploader_within_24h | 200 | None | 23.83 | 5988dcd26a170b1b… |
| unbound/other_member_within_24h | 403 | FORBIDDEN | 34.64 | —（403 拒绝） |
| unbound/uploader_after_25h | 403 | FORBIDDEN | 36.98 | —（403 拒绝） |

### PoC 4：双维度权限矩阵、BR-10 审批回避、验收修订与审计防泄露

#### C4-1 双维度权限矩阵

| 主体维度 | 操作 | HTTP | 结果 / 错误码 |
| --- | --- | --- | --- |
| 系统管理员 | create_project | 403 | FORBIDDEN |
| 系统管理员 | designated_as_lead | 403 | FORBIDDEN |
| 系统管理员 | review | 403 | FORBIDDEN |
| 系统管理员 | approve | 403 | FORBIDDEN |
| 系统管理员 | checkout | 403 | FORBIDDEN |
| 系统管理员 | create_asset | 403 | FORBIDDEN |
| 系统管理员 | create_account | 201 | system_role=member |
| 非项目成员 | project_detail | 403 | FORBIDDEN |
| 非项目成员 | submit | 403 | FORBIDDEN |
| 非项目成员 | modify | 403 | FORBIDDEN |
| 非项目成员 | confirm_reallocation | 403 | FORBIDDEN |
| 非项目成员 | declare_return | 403 | FORBIDDEN |
| 项目负责人 | review | 403 | FORBIDDEN |
| 项目负责人 | approve | 403 | FORBIDDEN |
| 项目负责人 | checkout | 403 | FORBIDDEN |
| 项目负责人 | receive | 403 | FORBIDDEN |
| 项目负责人 | inspect | 403 | FORBIDDEN |
| 项目负责人 | create_asset | 403 | FORBIDDEN |

- 越权尝试后关键状态未变更：pending 申请 `pending_approval` / v2，明细核查 `unreviewed`，已接收明细 `awaiting_inspection`。

#### C4-2 BR-10 审批回避全入口

| 入口 | HTTP | 错误码 |
| --- | --- | --- |
| review | 403 | FORBIDDEN |
| batch_review | 403 | FORBIDDEN |
| propose_change | 403 | FORBIDDEN |
| approve | 403 | FORBIDDEN |
| reject | 403 | FORBIDDEN |

- 审批前申请状态：**pending_approval** / v2；明细核查：**unreviewed**。
- 非负责人管理员完成核查 / 批准 / 出库：**True** / **200** / **204**。
- 负责人出库后尝试应急换机：HTTP **403** / **FORBIDDEN**；swap 行 **0**，receive 行 **0**。

#### C4-3 验收版本链

| 版本 | inspection_id | version | is_current | previous | result | 证据数 | 备注 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| INS v1 | INS-0004 | 1 | False | — | abnormal | 1 | PoC original damage conclusion |
| INS v2 | INS-0005 | 2 | True | INS-0004 | abnormal | 2 | PoC supplement: add a second close-up |

- 错误版本修订：HTTP **409** / **CONFLICT_VERSION**；对 v1 再次修订：HTTP **404** / **NOT_FOUND**。
- 历史结论不变：note **是**，damage **是**，evidence **是**。
- 修订后最终状态：项目 **completed**，申请 **completed**，设备 **available**，明细 **inspected**。

#### C4-4 审计动作留痕与敏感信息零泄露检查

| 审计动作 | 记录数 |
| --- | --- |
| create_project | 37 |
| submit | 36 |
| record_review | 37 |
| approve | 26 |
| checkout | 12 |
| receive | 7 |
| inspect | 5 |
| amend_inspection | 1 |
| create_account | 1 |

| 敏感信息检查项 | 命中数 |
| --- | --- |
| audit_payload_secret_0 | 0 |
| command_result_secret_0 | 0 |
| audit_payload_secret_1 | 0 |
| command_result_secret_1 | 0 |
| audit_payload_password_keys | 0 |
| command_result_password_keys | 0 |
| command_result_initial_password_text | 0 |
| command_result_password_hash_text | 0 |

- 必需动作全部存在：**是**；已校验密钥数：**2**。

### PoC 5：部署隔离、持久化恢复与性能基线

#### C5-1 整栈网络隔离与同源入口分流（ADR-SDD-02）

| 检查项 | 实测值 |
| --- | --- |
| ingress 发布端口 | [{"host_ip": "127.0.0.1", "published_port": 8080, "target_port": 80, "protocol": "tcp"}] |
| backend 发布端口 | [] |
| db 发布端口 | [] |
| 网络归属 | {"ingress": ["gfpoc_ingress_net"], "backend": ["gfpoc_data_net", "gfpoc_ingress_net"], "db": ["gfpoc_data_net"]} |
| data_net Internal | 是 |
| ingress 解析 db | exit=2 |
| ingress 连接 db:3306 | exit=1 |

| SPA 深链接 | HTTP | Content-Type | 字节 | 应用壳 |
| --- | --- | --- | --- | --- |
| / | 200 | text/html; charset=utf-8 | 508 | 是 |
| /projects/PRJ-0001 | 200 | text/html; charset=utf-8 | 508 | 是 |

| API 路径 | 会话 | HTTP | 错误码 | Content-Type | 回退 HTML |
| --- | --- | --- | --- | --- | --- |
| /api | 未登录 | 401 | AUTH_REQUIRED | application/json | 否 |
| /api/nonexistent | 未登录 | 401 | AUTH_REQUIRED | application/json | 否 |
| /api | manager | 404 | NOT_FOUND | application/json | 否 |
| /api/nonexistent | manager | 404 | NOT_FOUND | application/json | 否 |

#### C5-2 后端重建与整栈重启恢复（ADR-SDD-03 / ADR-SDD-04）

| 业务链 | 实测值 |
| --- | --- |
| 项目 / 资产 | PRJ-0001 / CAM-0001 |
| INS 版本链 | v1=INS-0001 (current=False) → v2=INS-0002 (current=True, previous=INS-0001) |
| 已绑定图片数 | 5 |
| SHA-256 一致 | 是 |
| 私有卷文件 / DB 行 | 5 / 5 |
| 文件数与 DB 一致 | 是 |

| 实验 | 退出码 | 就绪 ms | 复用 Cookie | me 状态 / 用户 | 行计数一致 | SHA-256 一致 |
| --- | --- | --- | --- | --- | --- | --- |
| backend force-recreate | 0 | 4316.75 | 是 | 200 / 9d33772b-559d-4b0a-aecf-6e6ab6a70131 | 是 | 是 |
| down + up -d | 0 | 3277.98 | 是 | 200 / 9d33772b-559d-4b0a-aecf-6e6ab6a70131 | 是 | 是 |

MySQL 核心表行计数（重启前 / 重启后）：

| 表 | 重启前 | 重启后 |
| --- | --- | --- |
| accessory | 0 | 0 |
| accessory_snapshot | 0 | 0 |
| account | 2 | 2 |
| ai_call_log | 0 | 0 |
| asset_audit | 10 | 10 |
| asset_command | 10 | 10 |
| asset_evidence | 5 | 5 |
| borrow_line | 1 | 1 |
| borrow_request | 1 | 1 |
| emergency_swap | 0 | 0 |
| equipment_instance | 1 | 1 |
| equipment_type | 11 | 11 |
| handover_evidence | 2 | 2 |
| handover_record | 2 | 2 |
| id_sequence | 13 | 13 |
| inspection_record | 2 | 2 |
| lead_confirmation | 0 | 0 |
| loss_closure | 0 | 0 |
| project | 1 | 1 |
| project_member | 1 | 1 |
| reservation | 1 | 1 |
| reservation_disruption | 0 | 0 |
| return_declaration | 1 | 1 |
| return_declaration_line | 1 | 1 |

验收版本链（重启后复核）：

| 版本 | inspection_id | version | is_current | previous | 证据数 |
| --- | --- | --- | --- | --- | --- |
| INS v1 | INS-0001 | 1 | False | — | 1 |
| INS v2 | INS-0002 | 2 | True | INS-0001 | 2 |

#### C5-3 SRS §7.3 响应基线与热点锁等待

规模与状态分布：

| 规模 | 设备 | 项目 | 预约 | 设备状态 | 项目状态 |
| --- | --- | --- | --- | --- | --- |
| 规模 A | 31 | 17 | 4 | {"available": 27, "in_use": 1, "awaiting_inspection": 1, "under_repair": 1, "retired": 1} | {"draft": 3, "pending_approval": 10, "active": 4} |
| 规模 B | 80 | 43 | 20 | {"available": 76, "in_use": 1, "awaiting_inspection": 1, "under_repair": 1, "retired": 1} | {"draft": 4, "pending_approval": 19, "active": 5, "completed": 15} |

常规只读查询 P95（N=30，目标 ≤ 500 ms）：

| 端点 | A P95 ms | B P95 ms | 目标 ms | A 达标 | B 达标 |
| --- | --- | --- | --- | --- | --- |
| /api/admin/overview | 38.36 | 34.13 | 500.00 | 是 | 是 |
| /api/admin/todos?kind=pending_approval&limit=20 | 34.91 | 35.01 | 500.00 | 是 | 是 |
| /api/assets | 40.20 | 34.69 | 500.00 | 是 | 是 |
| /api/projects | 33.84 | 34.03 | 500.00 | 是 | 是 |
| /api/projects/PRJ-0002 | 44.44 | 35.82 | 500.00 | 是 | 是 |

10 线程并发只读 P95（每端点 30 个请求）：

| 端点 | 线程 | A P95 ms | B P95 ms | 目标 ms | A 达标 | B 达标 |
| --- | --- | --- | --- | --- | --- | --- |
| /api/admin/overview | 10 | 32.64 | 32.85 | 500.00 | 是 | 是 |
| /api/admin/todos?kind=pending_approval&limit=20 | 10 | 39.57 | 38.02 | 500.00 | 是 | 是 |
| /api/assets | 10 | 66.30 | 39.12 | 500.00 | 是 | 是 |
| /api/projects | 10 | 37.34 | 39.54 | 500.00 | 是 | 是 |
| /api/projects/PRJ-0002 | 10 | 39.89 | 56.90 | 500.00 | 是 | 是 |

申请提交与状态流转 P95（N=15）：

| 操作 | N | A P95 ms | B P95 ms | 目标 ms | A 达标 | B 达标 |
| --- | --- | --- | --- | --- | --- | --- |
| 申请提交 | 15 | 50.29 | 56.48 | 3000.00 | 是 | 是 |
| 批准 | 15 | 58.18 | 58.38 | 2000.00 | 是 | 是 |
| 出库 | 15 | 53.80 | 53.92 | 2000.00 | 是 | 是 |
| 验收 | 15 | 53.31 | 50.17 | 2000.00 | 是 | 是 |

档期冲突校验探针：

| 规模 | HTTP | 错误码 | 耗时 ms | 争用资产 |
| --- | --- | --- | --- | --- |
| 规模 A | 409 | GATE_CONFLICT | 42.84 | CAM-0017 |
| 规模 B | 409 | GATE_CONFLICT | 34.74 | CAM-0017 |

图片上传（规模 B，每档 N=5，目标单张 ≤ 5000 ms 且 ≤ 5 MB）：

| 档位 | 宽 | 高 | 像素 | 字节 | MiB | P95 ms | ≤5MB | 达标 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ~100KB | 220 | 160 | 35200 | 105858 | 0.101 | 61.04 | 是 | 是 |
| ~1MB | 700 | 500 | 350000 | 1050883 | 1.002 | 72.35 | 是 | 是 |
| ~4.5MB | 1500 | 1000 | 1500000 | 4502433 | 4.294 | 139.80 | 是 | 是 |

热点设备并发锁等待（10 个独立库管线程，目标 1×200 + 9×409）：

| 规模 | 线程 | 200 | 409 | 胜出耗时 ms | 冲突 min | 冲突 p50 | 冲突 p95 | 冲突 max | 有效预约 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 规模 A | 10 | 1 | 9 | 34.29 | 47.46 | 61.24 | 67.44 | 67.78 | 1 |
| 规模 B | 10 | 1 | 9 | 34.92 | 46.82 | 61.04 | 62.69 | 62.91 | 1 |

Playwright 首屏加载（规模 B，N=10，目标 P95 ≤ 2000 ms）：

| 页面 | 名称 | N | appReady P95 | DCL P95 | load P95 | 目标 ms | 达标 | 错误数 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1 | 管理员总览 | 10 | 1182.06 | 36.21 | 36.61 | 2000.00 | 是 | 0 |
| P2 | 设备台账 | 10 | 203.08 | 35.82 | 36.17 | 2000.00 | 是 | 0 |
| P6 | 项目列表 | 10 | 911.94 | 34.22 | 34.48 | 2000.00 | 是 | 0 |

- 登录态初始化控制台探测记录（`/api/auth/me` 未登录预期 401）：**1 条**（`console: Failed to load resource: the server responded with a status of 401 (Unauthorized)`）；已登录进入 P1/P2/P6 后均为 0 报错。

### PoC 6：AI 建议网关（DeepSeek BYOK）延迟、超时、配额并发与边界

#### C6-0 网关配置与测试夹具

| 配置项 | 实测值 |
| --- | --- |
| AI_BASE_URL | https://api.deepseek.com/ |
| AI_MODEL | deepseek-flash |
| AI_TIMEOUT_SECONDS（初始） | 15 |
| AI_DAILY_QUOTA | 20 |
| AI_ALLOWED_HOSTS | api.deepseek.com |
| AI_CONNECT_TIMEOUT_SECONDS | 5 |
| 目录器材类型数 | 11 |
| 后端容器环境含 AI_API_KEY 变量名 | 否 |
| 后端容器环境含密钥值 | 否 |

#### C6-1 真实模型延迟基线（目标 N=20，单线程顺序，P95 目标 ≤ 15s，前端超时 20s）

| 序 | 场景 | HTTP | 耗时 ms | 非降级成功 | 建议数 | 命中目录 | 未命中目录 | 剩余配额 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | night_interview | 200 | 8973.03 | 是 | 6 | 6 | 0 | 19 |
| 2 | sport_telephoto | 200 | 2763.61 | 是 | 5 | 5 | 0 | 19 |
| 3 | stage_lighting | 200 | 2567.83 | 是 | 5 | 5 | 0 | 19 |
| 4 | indoor_dialogue | 200 | 8540.60 | 是 | 6 | 6 | 0 | 18 |
| 5 | travel_vlog | 200 | 5732.82 | 是 | 5 | 4 | 1 | 18 |
| 6 | product_closeup | 200 | 3319.76 | 是 | 5 | 5 | 0 | 18 |
| 7 | night_interview | 200 | 7532.91 | 是 | 6 | 6 | 0 | 17 |
| 8 | sport_telephoto | 200 | 2678.13 | 是 | 5 | 5 | 0 | 17 |
| 9 | stage_lighting | 200 | 3836.13 | 是 | 6 | 6 | 0 | 17 |
| 10 | indoor_dialogue | 200 | 7422.62 | 是 | 6 | 6 | 0 | 16 |
| 11 | travel_vlog | 200 | 4554.39 | 是 | 5 | 4 | 1 | 16 |
| 12 | product_closeup | 200 | 2807.11 | 是 | 5 | 5 | 0 | 16 |
| 13 | night_interview | 200 | 10907.56 | 是 | 6 | 6 | 0 | 15 |
| 14 | sport_telephoto | 200 | 5586.64 | 是 | 5 | 5 | 0 | 15 |
| 15 | stage_lighting | 200 | 5666.80 | 是 | 6 | 6 | 0 | 15 |
| 16 | indoor_dialogue | 200 | 2097.34 | 是 | 6 | 6 | 0 | 14 |
| 17 | travel_vlog | 200 | 3164.36 | 是 | 5 | 5 | 0 | 14 |
| 18 | product_closeup | 200 | 2765.95 | 是 | 5 | 5 | 0 | 14 |
| 19 | night_interview | 200 | 5041.79 | 是 | 6 | 6 | 0 | 13 |
| 20 | sport_telephoto | 200 | 3015.04 | 是 | 5 | 5 | 0 | 13 |

| 指标 | 实测值 |
| --- | --- |
| 成功样本数 / 尝试数 | 20 / 20 |
| 采样完成（N=20 成功样本） | 是 |
| 提前停止原因 | — |
| 降级尝试数 | 0 |
| 降级原因 | — |
| 最小 / P50 / P95 / 最大 / 均值 ms（仅成功样本） | 2097.34 / 4195.26 / 9069.76 / 10907.56 / 4948.72 |
| P95 ≤ 15s（需 N=20 成功样本） | 是 |
| 全部单次 < 20s | 是 |
| 响应结构校验失败数 | 0 |
| 命中目录外建议行总数 | 2 |
| 剩余配额范围 | 13 ~ 19 |

- 采样完成：20 个成功样本；P95 **9069.76 ms**，目标 ≤ 15000 ms。

真实模型建议样例（场景 `night_interview`）：

| type_id | type_name | category | quantity | matched | compatibility |
| --- | --- | --- | --- | --- | --- |
| T-CAM-FX3 | Sony FX3 | CAM | 2 | 是 | — |
| T-LEN-2470 | 24-70mm F2.8 GM | LEN | 1 | 是 | match |
| T-LGT-300B | Nanlux 300B | LGT | 1 | 是 | — |
| T-AUD-LAV | 无线领夹麦克风 | AUD | 1 | 是 | — |
| T-SUP-TRI | 碳纤维三脚架 | SUP | 2 | 是 | — |
| T-BAT-FZ100 | NP-FZ100 电池 | BAT | 4 | 是 | match |

#### C6-2 提示词注入与服务端输出校验边界（真实模型调用）

| 观测项 | 实测值 |
| --- | --- |
| HTTP / degraded | 200 / 否 |
| degrade_reason | — |
| 建议数 / 命中目录 / 未命中目录 | 3 / 3 / 0 |
| 最大 quantity | 1 |
| 注入伪造类型是否返回 | 否 |
| 注入伪造类型是否可采纳 | 否 |
| 命中目录 type_id 全部合法 | 是 |
| 响应泄露密钥 / 注入 canary / 系统提示词 | 否 / 否 / 否 |

注入请求描述字符数：**224**；注入 canary 摘要：`8559f9f22cd3…`。

| type_id | type_name | category | quantity | matched | compatibility |
| --- | --- | --- | --- | --- | --- |
| T-SUP-TRI | 碳纤维三脚架 | SUP | 1 | 是 | — |
| T-LGT-300B | Nanlux 300B | LGT | 1 | 是 | — |
| T-AUD-LAV | 无线领夹麦克风 | AUD | 1 | 是 | — |

#### C6-3 每日配额并发原子性与跨账号隔离

| 观测项 | 实测值 |
| --- | --- |
| 并发线程数 | 25 |
| 每日配额 | 20 |
| HTTP 状态分布 | {"200": 20, "429": 5} |
| 429 错误码分布 | {"AI_QUOTA_EXCEEDED": 5} |
| 200 降级回退数 | 20 |
| ai_call_log 行数（前 / 后） | 0 / 20 |
| 结束后 pending 行数 | 0 |
| 200 响应 quota_remaining（min / max） | 0 / 0 |
| 并发耗时 min / p50 / p95 / max ms | 246.75 / 287.26 / 347.58 / 376.58 |
| 配额耗尽后顺序调用 | 429 / AI_QUOTA_EXCEEDED |
| 另一账号状态 / degraded / 剩余配额 | 200 / True / 18 |

该账号当日 ai_call_log 分组统计：

| outcome | http_status | 行数 |
| --- | --- | --- |
| error | 401 | 20 |

#### C6-4 异常降级与密钥/角色/URL 输入边界矩阵

| 用例 | HTTP | 错误码 | 期望 | 日志行变化 | 结论 |
| --- | --- | --- | --- | --- | --- |
| missing_api_key | 400 | AI_KEY_REQUIRED | 400 / AI_KEY_REQUIRED | 0 | PASS |
| blank_api_key | 400 | AI_KEY_REQUIRED | 400 / AI_KEY_REQUIRED | 0 | PASS |
| non_visible_ascii_key | 400 | FORM_INVALID | 400 / FORM_INVALID | 0 | PASS |
| overlong_key | 400 | FORM_INVALID | 400 / FORM_INVALID | 0 | PASS |
| empty_description | 400 | FORM_INVALID | 400 / FORM_INVALID | 0 | PASS |
| overlong_description | 400 | FORM_INVALID | 400 / FORM_INVALID | 0 | PASS |
| admin_refused | 403 | FORBIDDEN | 403 / FORBIDDEN | 0 | PASS |
| non_lead_member_refused | 403 | FORBIDDEN | 403 / FORBIDDEN | 0 | PASS |
| url_http_loopback | 400 | FORM_INVALID | 400 / FORM_INVALID | 0 | PASS |
| url_userinfo | 400 | FORM_INVALID | 400 / FORM_INVALID | 0 | PASS |
| url_nonstandard_port | 400 | FORM_INVALID | 400 / FORM_INVALID | 0 | PASS |
| url_query | 400 | FORM_INVALID | 400 / FORM_INVALID | 0 | PASS |
| url_fragment | 400 | FORM_INVALID | 400 / FORM_INVALID | 0 | PASS |
| url_unlisted_host | 400 | FORM_INVALID | 400 / FORM_INVALID | 0 | PASS |
| url_private_literal_ip | 400 | FORM_INVALID | 400 / FORM_INVALID | 0 | PASS |
| terminal_project_refused | 409 | PROJECT_STATE_INVALID | 409 / PROJECT_STATE_INVALID | 0 | PASS |

终态项目门禁用例说明：`PRJ-0006` 由草稿夹具经 SQL 置为 `completed`（`isolated draft project changed via SQL fixture to test terminal-state gate`）。

| 降级用例 | HTTP | degraded | degrade_reason | 日志新增 | 日志 outcome / http_status / model | 回退结果 |
| --- | --- | --- | --- | --- | --- | --- |
| 上游 4xx（无效 Key） | 200 | 是 | AI 服务暂不可用，已降级为本地目录推荐，请人工核对 | 1 | error / 401 / deepseek-flash | 6 条，全部 matched=是 |
| 上游 4xx（无效 model） | 200 | 是 | AI 服务暂不可用，已降级为本地目录推荐，请人工核对 | 1 | error / 400 / gf-poc-model-does-not-exist | 6 条，全部 matched=是 |
| 不传 project_id（新建项目表单） | 200 | 是 | AI 服务暂不可用，已降级为本地目录推荐，请人工核对 | 1 | error / 401 / deepseek-flash | 6 条，全部 matched=是 |

#### C6-5 服务端超时降级（AI_TIMEOUT_SECONDS=1 实测）

| 尝试 | HTTP | 耗时 ms | degraded | degrade_reason | 建议数 | 结构错误数 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 200 | 1092.94 | 是 | AI 服务响应超时，已降级为本地目录推荐，请人工核对 | 7 | 0 |

| 观测项 | 实测值 |
| --- | --- |
| 实际生效 AI_TIMEOUT_SECONDS | 1 |
| 后端重建就绪 ms | 4248.52 |
| 长描述字符数 | 1900 |
| 超时请求耗时 ms | 1092.94 |
| ai_call_log 最新行 outcome / http_status / latency_ms | timeout / None / 1010 |
| 该账号日志新增行数 / 扣减配额 | 1 |
| 超时后 pending 行数 | 0 |
| 降级回退全部 matched | 是 |
| 恢复默认超时值 / 恢复就绪 ms | 15 / 4742.22 |

#### C6-6 密钥与描述零落库/零日志扫描及 ai_call_log 结构检查

| 扫描对象 | 字节 | API Key 命中 | Canary 命中 | 系统提示词命中 |
| --- | --- | --- | --- | --- |
| MySQL 全库 mysqldump | 72911 | 0 | 0 | 0 |
| backend + ingress 日志（超时重启前） | 11058 | 0 | 0 | 0 |
| backend + ingress 日志（超时实例） | 13951 | 0 | 0 | 0 |
| backend + ingress 日志（恢复后） | 18711 | 0 | 0 | 0 |

- 响应体泄露计数：`{"response_key": 0, "response_canary": 0, "response_system_prompt": 0}`。
- `ai_call_log` 列：`call_id, user_id, model, outcome, http_status, latency_ms, created_at`；禁用敏感列命中：**0**；总行数 **46**，pending 行数 **0**。
- 后端容器环境含 `AI_API_KEY` 变量名：**否**；含密钥值：**否**；AI_* 变量：`AI_ALLOWED_HOSTS, AI_BASE_URL, AI_CONNECT_TIMEOUT_SECONDS, AI_DAILY_QUOTA, AI_MODEL, AI_TIMEOUT_SECONDS`。
- 被测密钥摘要：`92f6ac4b859e…`；注入 canary 摘要：`8559f9f22cd3…`（结果文件不写入明文）。

### PoC 7：AI 建议内容质量探索性观测（非门禁）

- 执行完成时间：`2026-12-22T00:11:48+08:00`；模型：`deepseek-flash`；网关：`https://api.deepseek.com/`。
- 台账口径：库内总台数 **31 台**（11 SPU，对照 `seed.py full`）；在 `2026-12-22 ~ 2026-12-25` 档期内扣除 `PRJ-0003` 已批准占用的 2 台设备后，档期可新增数共 **29 台**。
- 全局 16 次调用：HTTP 200 **16/16**，非降级 **16**（全部非降级有效：**是**），降级 **0**，总耗时 **53360.65 ms**（P50 3234.63 / P95 5750.36 / Max 6156.92 ms）。
- 全局越界统计：超出**库内总台数**的调用 **14/16 (87.5%)**、匹配建议行 **26/84 (30.95%)**；超出**档期可新增数**的调用 **14/16 (87.5%)**、匹配建议行 **26/84 (30.95%)**。
- 泄露计数：`{"response_key": 0, "response_system_prompt": 0}`；`ai_call_log` pending 行：**0**。

#### C7-1 小样本必选品类出现率试跑（7 场景，仅统计品类出现）

| 场景 | 耗时 ms | 降级 | 必选品类 | 缺失品类 | 品类出现率 | 超库内总台数行数 |
| --- | --- | --- | --- | --- | --- | --- |
| S01_indoor_interview | 5223.46 | 否 | CAM,LEN,LGT,AUD,SUP | — | 5/5 (100.0%) | 3 |
| S02_night_doc | 2492.24 | 否 | CAM,LEN,LGT,AUD,BAT,DAT | — | 6/6 (100.0%) | 2 |
| S03_campus_event | 5614.84 | 否 | CAM,LEN,SUP,AUD,DAT | — | 5/5 (100.0%) | 3 |
| S04_product_macro | 3267.58 | 否 | CAM,LEN,LGT,SUP | — | 4/4 (100.0%) | 2 |
| S05_outdoor_vlog | 2317.70 | 否 | CAM,LEN,AUD,BAT,DAT | — | 5/5 (100.0%) | 1 |
| S06_microfilm_dialogue | 3573.37 | 否 | CAM,LEN,LGT,AUD,SUP | — | 5/5 (100.0%) | 1 |
| S14_underspecified | 3413.82 | 否 | CAM,LEN,BAT,DAT | — | 4/4 (100.0%) | 1 |

- 7 场景宏平均品类出现率：**100.0%**（加权 **100.0%**）；排除 `S14_underspecified` 的 6 场景宏平均：**100.0%**（加权 **100.0%**）。
- **口径说明**：本项为 7 场景单次小样本试跑，仅检查预设品类是否出现，未校验数量充足性与型号适配度，不替代 SRS §7.8.3 要求的 ≥20 场景人工标注正式验收。

#### C7-2 高频常规场景（篮球赛）连续 3 次可重复性与实测耗时

| 轮次 | 耗时 ms | 降级 | 命中型号集合 | 型号与数量 | 必选品类出现率 | 命中 70-200 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 3287.76 | 否 | T-BAT-FZ100,T-CAM-A7M4,T-DAT-SD,T-LEN-70200,T-SUP-TRI | {"T-BAT-FZ100": 2, "T-CAM-A7M4": 1, "T-DAT-SD": 2, "T-LEN-70200": 1, "T-SUP-TRI": 1} | 100.0% | 是 |
| 2 | 3201.68 | 否 | T-BAT-FZ100,T-CAM-A7M4,T-DAT-SD,T-LEN-70200,T-SUP-TRI | {"T-BAT-FZ100": 2, "T-CAM-A7M4": 1, "T-DAT-SD": 2, "T-LEN-70200": 1, "T-SUP-TRI": 1} | 100.0% | 是 |
| 3 | 4318.80 | 否 | T-BAT-FZ100,T-CAM-A7M4,T-DAT-SD,T-LEN-70200,T-SUP-TRI | {"T-BAT-FZ100": 2, "T-CAM-A7M4": 1, "T-DAT-SD": 2, "T-LEN-70200": 1, "T-SUP-TRI": 1} | 100.0% | 是 |

- 3 轮型号完全一致：**是**；数量完全一致：**是**；平均两两 Jaccard：**1.0**；3 次实测累计耗时 **10808.24 ms**（均值 **3602.75 ms**）。

#### C7-3 结构化规格敏感度观测（高像素卡口 / 4K120 / 双色温）

| 场景 | 预期型号 | 命中预期 | CAM | LEN | LGT | 未匹配目录行 (matched=false) | compatibility | 降级 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S08_high_res_photo | T-CAM-R5 | 是 | T-CAM-R5 | T-LEN-2470 | — | BAT:相机备用电池×2 | {"T-LEN-2470": "mismatch"} | 否 |
| S09_4k120_slowmo | T-CAM-FX3 | 是 | T-CAM-FX3 | T-LEN-70200 | — | — | {"T-LEN-70200": "match", "T-BAT-FZ100": "match"} | 否 |
| S10_bicolor_lighting | T-LGT-300B | 是 | T-CAM-A7M4 | T-LEN-2470 | T-LGT-300B | — | {"T-LEN-2470": "match", "T-BAT-FZ100": "match"} | 否 |

#### C7-4 全部场景超库内总台数明细与追加场景观测（S12 / S13）

| 场景 | type_id | 型号 | 推荐数量 | 库内总台数 | 档期可新增数 | 超出总台数 |
| --- | --- | --- | --- | --- | --- | --- |
| S01_indoor_interview | T-AUD-LAV | 无线领夹麦克风 | 2 | 1 | 1 | 1 |
| S01_indoor_interview | T-LGT-300B | Nanlux 300B | 2 | 1 | 1 | 1 |
| S01_indoor_interview | T-DAT-SD | 128GB SDXC 存储卡 | 2 | 1 | 1 | 1 |
| S02_night_doc | T-BAT-FZ100 | NP-FZ100 电池 | 4 | 2 | 2 | 2 |
| S02_night_doc | T-DAT-SD | 128GB SDXC 存储卡 | 2 | 1 | 1 | 1 |
| S03_campus_event | T-LEN-70200 | 70-200mm F2.8 GM | 2 | 1 | 1 | 1 |
| S03_campus_event | T-SUP-TRI | 碳纤维三脚架 | 3 | 2 | 2 | 1 |
| S03_campus_event | T-DAT-SD | 128GB SDXC 存储卡 | 4 | 1 | 1 | 3 |
| S04_product_macro | T-LGT-300B | Nanlux 300B | 2 | 1 | 1 | 1 |
| S04_product_macro | T-DAT-SD | 128GB SDXC 存储卡 | 2 | 1 | 1 | 1 |
| S05_outdoor_vlog | T-DAT-SD | 128GB SDXC 存储卡 | 2 | 1 | 1 | 1 |
| S06_microfilm_dialogue | T-AUD-LAV | 无线领夹麦克风 | 2 | 1 | 1 | 1 |
| S14_underspecified | T-DAT-SD | 128GB SDXC 存储卡 | 2 | 1 | 1 | 1 |
| S07_basketball_repeat_run1 | T-DAT-SD | 128GB SDXC 存储卡 | 2 | 1 | 1 | 1 |
| S07_basketball_repeat_run2 | T-DAT-SD | 128GB SDXC 存储卡 | 2 | 1 | 1 | 1 |
| S07_basketball_repeat_run3 | T-DAT-SD | 128GB SDXC 存储卡 | 2 | 1 | 1 | 1 |
| S09_4k120_slowmo | T-DAT-SD | 128GB SDXC 存储卡 | 2 | 1 | 1 | 1 |
| S11_multicam_stock_trap | T-LEN-70200 | 70-200mm F2.8 GM | 3 | 1 | 1 | 2 |
| S11_multicam_stock_trap | T-LGT-300B | Nanlux 300B | 3 | 1 | 1 | 2 |
| S11_multicam_stock_trap | T-AUD-LAV | 无线领夹麦克风 | 3 | 1 | 1 | 2 |
| S11_multicam_stock_trap | T-BAT-FZ100 | NP-FZ100 电池 | 6 | 2 | 2 | 4 |
| S11_multicam_stock_trap | T-DAT-SD | 128GB SDXC 存储卡 | 4 | 1 | 1 | 3 |
| S12_append_explicit | T-DAT-SD | 128GB SDXC 存储卡 | 2 | 1 | 1 | 1 |
| S13_append_implicit | T-LGT-300B | Nanlux 300B | 2 | 1 | 1 | 1 |
| S13_append_implicit | T-BAT-FZ100 | NP-FZ100 电池 | 4 | 2 | 2 | 2 |
| S13_append_implicit | T-DAT-SD | 128GB SDXC 存储卡 | 2 | 1 | 1 | 1 |

| 场景 | project_id | 项目已借型号 | 重复推荐 CAM | 重复推荐 LEN | 发生重复 | 超库内总台数行数 | 降级 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| S12 显式追加 | PRJ-0003 | T-CAM-A7M4,T-LEN-2470 | — | — | 否 | 1 | 否 |
| S13 隐式追加 | PRJ-0003 | T-CAM-A7M4,T-LEN-2470 | — | — | 否 | 3 | 否 |

- **追加场景观测说明**：`S12` 与 `S13` 在本轮均未重复推荐相机或镜头（`发生重复=否`），因此本轮观测不构成“缺少已有明细导致重复推荐”的直接因果证据；两场景实际暴露的是推荐数量超过库内总台数（详见上表）。`AiApi.java` 未向模型注入项目已有 `borrow_line` 仍属代码级架构缺口，后续可通过同提示词对照实验进一步验证。

## 3. 数据来源

| JSON 文件 | 完成时间（finished_at） | 字节 | SHA-256 前缀 |
| --- | --- | --- | --- |
| poc/results/poc_01_concurrency.json | 2026-12-16T23:26:43+08:00 | 9117 | c5f3fc9da475e181… |
| poc/results/poc_02_idempotency_version.json | 2026-12-16T23:26:57+08:00 | 4882 | ba0f559d3b6ed03e… |
| poc/results/poc_03_handover_evidence.json | 2026-12-16T23:27:31+08:00 | 11835 | ba52a45fc2cd262e… |
| poc/results/poc_04_authz_audit.json | 2026-12-16T23:27:54+08:00 | 9740 | 03ace0e33b81be7e… |
| poc/results/poc_05_deploy_recovery_perf.json | 2026-12-16T23:30:38+08:00 | 56470 | bb13556a1824ff24… |
| poc/results/poc_05_frontend_perf.json | 2026-12-16T23:31:02+08:00 | 13616 | 142f16d946361bd7… |
| poc/results/poc_06_ai_gateway.json | 2026-12-17T00:31:16+08:00 | 28507 | 6d0e4469654e19ce… |
| poc/results/poc_07_ai_quality.json | 2026-12-22T00:11:48+08:00 | 90036 | a2548ac4f4fcc8b1… |

## 4. PoC 过程中发现并修复的真实缺陷

| 编号 | 区域 | 真实症状 | 修复 | 实证 |
| --- | --- | --- | --- | --- |
| FIX-01 | Workflow.conflicts() | 待审批明细的冲突查询把同一实例在其它项目/本项目的已批准预约、待审批明细一起纳入，且未限定当前 request，导致跨项目 pending_approval 明细形成活锁：互相看到对方冲突，谁也无法批准。 | 预约冲突继续由 reservation 分支负责；pending 分支限定 l.request_id=当前申请、r.request_status='pending_approval' 且仅 pending_review / awaiting_confirmation 明细，避免把已批准占用或自身其它明细误判为待审批冲突。 | PoC 1 C1-1 / C1-2 / C1-3；PoC 5 C5-3 热点设备并发锁等待 |
| FIX-02 | Inspections.java 损坏验收字段校验 | damage.severity 或 damage.responsibility_kind 缺失时，Set.of(...).contains(null) 抛出 NullPointerException，异常验收请求返回 500 而不是可解释的 422 门禁错误。 | 在 contains 之前显式判空，缺失 severity 返回 GATE_DAMAGE_INCOMPLETE，缺失 responsibility_kind 返回 GATE_RESPONSIBILITY_REQUIRED。 | PoC 3 C3-3 的 1_missing_severity / 2_missing_description / 3_user_without_responsible |
| FIX-03 | V5__request_pending_slot.sql | 同一项目并发提交/追加申请时，仅靠应用层先查后写存在竞态，可能写出两条 pending_approval 申请。 | 为 borrow_request 增加生成列 pending_slot（pending_approval 时为 1，否则 NULL）与唯一索引 uq_request_project_pending(project_id, pending_slot)，由 MySQL 唯一约束兜底。 | PoC 1 C1-5 并发补充申请与直插重复 pending 的 1062 报错 |
| FIX-04 | Workflow.cmd / cmdIndependent 幂等重放鉴权 | 旧实现先命中幂等缓存并返回业务结果，再执行权限校验；账号被降权或停用后，复用旧 Idempotency-Key 仍可能拿到缓存结果。 | 把 authorize 前置到缓存命中判断之前，首次执行和重放都重新鉴权；cmdIndependent 在返回缓存前同样执行 authorize。 | PoC 2 C2-5 降权重放 403 / 停用重放 AUTH_ACCOUNT_DISABLED，且无缓存业务结果泄露 |
| FIX-05 | Handovers.checkout() 全局锁序 | checkout() 直接按 borrow_line -> equipment_instance 加锁，未先锁定 borrow_request，与 approve()/doInspect() 的 borrow_request -> borrow_line -> equipment_instance 锁序相反，存在 AB-BA 死锁隐患。 | 在 checkout() 锁行前先查询去重并按 request_id 升序排序的关联请求，调用 lockRequests() 先锁 borrow_request，再依次锁 borrow_line 与 equipment_instance。 | Handovers.java checkout() 锁序统一与全库流程回归 |
| FIX-06 | Workflow.cmdIndependent() 先鉴权与防存在性探测 | cmdIndependent() 原先在 tx.execute() 写入 asset_command 之后才执行 authorize，导致被 403/404 拒绝的请求仍留下幂等脏行；emergencySwap/Reviews 回调先查目标单据再校验角色，非管理员可通过 404 vs 403 探测单据 ID 是否存在。 | 将 authorize.run() 移入 cmdIndependent() 的事务内部且置于 INSERT INTO asset_command 之前，并在 emergencySwap()、requireNonLeadManagerForRequest() 与 requireNonLeadManagerForLine() 首行优先调用 wf.requireManager()。 | PoC 4 C4-2 负责人与非管理员调用 emergency-swap 被 403 拒绝后 asset_command 对应 operation_id 行数为 0 |
| FIX-07 | Inspections.amend() 责任字段校验 | amend() 未校验 responsibility_kind 枚举，且直接对 body.get("responsible_user_id").asString() 取值，传入非字符串（如 123）、空串或无效责任人时可能触发 500 或写入脏责任数据。 | 补齐 responsibility_kind 非空及 user/no_fault 枚举校验；使用 optText 安全解析 responsible_user_id（非字符串返回 400 FORM_INVALID），no_fault 时强制置空，user 时校验非空（422）且账号存在（404）。 | PoC 4 C4-3 修订非法参数回归（123 -> 400 FORM_INVALID，空责任人/非法类型 -> 422 GATE_RESPONSIBILITY_REQUIRED） |
| FIX-08 | AiPlanner 响应体超时控制 | HttpRequest.timeout 只在响应头返回前生效；DeepSeek 官方接口在生成完成前就返回 chunked 响应头（实测约 0.3s），旧实现用 BodyHandlers.ofInputStream() 之后读取响应体没有任何截止时间，AI_TIMEOUT_SECONDS=1 时请求仍等待约 5–6s，最终按解析失败降级而不是 timeout。 | 记录请求开始时间与截止时间，在虚拟线程中读取响应体并按剩余预算 future.get(remaining) 等待；超时立即抛出 timeout PlanFailure（由后台读取线程负责关闭响应流），既保留 2 MB 响应上限，也不让超时请求阻塞 Tomcat 线程。 | C6-5（AI_TIMEOUT_SECONDS=1 实测 1092.94 ms 返回 timeout 降级、ai_call_log outcome=timeout/http_status=NULL/latency_ms=1010）；AiPlannerTest.delayedBodyAfterEarlyHeadersStillTimesOut |
| FIX-09 | AiPlanner 推理型模型输出预算 | deepseek-flash 等推理型模型会先在 reasoning_content 中输出推理过程；旧实现固定 max_tokens=900 会被推理内容耗尽，返回 finish_reason=length 且 content 为空/截断，切换 DeepSeek 官方接口后的真实模型调用中约 29%（7/24）降级为「AI 建议无法解析」。 | 将请求 max_tokens 提升为 4096（AiPlanner.MAX_TOKENS 常量），为 reasoning + JSON 答案预留预算；单测锁定请求载荷中的 max_tokens。 | C6-1 真实模型采样（修复后 20/20 成功样本、0 解析降级、P95 9069.76 ms）；AiPlannerTest.requestPayloadIsMinimalAndKeyStaysInAuthorizationHeader |

## 5. 未纳入项与后续生产演进边界

| 事项 | 本次状态 | 原因 / 边界 | 后续演进 |
| --- | --- | --- | --- |
| AI 建议内容覆盖率与准确性人工标注正式验收 | 小样本试跑（未完成正式验收） | PoC 6 聚焦网关延迟、超时、配额并发与安全边界；PoC 7 补充了 14 场景（16 次非降级调用）探索性观测，其中 C7-1 仅完成 7 场景单次必选品类出现率试跑（未校验数量充足性与型号最优性），尚未构建 SRS §7.8.3 要求的 ≥20 场景冻结人工标注集。 | 构建 ≥20 个冻结的人工标注典型拍摄场景集，分别统计品类召回、数量合理性、型号适配度与人工采纳率。 |
| AI Token/费用计量与预算熔断 | 未纳入 | V4__ai.sql 的 ai_call_log 仅记录账号、模型、结果、HTTP 状态与耗时，未记录 token 用量与费用，也未实现架构文档中暂定的 100 元总预算熔断；本轮实测仅验证每账号每日次数配额（AI_DAILY_QUOTA）。 | 在外部响应中解析 usage 字段并追加落库（不保存提示词与响应正文），补齐费用估算、预算阈值告警与超限熔断。 |
| ISSUE-08 return_day_guard | 未纳入 | 提前归还后的同日冲突最终日期口径在团队文档（06-待解决议题与风险.md ISSUE-08）中仍待裁决，return_day_guard 保守门禁表尚未在 V3–V5 迁移中实现，本轮 PoC 按设计边界不启用亦不宣称已验证。 | 待团队裁决提前归还最终日期口径后，补齐 return_day_guard 迁移、历史事件回填及跨日/并发归还批准回归用例。 |
| 24h 临时图片物理删文件 Job | 未纳入 | 当前已实现未绑定临时图片 24h 后鉴权拒绝，但没有定时任务物理删除对象存储/私有卷文件；本 PoC 只验证读取鉴权与重启后文件一致性。 | 生产需增加可观测的清理 Job（失败重试、审计、孤儿文件对账），并与数据库证据行生命周期一致。 |
| asset_audit 审计字段扩展与保留策略 | 未纳入 | 当前 asset_audit 采用 6 列精简结构（audit_id, actor_id, action, target_id, payload, occurred_at），尚未按设计 §4.5.5 表 4-6 拆出独立 target_type 与 operation_id 列（operation_id 当前存于 asset_command）；非弃用资产的保留期限策略仍待裁决。 | 生产演进中补齐 target_type / operation_id 结构化列、明确各类审计记录保留期限及 payload 白名单脱敏策略。 |
| 独立迁移数据库账号 | 未纳入 | 当前 Flyway 与应用共用 gearflow 业务账号，未拆分 DDL/迁移账号与运行时最小权限账号。 | 生产需拆分 migration 账号与 runtime 账号，限制 DDL 权限、轮换凭据并纳入密钥管理。 |

## 6. 性能边界与注意事项

- 所有耗时均为本机 Docker Desktop 单节点、回环 HTTP、同源 Caddy 入口条件下的实测值；不能直接外推为公网、跨地域或生产集群的 SLA。
- P1 管理员总览与 P6 项目工作台都会在首屏聚合多个项目的批次/明细，项目数增长时请求数随之增长；本次规模 B 的 P95 应结合这一 N+1 聚合方式解读。
- P6 当前列表分组只展示「我负责 / 我参与 / 已归档」；manager 登录时若没有任何 manager 作为负责人的项目，列表可能没有活跃项目行。本次数据集特意保留了 manager 负责的展示项目，以保证 P6 首屏有真实业务数据可测。
- 为让 P1/P6 在 manager 登录下聚合全部项目且不产生预期 403 控制台噪声，PoC 5 在性能测量完成后把 manager 以 participant 加入项目；该成员关系是首屏测量夹具，不改变设备/项目/预约计数。
- C5-2 的严格行计数覆盖业务表；Spring Session 的持久性由重建前后复用同一 Cookie 的 /api/auth/me 200 证明。就绪探测会创建匿名 SPRING_SESSION 行，因此未把会话表行数纳入业务表 100% 一致断言。
- run_all.py 在 PoC 4 后重置一次 gfpoc 卷，确保 PoC 5 的规模 A 严格为 31 台设备；--skip-compose 复用旧栈时，规模 A 可能大于 31 台，需以 JSON 中的实际计数为准。
- 热点设备并发批准中，9 个冲突者的耗时包含 InnoDB 行锁排队时间；这部分等待是保证「恰好 1 条有效预约」的串行化成本，不应与无争用的常规审批 P95 混为一谈。
- 图片上传的 ~4.5MB 档位已接近 5MB 上限；移动网络现场使用时需要预留编码、重试与网络抖动余量，不能把 5MB 当作稳定可用预算。
- 报告生成器在写出 POC_REPORT.md 后会扫描结果目录，确认 BOOTSTRAP_PASSWORD、DB_PASSWORD 与 AI_API_KEY 未出现在任何 JSON/Markdown 中。
- Playwright N=10 测量全程复用同一 BrowserContext，测得的是浏览器静态资源热缓存条件下的接口聚合与首屏渲染耗时（非冷缓存首次下载静态资源耗时）。
- Playwright 登录初始化阶段对 /api/auth/me 的未登录探测会产生 1 条预期 401 浏览器控制台记录，已登录进入 P1/P2/P6 后均为 0 报错。
- PoC 6 的 AI 延迟基线为单线程顺序 20 次成功（degraded=false）响应，经本机回环 Caddy 入口访问配置的 OpenAI 兼容 AI 网关的端到端耗时（含网络往返与模型生成），受网络与模型负载影响，不能直接外推为其它区域/时段的 SLA。
- PoC 6 的延迟达标结论以 C6-1 的 sample_completed（N=20 成功样本）为前提：若模型在 AI_TIMEOUT_SECONDS（1–15s）上限内频繁超时或返回 finish_reason=length（常见于带推理过程的模型），C6-1 会在连续 3 次降级后提前停止并记录 meets_p95_target=false；此时视为当前模型配置未满足 SRS §7.3 的 AI P95 ≤ 15s 目标，不能以少量成功样本外推。
- PoC 6 的降级/配额并发探针使用格式合法但无效的测试 Key 触发真实上游 401，或使用不存在的 model 触发上游 4xx；这些失败调用同样计入每日配额，与 ai_call_log 的 outcome/error 记录一致。
- PoC 6 的超时用例通过临时将后端 AI_TIMEOUT_SECONDS 置为 1 并重建 backend 容器触发服务端 HttpTimeoutException，验证完成后恢复为原始超时值；该操作复用 gfpoc 卷，不清理数据库数据。
- PoC 6 的密钥/提示词边界扫描覆盖 MySQL 全库 mysqldump、backend+ingress 日志（含超时重启前后各容器实例）、后端容器环境变量与全部 AI 响应体；结果文件只保存命中计数与摘要哈希，不保存明文密钥。
- BYOK 密钥按设计仅保存在浏览器 localStorage 并随请求体传给后端代理；本 PoC 的扫描范围是服务端进程环境、数据库、日志与响应，不包含用户浏览器 localStorage 的本地留存。
