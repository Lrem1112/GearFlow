# GearFlow PoC 实测汇总报告

> 本报告由 `poc/run_all.py` 从 `poc/results/*.json` 与 `poc/report_metadata.json` 自动生成；数据截止 `2026-12-16T20:02:43+08:00`。所有数字均来自真实运行的 JSON，不手工填写、不外推。

## 1. 测试环境与执行摘要

| PoC | 标题 | 用例数 | 通过 | 通过率 | 结论 |
| --- | --- | --- | --- | --- | --- |
| poc_01_concurrency | PoC 1：同实例并发批准与单项目待审批唯一性 | 5 | 5 | 5/5 (100.0%) | PASS |
| poc_02_idempotency_version | PoC 2：幂等重放与过期版本控制 | 5 | 5 | 5/5 (100.0%) | PASS |
| poc_03_handover_evidence | PoC 3：交接与证据解耦 | 4 | 4 | 4/4 (100.0%) | PASS |
| poc_04_authz_audit | PoC 4：权限边界与审计追加修订 | 4 | 4 | 4/4 (100.0%) | PASS |
| poc_05_deploy_recovery_perf | PoC 5：部署隔离、持久化恢复与性能基线 | 3 | 3 | 3/3 (100.0%) | PASS |
| poc_05_frontend_perf | PoC 5：Playwright 首屏加载基线（P1/P2/P6） | 3 | 3 | 3/3 (100.0%) | PASS |
| 合计 | 5 项 PoC + Playwright 首屏 | 24 | 24 | 24/24 (100.0%) | PASS |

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

## 2. PoC 1–5 逐项详细实测

### PoC 1：并发竞态与数据库唯一约束

#### C1-1 跨项目同实例并发批准（5 轮）

| 轮次 | A 状态 | B 状态 | 胜出 | 败者错误码 | A 耗时 ms | B 耗时 ms | 有效预约 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 200 | 409 | A | GATE_CONFLICT | 63.23 | 77.17 | 1 |
| 2 | 409 | 200 | B | GATE_CONFLICT | 66.25 | 57.58 | 1 |
| 3 | 200 | 409 | A | GATE_CONFLICT | 68.90 | 78.23 | 1 |
| 4 | 200 | 409 | A | GATE_CONFLICT | 59.00 | 68.85 | 1 |
| 5 | 409 | 200 | B | GATE_CONFLICT | 54.56 | 47.76 | 1 |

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
| A | 2026-12-16 ~ 2026-12-17 | 200 | 57.30 | approved |
| B | 2026-12-18 ~ 2026-12-19 | 200 | 41.42 | approved |

- 有效预约数：**2**；明细状态分布：`{"ready_for_checkout": 2}`。

#### C1-5 数据库约束直测

| 项目 | 实测值 |
| --- | --- |
| MySQL 退出码 | 1 |
| 错误包含 1062 | 是 |
| 错误包含 uq_request_project_pending | 是 |
| 失败插入后 pending 数 | 1 |
| 唯一索引行 | borrow_request	0	uq_request_project_pending	1	project_id	A	16	NULL	NULL		BTREE			YES	NULL<br>borrow_request	0	uq_request_project_pending	2	pending_slot	A	16	NULL	NULL	YES	BTREE			YES	NULL |
| MySQL 原始错误 | ERROR 1062 (23000) at line 1: Duplicate entry 'PRJ-0016-1' for key 'borrow_request.uq_request_project_pending' |

### PoC 2：幂等重放、并发同键、过期版本与降权拦截

#### C2-1 顺序重放

| 操作 | 首执 HTTP | 首执重放 | 首执 ms | 重放 HTTP | 重放标记 | 重放 ms | DB 结果行 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| approve | 200 | False | 57.50 | 200 | True | 33.98 | 1 |
| checkout | 204 | False | 39.28 | 204 | True | 23.73 | 1 |
| inspect | 204 | False | 33.78 | 204 | True | 27.85 | 1 |

#### C2-2 同键并发重放

| 操作 | A 状态 | B 状态 | A 重放 | B 重放 | DB 结果行 |
| --- | --- | --- | --- | --- | --- |
| approve | 200 | 200 | True | False | 1 |
| checkout | 204 | 204 | True | False | 1 |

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
| handover/manager | 200 | None | 40.03 | 6c80d8592a53eb1d… |
| inspection/manager | 200 | None | 37.43 | 6c80d8592a53eb1d… |
| handover/project_member | 200 | None | 30.18 | 6c80d8592a53eb1d… |
| inspection/project_member | 200 | None | 15.69 | 6c80d8592a53eb1d… |
| handover/nonmember | 403 | FORBIDDEN | 33.19 | —（403 拒绝） |
| inspection/nonmember | 403 | FORBIDDEN | 31.35 | —（403 拒绝） |
| handover/system_admin | 403 | FORBIDDEN | 30.01 | —（403 拒绝） |
| inspection/system_admin | 403 | FORBIDDEN | 30.20 | —（403 拒绝） |
| unbound/uploader_within_24h | 200 | None | 11.57 | 5988dcd26a170b1b… |
| unbound/other_member_within_24h | 403 | FORBIDDEN | 27.15 | —（403 拒绝） |
| unbound/uploader_after_25h | 403 | FORBIDDEN | 28.34 | —（403 拒绝） |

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
| backend force-recreate | 0 | 4319.19 | 是 | 200 / b98dfae1-f701-4b55-8a10-535ccf602457 | 是 | 是 |
| down + up -d | 0 | 4381.07 | 是 | 200 / b98dfae1-f701-4b55-8a10-535ccf602457 | 是 | 是 |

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
| /api/admin/overview | 44.89 | 32.14 | 500.00 | 是 | 是 |
| /api/admin/todos?kind=pending_approval&limit=20 | 33.65 | 34.28 | 500.00 | 是 | 是 |
| /api/assets | 38.71 | 35.21 | 500.00 | 是 | 是 |
| /api/projects | 36.02 | 38.79 | 500.00 | 是 | 是 |
| /api/projects/PRJ-0002 | 41.86 | 33.94 | 500.00 | 是 | 是 |

10 线程并发只读 P95（每端点 30 个请求）：

| 端点 | 线程 | A P95 ms | B P95 ms | 目标 ms | A 达标 | B 达标 |
| --- | --- | --- | --- | --- | --- | --- |
| /api/admin/overview | 10 | 49.85 | 49.40 | 500.00 | 是 | 是 |
| /api/admin/todos?kind=pending_approval&limit=20 | 10 | 32.72 | 40.18 | 500.00 | 是 | 是 |
| /api/assets | 10 | 61.79 | 43.76 | 500.00 | 是 | 是 |
| /api/projects | 10 | 44.02 | 32.40 | 500.00 | 是 | 是 |
| /api/projects/PRJ-0002 | 10 | 48.47 | 45.51 | 500.00 | 是 | 是 |

申请提交与状态流转 P95（N=15）：

| 操作 | N | A P95 ms | B P95 ms | 目标 ms | A 达标 | B 达标 |
| --- | --- | --- | --- | --- | --- | --- |
| 申请提交 | 15 | 53.46 | 48.55 | 3000.00 | 是 | 是 |
| 批准 | 15 | 64.62 | 62.47 | 2000.00 | 是 | 是 |
| 出库 | 15 | 56.33 | 53.04 | 2000.00 | 是 | 是 |
| 验收 | 15 | 109.69 | 49.85 | 2000.00 | 是 | 是 |

档期冲突校验探针：

| 规模 | HTTP | 错误码 | 耗时 ms | 争用资产 |
| --- | --- | --- | --- | --- |
| 规模 A | 409 | GATE_CONFLICT | 43.52 | CAM-0017 |
| 规模 B | 409 | GATE_CONFLICT | 26.58 | CAM-0017 |

图片上传（规模 B，每档 N=5，目标单张 ≤ 5000 ms 且 ≤ 5 MB）：

| 档位 | 宽 | 高 | 像素 | 字节 | MiB | P95 ms | ≤5MB | 达标 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ~100KB | 220 | 160 | 35200 | 105858 | 0.101 | 50.07 | 是 | 是 |
| ~1MB | 700 | 500 | 350000 | 1050883 | 1.002 | 58.78 | 是 | 是 |
| ~4.5MB | 1500 | 1000 | 1500000 | 4502433 | 4.294 | 136.52 | 是 | 是 |

热点设备并发锁等待（10 个独立库管线程，目标 1×200 + 9×409）：

| 规模 | 线程 | 200 | 409 | 胜出耗时 ms | 冲突 min | 冲突 p50 | 冲突 p95 | 冲突 max | 有效预约 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 规模 A | 10 | 1 | 9 | 44.04 | 60.51 | 69.28 | 80.58 | 82.91 | 1 |
| 规模 B | 10 | 1 | 9 | 34.63 | 42.66 | 59.26 | 65.76 | 65.97 | 1 |

Playwright 首屏加载（规模 B，N=10，目标 P95 ≤ 2000 ms）：

| 页面 | 名称 | N | appReady P95 | DCL P95 | load P95 | 目标 ms | 达标 | 错误数 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1 | 管理员总览 | 10 | 950.23 | 44.56 | 45.00 | 2000.00 | 是 | 0 |
| P2 | 设备台账 | 10 | 223.18 | 39.69 | 40.10 | 2000.00 | 是 | 0 |
| P6 | 项目列表 | 10 | 920.81 | 45.48 | 45.88 | 2000.00 | 是 | 0 |

- 登录态初始化控制台探测记录（`/api/auth/me` 未登录预期 401）：**1 条**（`console: Failed to load resource: the server responded with a status of 401 (Unauthorized)`）；已登录进入 P1/P2/P6 后均为 0 报错。

## 3. 数据来源

| JSON 文件 | 字节 | SHA-256 前缀 |
| --- | --- | --- |
| poc/results/poc_01_concurrency.json | 9116 | f98c195a73ea6938… |
| poc/results/poc_02_idempotency_version.json | 4882 | b268416bdc188ea5… |
| poc/results/poc_03_handover_evidence.json | 11834 | 86f74e9ac591c0e4… |
| poc/results/poc_04_authz_audit.json | 9740 | b4dd3b3b550393ed… |
| poc/results/poc_05_deploy_recovery_perf.json | 56482 | 0e79bb70a3ad9b4c… |
| poc/results/poc_05_frontend_perf.json | 13105 | a3c1d1fe9463c585… |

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

## 5. 未纳入项与后续生产演进边界

| 事项 | 本次状态 | 原因 / 边界 | 后续演进 |
| --- | --- | --- | --- |
| AI 外部 LLM 接入 | 未纳入 | PR #59 已合入 DeepSeek BYOK 网关（AiApi/AiPlanner）及 V4__ai.sql 的 ai_call_log 调用/配额表；但本套非 AI PoC 不配置真实外部模型密钥、不发起外部 LLM 请求，因此未覆盖真实供应商的延迟、超时、配额并发与提示词/描述传输隐私实测，不能把本地降级路径或单元测试视为外部 LLM 验证。 | 在独立 AI 评测环境使用专用测试密钥，按 SRS §7.3 验证 AI P95 ≤ 15s、前端 20s 超时、每日配额并发、超时/非 2xx 降级、BYOK 密钥不落库/日志、发送字段最小化与供应商条款；不得复用生产密钥。 |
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
- 报告生成器在写出 POC_REPORT.md 后会扫描结果目录，确认 BOOTSTRAP_PASSWORD 与 DB_PASSWORD 未出现在任何 JSON/Markdown 中。
- Playwright N=10 测量全程复用同一 BrowserContext，测得的是浏览器静态资源热缓存条件下的接口聚合与首屏渲染耗时（非冷缓存首次下载静态资源耗时）。
- Playwright 登录初始化阶段对 /api/auth/me 的未登录探测会产生 1 条预期 401 浏览器控制台记录，已登录进入 P1/P2/P6 后均为 0 报错。
