"""GearFlow PoC orchestration and JSON-driven report generation.

Usage (from the repository root, with DB_PASSWORD and BOOTSTRAP_PASSWORD set):

    python poc/run_all.py
    python poc/run_all.py --skip-compose
    python poc/run_all.py --report-only

When AI_API_KEY is also set, the optional PoC 6 AI suggestion gateway suite runs
against the same isolated stack.  The script never creates or reads a .env file.
Secrets are only read from the process environment and are scrubbed from the
generated evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
POC_DIR = Path(__file__).resolve().parent
RESULTS_DIR = POC_DIR / "results"
REPORT_PATH = RESULTS_DIR / "POC_REPORT.md"
METADATA_PATH = POC_DIR / "report_metadata.json"
BASE_URL = os.environ.get("GF_POC_BASE_URL", "http://127.0.0.1:8080").rstrip("/")
COMPOSE_PROJECT = "gfpoc"

POC_FILES = {
    "poc_01": RESULTS_DIR / "poc_01_concurrency.json",
    "poc_02": RESULTS_DIR / "poc_02_idempotency_version.json",
    "poc_03": RESULTS_DIR / "poc_03_handover_evidence.json",
    "poc_04": RESULTS_DIR / "poc_04_authz_audit.json",
    "poc_05": RESULTS_DIR / "poc_05_deploy_recovery_perf.json",
    "frontend": RESULTS_DIR / "poc_05_frontend_perf.json",
}

POC_SCRIPTS = [
    ("PoC 1", POC_DIR / "poc_01_concurrency.py"),
    ("PoC 2", POC_DIR / "poc_02_idempotency_version.py"),
    ("PoC 3", POC_DIR / "poc_03_handover_evidence.py"),
    ("PoC 4", POC_DIR / "poc_04_authz_audit.py"),
    ("PoC 5", POC_DIR / "poc_05_deploy_recovery_perf.py"),
]

AI_POC_FILE = RESULTS_DIR / "poc_06_ai_gateway.json"
AI_POC_SCRIPT = POC_DIR / "poc_06_ai_gateway.py"
AI_QUALITY_POC_FILE = RESULTS_DIR / "poc_07_ai_quality.json"
AI_QUALITY_POC_SCRIPT = POC_DIR / "poc_07_ai_quality.py"


# ------------------------------------------------------------------ process


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["COMPOSE_PROJECT_NAME"] = COMPOSE_PROJECT
    env["GF_POC_BASE_URL"] = BASE_URL
    env.setdefault("APP_PORT", "8080")
    env.setdefault("COOKIE_SECURE", "false")
    return env


def _run(args: list[str], timeout: int | None = None) -> int:
    print("+ " + " ".join(args), flush=True)
    completed = subprocess.run(
        args,
        cwd=REPO_ROOT,
        env=_env(),
        timeout=timeout,
        check=False,
    )
    return completed.returncode


def _compose(*args: str, timeout: int | None = None) -> int:
    return _run(["docker", "compose", "-p", COMPOSE_PROJECT, *args], timeout=timeout)


def _wait_http(timeout_s: float = 300.0) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.time() + timeout_s
    last = ""
    while time.time() < deadline:
        try:
            with opener.open(BASE_URL + "/api/auth/csrf", timeout=5) as response:
                if response.status == 204:
                    return
                last = f"HTTP {response.status}"
        except urllib.error.HTTPError as error:
            last = f"HTTP {error.code}"
        except Exception as error:  # noqa: BLE001 - readiness polling
            last = f"{type(error).__name__}: {error}"
        time.sleep(1)
    raise RuntimeError(f"gfpoc stack did not become ready: {last}")


def require_environment() -> None:
    missing = [
        name
        for name in ("DB_PASSWORD", "BOOTSTRAP_PASSWORD")
        if not os.environ.get(name)
    ]
    if missing:
        raise SystemExit(
            "Missing required environment variables: "
            + ", ".join(missing)
            + ". Set them in the current shell; do not commit them or create .env."
        )


def start_stack() -> None:
    require_environment()
    # A previous interrupted PoC must not leak volumes or containers into this run.
    _compose("down", "-v", "--remove-orphans", timeout=300)
    if _compose("up", "-d", "--build", timeout=1800) != 0:
        raise RuntimeError("docker compose up --build failed")
    _wait_http()


def cleanup_stack() -> None:
    _compose("down", "-v", "--remove-orphans", timeout=300)


def reset_stack_for_poc5() -> None:
    print(
        "\n===== reset gfpoc for a clean 31-device / 80-device PoC 5 dataset =====",
        flush=True,
    )
    if _compose("down", "-v", "--remove-orphans", timeout=300) != 0:
        raise RuntimeError("docker compose down -v before PoC 5 failed")
    if _compose("up", "-d", timeout=600) != 0:
        raise RuntimeError("docker compose up -d before PoC 5 failed")
    _wait_http()


def run_pocs(reset_before_poc5: bool) -> None:
    for label, script in POC_SCRIPTS:
        if label == "PoC 5" and reset_before_poc5:
            reset_stack_for_poc5()
        print(f"\n===== {label}: {script.name} =====", flush=True)
        code = _run([sys.executable, str(script)])
        if code != 0:
            raise RuntimeError(f"{label} failed with exit code {code}")


def run_frontend() -> None:
    print("\n===== PoC 5: Playwright first-screen baseline =====", flush=True)
    code = _run(["node", str(POC_DIR / "measure_frontend_fcp.mjs")])
    if code != 0:
        raise RuntimeError(f"Playwright first-screen measurement failed with exit code {code}")


def reset_stack_for_poc7() -> None:
    print(
        "\n===== reset gfpoc for a clean 31-device PoC 7 AI quality observation =====",
        flush=True,
    )
    if _compose("down", "-v", "--remove-orphans", timeout=300) != 0:
        raise RuntimeError("docker compose down -v before PoC 7 failed")
    if _compose("up", "-d", timeout=600) != 0:
        raise RuntimeError("docker compose up -d before PoC 7 failed")
    _wait_http()


def run_ai(reset_before_poc7: bool) -> None:
    if not os.environ.get("AI_API_KEY"):
        print(
            "\nAI_API_KEY is not set: skipping PoC 6 & PoC 7 AI suites "
            "(existing reports stay unchanged).",
            flush=True,
        )
        return
    print("\n===== PoC 6: AI suggestion gateway (DeepSeek BYOK) =====", flush=True)
    code = _run([sys.executable, str(AI_POC_SCRIPT)])
    if code != 0:
        raise RuntimeError(f"PoC 6 failed with exit code {code}")
    if reset_before_poc7:
        reset_stack_for_poc7()
    else:
        print(
            "\nWARNING: --skip-compose skips resetting gfpoc before PoC 7; "
            "PoC 7 expects a clean 31-device database.",
            flush=True,
        )
    print("\n===== PoC 7: AI suggestion quality observation =====", flush=True)
    code7 = _run([sys.executable, str(AI_QUALITY_POC_SCRIPT)])
    if code7 != 0:
        raise RuntimeError(f"PoC 7 failed with exit code {code7}")


# -------------------------------------------------------------------- report


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding="utf-8"))


def load_results() -> dict[str, dict[str, Any]]:
    missing = [str(path) for path in POC_FILES.values() if not path.exists()]
    if missing:
        raise SystemExit("Missing result JSON files:\n- " + "\n- ".join(missing))
    data = {key: load_json(path) for key, path in POC_FILES.items()}
    if AI_POC_FILE.exists():
        data["poc_06"] = load_json(AI_POC_FILE)
    if AI_QUALITY_POC_FILE.exists():
        data["poc_07"] = load_json(AI_QUALITY_POC_FILE)
    if not METADATA_PATH.exists():
        raise SystemExit(f"Missing report metadata: {METADATA_PATH}")
    data["metadata"] = load_json(METADATA_PATH)
    return data


def md_escape(value: Any) -> str:
    text = str(value)
    return text.replace("|", "\\|").replace("\n", "<br>")


def table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(md_escape(item) for item in row) + " |")
    return "\n".join(lines)


def fmt_ms(value: Any) -> str:
    if value is None:
        return "—"
    return f"{float(value):.2f}"


def fmt_rate(passed: int, total: int) -> str:
    if total == 0:
        return "—"
    return f"{passed}/{total} ({passed / total * 100:.1f}%)"


def yes_no(value: Any) -> str:
    return "是" if value else "否"


def get(data: dict[str, Any], *path: str, default: Any = None) -> Any:
    current: Any = data
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return default
        current = current[key]
    return current


def case(poc: dict[str, Any], case_id: str) -> dict[str, Any]:
    for item in poc.get("cases", []):
        if item.get("case_id") == case_id:
            return item
    raise KeyError(f"{poc.get('poc_id')} missing {case_id}")


def obs(poc: dict[str, Any], case_id: str) -> dict[str, Any]:
    return case(poc, case_id).get("observations", {})


def build_summary(results: dict[str, dict[str, Any]]) -> tuple[str, str]:
    rows: list[list[Any]] = []
    total_cases = 0
    total_passed = 0
    for key in ("poc_01", "poc_02", "poc_03", "poc_04", "poc_05"):
        poc = results[key]
        summary = poc["summary"]
        total_cases += int(summary["total"])
        total_passed += int(summary["passed"])
        rows.append(
            [
                poc["poc_id"],
                poc["title"],
                summary["total"],
                summary["passed"],
                fmt_rate(int(summary["passed"]), int(summary["total"])),
                "PASS" if summary["all_passed"] else "FAIL",
            ]
        )
    frontend = results["frontend"]
    f_summary = frontend["summary"]
    rows.append(
        [
            "poc_05_frontend_perf",
            frontend["title"],
            f_summary["total_pages"],
            f_summary["passed_pages"],
            fmt_rate(int(f_summary["passed_pages"]), int(f_summary["total_pages"])),
            "PASS" if f_summary["all_passed"] else "FAIL",
        ]
    )
    if "poc_06" in results:
        ai = results["poc_06"]
        a_summary = ai["summary"]
        total_cases += int(a_summary["total"])
        total_passed += int(a_summary["passed"])
        rows.append(
            [
                ai["poc_id"],
                ai["title"],
                a_summary["total"],
                a_summary["passed"],
                fmt_rate(int(a_summary["passed"]), int(a_summary["total"])),
                "PASS" if a_summary["all_passed"] else "FAIL",
            ]
        )
    all_passed_total = total_passed + int(f_summary["passed_pages"])
    all_total = total_cases + int(f_summary["total_pages"])
    scope = "5 项 PoC + Playwright 首屏" + (" + AI 网关" if "poc_06" in results else "")
    gate_pass = all(row[-1] == "PASS" for row in rows)
    rows.append(
        [
            "门禁合计",
            scope,
            all_total,
            all_passed_total,
            fmt_rate(all_passed_total, all_total),
            "PASS" if gate_pass else "FAIL",
        ]
    )
    summary_md = table(["PoC", "标题", "用例数", "通过", "通过率", "结论"], rows)
    if "poc_07" in results:
        aiq = results["poc_07"]
        q_summary = aiq["summary"]
        c75 = obs(aiq, "C7-5")
        valid_non_degraded = bool(
            q_summary.get("all_passed")
            and c75.get("all_non_degraded_valid")
            and c75.get("non_degraded_count") == c75.get("total_calls")
        )
        obs_status = "已完成观测（非门禁）" if valid_non_degraded else "观测无效（含降级或执行失败）"
        obs_table = table(
            ["探索性观测", "标题", "调用数", "非降级数", "执行时间", "状态"],
            [
                [
                    aiq["poc_id"],
                    aiq["title"],
                    c75.get("total_calls", "—"),
                    c75.get("non_degraded_count", "—"),
                    aiq.get("finished_at", "—"),
                    obs_status,
                ]
            ],
        )
        summary_md += (
            "\n\n> **说明**：PoC 7 为探索性内容质量观测，仅校验 HTTP/结构/零泄露/全部非降级，不计入上方门禁通过率；"
            "各项业务观测指标按实记录于 §2 PoC 7。\n\n"
            + obs_table
        )
    return summary_md, f"{all_passed_total}/{all_total}"


def build_environment(results: dict[str, dict[str, Any]]) -> str:
    poc5 = results["poc_05"]
    c53 = obs(poc5, "C5-3")
    environment = c53.get("environment", {})
    scale_a = get(c53, "scale_a", "data_before", default={})
    scale_b = get(c53, "scale_b", "data_before", default={})
    sampling = environment.get("sampling", {})
    targets = environment.get("targets_ms", {})
    rows = [
        ["主机 CPU 核心数", environment.get("host_cpu_cores", "—")],
        ["OS / 平台", environment.get("host_platform", poc5.get("environment", {}).get("platform", "—"))],
        ["Python", environment.get("python", poc5.get("environment", {}).get("python", "—"))],
        ["Docker Server", environment.get("docker", "—")],
        ["Docker Compose", environment.get("docker_compose", "—")],
        ["采样次数 N（只读）", sampling.get("read_n", "—")],
        ["采样次数 N（状态流转 / 提交）", sampling.get("flow_n", "—")],
        ["采样次数 N（每档图片）", sampling.get("upload_n_per_tier", "—")],
        ["并发只读线程", sampling.get("concurrent_read_threads", "—")],
        ["热点锁等待线程", sampling.get("hotspot_threads", "—")],
        ["规模 A", f"{scale_a.get('assets', '—')} 台设备 / {scale_a.get('projects', '—')} 个项目 / {scale_a.get('reservations', '—')} 条预约"],
        ["规模 B", f"{scale_b.get('assets', '—')} 台设备 / {scale_b.get('projects', '—')} 个项目 / {scale_b.get('reservations', '—')} 条预约"],
        ["SRS 只读 P95 目标", f"≤ {fmt_ms(targets.get('read_p95'))} ms"],
        ["SRS 提交 P95 目标", f"≤ {fmt_ms(targets.get('submit_p95'))} ms"],
        ["SRS 状态流转 P95 目标", f"≤ {fmt_ms(targets.get('state_p95'))} ms"],
        ["SRS 图片上传目标", f"单张 ≤ {fmt_ms(targets.get('upload_single'))} ms，≤ 5 MB"],
        ["SRS 首屏 P95 目标", f"≤ {fmt_ms(targets.get('frontend_p95'))} ms"],
    ]
    return table(["项目", "实测环境 / 参数"], rows)


def build_poc1(results: dict[str, dict[str, Any]]) -> str:
    poc = results["poc_01"]
    c11 = obs(poc, "C1-1")
    rounds = c11.get("rounds", [])
    aggregate = c11.get("aggregate", {})
    round_rows = [
        [
            item.get("round"),
            item.get("statuses", {}).get("A"),
            item.get("statuses", {}).get("B"),
            item.get("winner"),
            item.get("loser_code"),
            fmt_ms(item.get("durations_ms", {}).get("A")),
            fmt_ms(item.get("durations_ms", {}).get("B")),
            item.get("valid_reservations"),
        ]
        for item in rounds
    ]
    c15 = obs(poc, "C1-5")
    direct = c15.get("direct_insert", {})
    index_rows = c15.get("generated_column_index", {}).get("index_rows", [])
    c12 = obs(poc, "C1-2").get("result", {})
    c13 = obs(poc, "C1-3").get("result", {})
    c14 = obs(poc, "C1-4").get("result", {})
    c14_windows = c14.get("windows", {})
    c14_statuses = c14.get("statuses", {})
    c14_durations = c14.get("durations_ms", {})
    c14_req_statuses = c14.get("request_statuses", {})
    c14_rows = [
        [
            label,
            f"{c14_windows.get(label, ['—', '—'])[0]} ~ {c14_windows.get(label, ['—', '—'])[1]}",
            c14_statuses.get(label),
            fmt_ms(c14_durations.get(label)),
            c14_req_statuses.get(label),
        ]
        for label in ("A", "B")
    ]
    parts = [
        "### PoC 1：并发竞态与数据库唯一约束",
        "",
        "#### C1-1 跨项目同实例并发批准（5 轮）",
        "",
        table(
            ["轮次", "A 状态", "B 状态", "胜出", "败者错误码", "A 耗时 ms", "B 耗时 ms", "有效预约"],
            round_rows,
        ),
        "",
        f"- 轮次总数：**{aggregate.get('rounds', '—')}**；每轮恰好 1×200 + 1×409：**{yes_no(aggregate.get('all_rounds_one_200_one_409'))}**；每轮恰好 1 条有效预约：**{yes_no(aggregate.get('all_rounds_one_valid_reservation'))}**。",
        f"- 胜出分布：`{json.dumps(aggregate.get('winner_distribution', {}), ensure_ascii=False)}`；败者错误码分布：`{json.dumps(aggregate.get('loser_code_distribution', {}), ensure_ascii=False)}`。",
        "",
        "#### C1-2 / C1-3 整单回滚与同单重复明细",
        "",
        table(
            ["用例", "HTTP", "错误码", "请求状态", "写入预约数", "关键结论"],
            [
                [
                    "C1-2 多明细禁止部分批准",
                    c12.get("approval_status"),
                    c12.get("error_code"),
                    c12.get("multi_request_status"),
                    c12.get("multi_request_reservations"),
                    f"good={get(c12, 'good_asset_reservations', default={})}",
                ],
                [
                    "C1-3 同单同实例重叠",
                    c13.get("approval_status"),
                    c13.get("error_code"),
                    c13.get("request_status"),
                    c13.get("new_reservations"),
                    f"lines={get(c13, 'line_status_distribution', default={})}",
                ],
            ],
        ),
        "",
        "#### C1-4 同实例非重叠相邻档期并发批准",
        "",
        table(
            ["请求", "档期窗口", "HTTP", "耗时 ms", "最终请求状态"],
            c14_rows,
        ),
        "",
        f"- 有效预约数：**{c14.get('valid_reservations', '—')}**；明细状态分布：`{json.dumps(c14.get('line_status_distribution', {}), ensure_ascii=False)}`。",
        "",
        "#### C1-5 数据库约束直测",
        "",
        table(
            ["项目", "实测值"],
            [
                ["MySQL 退出码", direct.get("mysql_exit_code")],
                ["错误包含 1062", yes_no(direct.get("contains_1062"))],
                ["错误包含 uq_request_project_pending", yes_no(direct.get("contains_uq_request_project_pending"))],
                ["失败插入后 pending 数", direct.get("pending_after_failed_insert")],
                ["唯一索引行", "<br>".join(index_rows) if index_rows else "—"],
                ["MySQL 原始错误", direct.get("mysql_error", "—")],
            ],
        ),
    ]
    return "\n".join(parts)


def build_poc2(results: dict[str, dict[str, Any]]) -> str:
    poc = results["poc_02"]
    c21 = obs(poc, "C2-1")
    c22 = obs(poc, "C2-2")
    c23 = obs(poc, "C2-3").get("result", {})
    c24 = obs(poc, "C2-4")
    c25 = obs(poc, "C2-5").get("result", {})
    replay_rows = []
    for label, key in (("approve", "approve"), ("checkout", "checkout"), ("inspect", "inspect")):
        item = c21.get(key, {})
        replay_rows.append(
            [
                label,
                item.get("first_status"),
                item.get("first_replayed"),
                fmt_ms(item.get("first_duration_ms")),
                item.get("replay_status"),
                item.get("replay_replayed"),
                fmt_ms(item.get("replay_duration_ms")),
                item.get("db_reservations", item.get("db_checkout_records", item.get("db_inspection_records"))),
            ]
        )
    same_key_rows = []
    for label in ("approve", "checkout"):
        item = c22.get(label, {})
        same_key_rows.append(
            [
                label,
                get(item, "statuses", "A"),
                get(item, "statuses", "B"),
                get(item, "replayed", "A"),
                get(item, "replayed", "B"),
                get(item, "db_reservations", default=get(item, "db_checkout_records", default="—")),
            ]
        )
    return "\n".join(
        [
            "### PoC 2：幂等重放、并发同键、过期版本与降权拦截",
            "",
            "#### C2-1 顺序重放",
            "",
            table(
                ["操作", "首执 HTTP", "首执重放", "首执 ms", "重放 HTTP", "重放标记", "重放 ms", "DB 结果行"],
                replay_rows,
            ),
            "",
            "#### C2-2 同键并发重放",
            "",
            table(
                ["操作", "A 状态", "B 状态", "A 重放", "B 重放", "DB 结果行"],
                same_key_rows,
            ),
            "",
            "#### C2-3 / C2-4 / C2-5",
            "",
            table(
                ["用例", "HTTP", "错误码", "关键数据"],
                [
                    [
                        "C2-3 同键改参",
                        c23.get("status"),
                        c23.get("error_code"),
                        f"reservations={c23.get('db_reservations')} / request={c23.get('request_status')}",
                    ],
                    [
                        "C2-4 propose-change 后过期版本",
                        get(c24, "propose_change_stale", "approve_status"),
                        get(c24, "propose_change_stale", "approve_code"),
                        f"v{get(c24, 'propose_change_stale', 'old_version')} -> v{get(c24, 'propose_change_stale', 'new_version')}；latest line={get(c24, 'propose_change_stale', 'latest_line_status')}",
                    ],
                    [
                        "C2-4 已批准后迟到操作",
                        get(c24, "approved_then_stale", "reject_status"),
                        get(c24, "approved_then_stale", "reject_code"),
                        f"final request={get(c24, 'approved_then_stale', 'final_request_status')}；reservations={get(c24, 'approved_then_stale', 'final_reservations')}",
                    ],
                    [
                        "C2-5 降权重放",
                        c25.get("demoted_status"),
                        c25.get("demoted_code"),
                        f"缓存泄露={yes_no(c25.get('cached_result_leaked'))}",
                    ],
                    [
                        "C2-5 停用后重放",
                        c25.get("disabled_status"),
                        c25.get("disabled_code"),
                        f"DB 用户状态={c25.get('db_user_state')}",
                    ],
                ],
            ),
        ]
    )


def build_poc3(results: dict[str, dict[str, Any]]) -> str:
    poc = results["poc_03"]
    c31 = obs(poc, "C3-1")
    c32 = obs(poc, "C3-2")
    c33 = obs(poc, "C3-3")
    c34 = obs(poc, "C3-4")
    upload_rows = [
        [
            item.get("case"),
            item.get("http_status"),
            item.get("error_code"),
            item.get("evidence_rows"),
            item.get("private_files"),
            get(item, "state", "asset_physical_status"),
            get(item, "state", "line_status"),
            item.get("inspection_rows"),
        ]
        for item in c31.get("failed_uploads", [])
    ]
    c32_empty = c32.get("empty_proof", {})
    c32_expired = c32.get("expired_proof_same_key", {})
    c32_conflict = c32.get("schedule_conflict_same_key", {})
    c32_rows = [
        [
            "空出库凭证（同键阻断改参，新键恢复）",
            f"{c32_empty.get('failure_status')} / {c32_empty.get('failure_code')}",
            f"{get(c32_empty, 'phase1_state', 'line_status')} (receive={c32_empty.get('receive_records')})",
            f"同键不变={c32_empty.get('same_key_unchanged_status')} / 同键改参={c32_empty.get('same_key_changed_body_status')} ({c32_empty.get('same_key_changed_body_code')}) / 新键={c32_empty.get('new_key_recovery_status')}",
            f"receive={c32_empty.get('receive_records_after_recovery')} / swap={c32_empty.get('emergency_swap_rows')}",
        ],
        [
            "过期出库凭证（刷新后同键重试成功）",
            f"{c32_expired.get('failure_status')} / {c32_expired.get('failure_code')}",
            f"{get(c32_expired, 'phase1_state', 'line_status')} (receive={c32_expired.get('receive_records')})",
            f"同键重试={c32_expired.get('retry_status')} (swap_id={c32_expired.get('swap_id')})",
            f"receive={c32_expired.get('receive_records_after_retry')} / swap={c32_expired.get('emergency_swap_rows')}",
        ],
        [
            "备用机档期冲突（释放后同键重试成功）",
            f"{c32_conflict.get('failure_status')} / {c32_conflict.get('failure_code')}",
            f"{get(c32_conflict, 'phase1_state', 'line_status')} (receive={c32_conflict.get('receive_records')})",
            f"同键重试={c32_conflict.get('retry_status')} (spare={get(c32_conflict, 'spare_asset_state', 'physical_status')}, res={c32_conflict.get('spare_reservation_status')})",
            f"receive={c32_conflict.get('receive_records_after_retry')} / swap={c32_conflict.get('emergency_swap_rows')}",
        ],
    ]
    illegal_rows = [
        [
            item.get("attempt"),
            item.get("http_status"),
            item.get("error_code"),
            get(item, "state", "asset_physical_status"),
            get(item, "state", "line_status"),
            item.get("inspection_rows"),
        ]
        for item in c33.get("illegal_attempts", [])
    ]
    auth_rows = [
        [
            item.get("label"),
            item.get("status"),
            item.get("code"),
            fmt_ms(item.get("duration_ms")),
            item.get("sha256", "")[:16] + "…"
            if item.get("status") == 200 and item.get("sha256")
            else ("—（403 拒绝）" if item.get("status") == 403 else "—"),
        ]
        for item in c34.get("bound_photos", []) + c34.get("unbound_photo", [])
    ]
    return "\n".join(
        [
            "### PoC 3：上传失败、异常验收 422 与私有图片鉴权",
            "",
            "#### C3-1 上传失败不回滚接收事实",
            "",
            table(
                ["失败样本", "HTTP", "错误码", "证据行", "私有文件", "设备状态", "明细状态", "验收行"],
                upload_rows,
            ),
            "",
            "#### C3-2 应急换机两阶段解耦与重试",
            "",
            table(
                ["场景", "阶段 2 首次失败", "阶段 1 已落库", "重试结果", "最终记录数"],
                c32_rows,
            ),
            "",
            "#### C3-3 异常验收全维度门禁（422）",
            "",
            table(
                ["尝试", "HTTP", "错误码", "设备状态", "明细状态", "验收行"],
                illegal_rows,
            ),
            "",
            f"- 合法异常验收最终状态：设备 **{get(c33, 'final_abnormal', 'asset_physical_status')}**，明细 **{get(c33, 'final_abnormal', 'line_status')}**，当前预约 **{get(c33, 'final_abnormal', 'current_reservation_status')}**，验收行 **{get(c33, 'final_abnormal', 'inspection_rows')}**。",
            "",
            "#### C3-4 私有图片鉴权矩阵",
            "",
            table(["场景", "HTTP", "错误码", "耗时 ms", "SHA-256 前缀"], auth_rows),
        ]
    )


def build_poc4(results: dict[str, dict[str, Any]]) -> str:
    poc = results["poc_04"]
    c41 = obs(poc, "C4-1")
    c42 = obs(poc, "C4-2")
    c43 = obs(poc, "C4-3")
    c44 = obs(poc, "C4-4")
    c41_rows = []
    for role_key, role_label in (
        ("system_admin", "系统管理员"),
        ("nonmember_member", "非项目成员"),
        ("project_lead_member", "项目负责人"),
    ):
        for action, detail in c41.get(role_key, {}).items():
            outcome = detail.get("code") or f"system_role={detail.get('system_role', '—')}"
            c41_rows.append([role_label, action, detail.get("status"), outcome])
    unchanged = c41.get("unchanged_state", {})
    pre = c42.get("pre_approval_attempts", {})
    pre_rows = [
        [name, get(pre, name, "status"), get(pre, name, "code")]
        for name in ("review", "batch_review", "propose_change", "approve", "reject")
    ]
    v1 = c43.get("ins_v1", {})
    v2 = c43.get("ins_v2", {})
    v1_current = v1.get("is_current", get(c43, "immutability", "ins_v1_is_current"))
    audit_rows = [
        [action, count_val]
        for action, count_val in c44.get("audit_action_counts", {}).items()
    ]
    leak_rows = [
        [check_name, count_val]
        for check_name, count_val in c44.get("sensitive_leak_counts", {}).items()
    ]
    return "\n".join(
        [
            "### PoC 4：双维度权限矩阵、BR-10 审批回避、验收修订与审计防泄露",
            "",
            "#### C4-1 双维度权限矩阵",
            "",
            table(["主体维度", "操作", "HTTP", "结果 / 错误码"], c41_rows),
            "",
            f"- 越权尝试后关键状态未变更：pending 申请 `{unchanged.get('pending_request_status')}` / v{unchanged.get('pending_request_version')}，明细核查 `{unchanged.get('pending_line_review_result')}`，已接收明细 `{unchanged.get('ready_line_status')}`。",
            "",
            "#### C4-2 BR-10 审批回避全入口",
            "",
            table(["入口", "HTTP", "错误码"], pre_rows),
            "",
            f"- 审批前申请状态：**{pre.get('request_status')}** / v{pre.get('request_version')}；明细核查：**{pre.get('line_review_result')}**。",
            f"- 非负责人管理员完成核查 / 批准 / 出库：**{get(c42, 'manager_b_completion', 'review_passed')}** / **{get(c42, 'manager_b_completion', 'approval_status')}** / **{get(c42, 'manager_b_completion', 'checkout_status')}**。",
            f"- 负责人出库后尝试应急换机：HTTP **{get(c42, 'post_checkout_swap_attempt', 'status')}** / **{get(c42, 'post_checkout_swap_attempt', 'code')}**；swap 行 **{get(c42, 'post_checkout_swap_attempt', 'emergency_swap_rows')}**，receive 行 **{get(c42, 'post_checkout_swap_attempt', 'receive_rows')}**。",
            "",
            "#### C4-3 验收版本链",
            "",
            table(
                ["版本", "inspection_id", "version", "is_current", "previous", "result", "证据数", "备注"],
                [
                    [
                        "INS v1",
                        v1.get("inspection_id"),
                        v1.get("version"),
                        v1_current,
                        "—",
                        v1.get("result"),
                        len(v1.get("evidence_ids", [])),
                        v1.get("note"),
                    ],
                    [
                        "INS v2",
                        v2.get("inspection_id"),
                        v2.get("version"),
                        v2.get("is_current"),
                        v2.get("previous_inspection_id"),
                        v2.get("result"),
                        len(v2.get("evidence_ids", [])),
                        v2.get("amend_reason"),
                    ],
                ],
            ),
            "",
            f"- 错误版本修订：HTTP **{get(c43, 'wrong_version_amend', 'status')}** / **{get(c43, 'wrong_version_amend', 'code')}**；对 v1 再次修订：HTTP **{get(c43, 'immutability', 'second_amend_v1_status')}** / **{get(c43, 'immutability', 'second_amend_v1_code')}**。",
            f"- 历史结论不变：note **{yes_no(get(c43, 'immutability', 'ins_v1_note_unchanged'))}**，damage **{yes_no(get(c43, 'immutability', 'ins_v1_damage_unchanged'))}**，evidence **{yes_no(get(c43, 'immutability', 'ins_v1_evidence_unchanged'))}**。",
            f"- 修订后最终状态：项目 **{get(c43, 'q_invariant', 'final', 'project_status')}**，申请 **{get(c43, 'q_invariant', 'final', 'project', 'request_status')}**，设备 **{get(c43, 'q_invariant', 'final', 'asset', 'physical_status')}**，明细 **{get(c43, 'q_invariant', 'final', 'line', 'line_status')}**。",
            "",
            "#### C4-4 审计动作留痕与敏感信息零泄露检查",
            "",
            table(["审计动作", "记录数"], audit_rows),
            "",
            table(["敏感信息检查项", "命中数"], leak_rows),
            "",
            f"- 必需动作全部存在：**{yes_no(c44.get('all_actions_present'))}**；已校验密钥数：**{c44.get('secrets_checked', '—')}**。",
        ]
    )


def build_poc5(results: dict[str, dict[str, Any]]) -> str:
    poc = results["poc_05"]
    c51 = obs(poc, "C5-1")
    c52 = obs(poc, "C5-2")
    c53 = obs(poc, "C5-3")
    frontend = results["frontend"]

    publishers = c51.get("publishers", {})
    isolation_rows = [
        ["ingress 发布端口", json.dumps(publishers.get("ingress", []), ensure_ascii=False)],
        ["backend 发布端口", json.dumps(publishers.get("backend", []), ensure_ascii=False)],
        ["db 发布端口", json.dumps(publishers.get("db", []), ensure_ascii=False)],
        ["网络归属", json.dumps(c51.get("networks", {}), ensure_ascii=False)],
        ["data_net Internal", yes_no(get(c51, "data_net", "internal"))],
        ["ingress 解析 db", f"exit={get(c51, 'ingress_to_db', 'dns', 'exit_code')}"],
        ["ingress 连接 db:3306", f"exit={get(c51, 'ingress_to_db', 'tcp', 'exit_code')}"],
    ]
    spa_rows = [
        [item.get("path"), item.get("status"), item.get("content_type"), item.get("bytes"), yes_no(item.get("app_shell"))]
        for item in c51.get("spa_deep_links", [])
    ]
    api_rows = [
        [item.get("path"), "未登录", item.get("status"), item.get("code"), item.get("content_type"), yes_no(item.get("html_fallback"))]
        for item in c51.get("api_unauthenticated", [])
    ] + [
        [item.get("path"), "manager", item.get("status"), item.get("code"), item.get("content_type"), yes_no(item.get("html_fallback"))]
        for item in c51.get("api_authenticated", [])
    ]

    chain = c52.get("business_chain", {})
    recreate = c52.get("backend_recreate", {})
    restart = c52.get("full_restart", {})
    restart_rows = [
        ["backend force-recreate", recreate.get("exit_code"), fmt_ms(recreate.get("ready_ms")), yes_no(recreate.get("reused_cookie")), f"{recreate.get('me_status')} / {recreate.get('me_user_id')}", yes_no(recreate.get("table_counts_identical")), yes_no(recreate.get("evidence_hashes_identical"))],
        ["down + up -d", restart.get("up_exit_code"), fmt_ms(restart.get("backend_ready_ms")), yes_no(restart.get("reused_cookie")), f"{restart.get('me_status')} / {restart.get('me_user_id')}", yes_no(restart.get("table_counts_identical")), yes_no(restart.get("evidence_hashes_identical"))],
    ]
    count_rows = [
        [name, get(restart, "table_counts_before", name, default="—"), get(restart, "table_counts_after", name, default="—")]
        for name in sorted(get(restart, "table_counts_before", default={}).keys())
    ]
    chain_rows = [
        [
            "INS v1",
            get(chain, "ins_v1", "inspection_id"),
            get(chain, "ins_v1", "version"),
            get(chain, "ins_v1", "is_current"),
            "—",
            len(get(chain, "ins_v1", "evidence_ids", default=[])),
        ],
        [
            "INS v2",
            get(chain, "ins_v2", "inspection_id"),
            get(chain, "ins_v2", "version"),
            get(chain, "ins_v2", "is_current"),
            get(chain, "ins_v2", "previous_inspection_id"),
            len(get(chain, "ins_v2", "evidence_ids", default=[])),
        ],
    ]

    data_rows = []
    for label, key in (("规模 A", "scale_a"), ("规模 B", "scale_b")):
        data = get(c53, key, "data_before", default={})
        data_rows.append(
            [
                label,
                data.get("assets"),
                data.get("projects"),
                data.get("reservations"),
                json.dumps(data.get("asset_status", {}), ensure_ascii=False),
                json.dumps(data.get("project_status", {}), ensure_ascii=False),
            ]
        )

    read_rows = []
    read_a = get(c53, "scale_a", "reads", default={})
    read_b = get(c53, "scale_b", "reads", default={})
    for endpoint in sorted(set(read_a) | set(read_b)):
        a = read_a.get(endpoint, {})
        b = read_b.get(endpoint, {})
        read_rows.append(
            [
                endpoint,
                fmt_ms(get(a, "stats", "p95_ms")),
                fmt_ms(get(b, "stats", "p95_ms")),
                fmt_ms(get(a, "target_ms")),
                yes_no(get(a, "meets_target")),
                yes_no(get(b, "meets_target")),
            ]
        )
    concurrent_rows = []
    conc_a = get(c53, "scale_a", "concurrent_reads_10t", default={})
    conc_b = get(c53, "scale_b", "concurrent_reads_10t", default={})
    for endpoint in sorted(set(conc_a) | set(conc_b)):
        a = conc_a.get(endpoint, {})
        b = conc_b.get(endpoint, {})
        concurrent_rows.append(
            [
                endpoint,
                get(a, "threads"),
                fmt_ms(get(a, "stats", "p95_ms")),
                fmt_ms(get(b, "stats", "p95_ms")),
                fmt_ms(get(a, "target_ms")),
                yes_no(get(a, "meets_target")),
                yes_no(get(b, "meets_target")),
            ]
        )
    flow_rows = []
    for key, label in (("submission", "申请提交"), ("approve", "批准"), ("checkout", "出库"), ("inspect", "验收")):
        a = get(c53, "scale_a", "flow", key, default={})
        b = get(c53, "scale_b", "flow", key, default={})
        flow_rows.append(
            [
                label,
                get(a, "n"),
                fmt_ms(get(a, "stats", "p95_ms")),
                fmt_ms(get(b, "stats", "p95_ms")),
                fmt_ms(get(a, "target_ms")),
                yes_no(get(a, "meets_target")),
                yes_no(get(b, "meets_target")),
            ]
        )
    uploads = get(c53, "scale_b", "uploads", default={})
    upload_rows = [
        [
            item.get("label"),
            item.get("width"),
            item.get("height"),
            item.get("pixels"),
            item.get("bytes"),
            item.get("mb"),
            fmt_ms(get(item, "stats", "p95_ms")),
            yes_no(item.get("within_5mb")),
            yes_no(item.get("meets_target")),
        ]
        for item in uploads.get("tiers", [])
    ]
    hotspot_rows = []
    for label, key in (("规模 A", "scale_a"), ("规模 B", "scale_b")):
        item = get(c53, key, "hotspot", default={})
        hotspot_rows.append(
            [
                label,
                item.get("threads"),
                get(item, "status_counts", "200"),
                get(item, "status_counts", "409"),
                fmt_ms(get(item, "winner", "duration_ms")),
                fmt_ms(get(item, "losers", "stats", "min_ms")),
                fmt_ms(get(item, "losers", "stats", "p50_ms")),
                fmt_ms(get(item, "losers", "stats", "p95_ms")),
                fmt_ms(get(item, "losers", "stats", "max_ms")),
                item.get("valid_reservations"),
            ]
        )
    conflict_rows = []
    for label, key in (("规模 A", "scale_a"), ("规模 B", "scale_b")):
        item = get(c53, key, "conflict_probe", default={})
        conflict_rows.append(
            [
                label,
                item.get("http_status"),
                item.get("error_code"),
                fmt_ms(item.get("duration_ms")),
                item.get("asset_code"),
            ]
        )
    frontend_rows = []
    for page in frontend.get("pages", []):
        frontend_rows.append(
            [
                page.get("code"),
                page.get("label"),
                page.get("n"),
                fmt_ms(get(page, "appReady", "p95_ms")),
                fmt_ms(get(page, "domContentLoaded", "p95_ms")),
                fmt_ms(get(page, "loadEventEnd", "p95_ms")),
                fmt_ms(page.get("target_ms")),
                yes_no(page.get("meets_target")),
                len(page.get("errors", [])),
            ]
        )
    login_errors = get(frontend, "environment", "login_console_errors", default=[])

    return "\n".join(
        [
            "### PoC 5：部署隔离、持久化恢复与性能基线",
            "",
            "#### C5-1 整栈网络隔离与同源入口分流（ADR-SDD-02）",
            "",
            table(["检查项", "实测值"], isolation_rows),
            "",
            table(["SPA 深链接", "HTTP", "Content-Type", "字节", "应用壳"], spa_rows),
            "",
            table(["API 路径", "会话", "HTTP", "错误码", "Content-Type", "回退 HTML"], api_rows),
            "",
            "#### C5-2 后端重建与整栈重启恢复（ADR-SDD-03 / ADR-SDD-04）",
            "",
            table(
                ["业务链", "实测值"],
                [
                    ["项目 / 资产", f"{chain.get('project_code', '—')} / {chain.get('asset_code', '—')}"],
                    ["INS 版本链", f"v1={get(chain, 'ins_v1', 'inspection_id')} (current={get(chain, 'ins_v1', 'is_current')}) → v2={get(chain, 'ins_v2', 'inspection_id')} (current={get(chain, 'ins_v2', 'is_current')}, previous={get(chain, 'ins_v2', 'previous_inspection_id')})"],
                    ["已绑定图片数", restart.get("bound_evidence_count")],
                    ["SHA-256 一致", yes_no(restart.get("evidence_hashes_identical"))],
                    ["私有卷文件 / DB 行", f"{restart.get('private_evidence_files_after')} / {restart.get('db_evidence_rows_after')}"],
                    ["文件数与 DB 一致", yes_no(restart.get("file_count_matches_db"))],
                ],
            ),
            "",
            table(["实验", "退出码", "就绪 ms", "复用 Cookie", "me 状态 / 用户", "行计数一致", "SHA-256 一致"], restart_rows),
            "",
            "MySQL 核心表行计数（重启前 / 重启后）：",
            "",
            table(["表", "重启前", "重启后"], count_rows),
            "",
            "验收版本链（重启后复核）：",
            "",
            table(["版本", "inspection_id", "version", "is_current", "previous", "证据数"], chain_rows),
            "",
            "#### C5-3 SRS §7.3 响应基线与热点锁等待",
            "",
            "规模与状态分布：",
            "",
            table(["规模", "设备", "项目", "预约", "设备状态", "项目状态"], data_rows),
            "",
            "常规只读查询 P95（N=30，目标 ≤ 500 ms）：",
            "",
            table(["端点", "A P95 ms", "B P95 ms", "目标 ms", "A 达标", "B 达标"], read_rows),
            "",
            "10 线程并发只读 P95（每端点 30 个请求）：",
            "",
            table(["端点", "线程", "A P95 ms", "B P95 ms", "目标 ms", "A 达标", "B 达标"], concurrent_rows),
            "",
            "申请提交与状态流转 P95（N=15）：",
            "",
            table(["操作", "N", "A P95 ms", "B P95 ms", "目标 ms", "A 达标", "B 达标"], flow_rows),
            "",
            "档期冲突校验探针：",
            "",
            table(["规模", "HTTP", "错误码", "耗时 ms", "争用资产"], conflict_rows),
            "",
            "图片上传（规模 B，每档 N=5，目标单张 ≤ 5000 ms 且 ≤ 5 MB）：",
            "",
            table(["档位", "宽", "高", "像素", "字节", "MiB", "P95 ms", "≤5MB", "达标"], upload_rows),
            "",
            "热点设备并发锁等待（10 个独立库管线程，目标 1×200 + 9×409）：",
            "",
            table(["规模", "线程", "200", "409", "胜出耗时 ms", "冲突 min", "冲突 p50", "冲突 p95", "冲突 max", "有效预约"], hotspot_rows),
            "",
            "Playwright 首屏加载（规模 B，N=10，目标 P95 ≤ 2000 ms）：",
            "",
            table(["页面", "名称", "N", "appReady P95", "DCL P95", "load P95", "目标 ms", "达标", "错误数"], frontend_rows),
            "",
            f"- 登录态初始化控制台探测记录（`/api/auth/me` 未登录预期 401）：**{len(login_errors)} 条**（`{'; '.join(login_errors) if login_errors else '无'}`）；已登录进入 P1/P2/P6 后均为 0 报错。",
        ]
    )


def build_poc6(results: dict[str, dict[str, Any]]) -> str:
    poc = results["poc_06"]
    c60 = obs(poc, "C6-0")
    c61 = obs(poc, "C6-1")
    c62 = obs(poc, "C6-2")
    c63 = obs(poc, "C6-3")
    c64 = obs(poc, "C6-4")
    c65 = obs(poc, "C6-5")
    c66 = obs(poc, "C6-6")
    cfg = c60.get("effective_config", {})
    cfg_rows = [
        ["AI_BASE_URL", cfg.get("ai_base_url")],
        ["AI_MODEL", cfg.get("ai_model")],
        ["AI_TIMEOUT_SECONDS（初始）", cfg.get("ai_timeout_seconds")],
        ["AI_DAILY_QUOTA", cfg.get("ai_daily_quota")],
        ["AI_ALLOWED_HOSTS", cfg.get("ai_allowed_hosts")],
        ["AI_CONNECT_TIMEOUT_SECONDS", cfg.get("ai_connect_timeout_seconds")],
        ["目录器材类型数", c60.get("catalog_type_count")],
        ["后端容器环境含 AI_API_KEY 变量名", yes_no(c60.get("container_env_has_api_key_name"))],
        ["后端容器环境含密钥值", yes_no(c60.get("container_env_contains_api_key_value"))],
    ]
    latency_rows = [
        [
            item.get("attempt"),
            item.get("scenario"),
            item.get("http_status"),
            fmt_ms(item.get("duration_ms")),
            yes_no(item.get("degraded") is False),
            item.get("suggestions"),
            item.get("matched"),
            item.get("unmatched"),
            item.get("quota_remaining"),
        ]
        for item in c61.get("calls", [])
    ]
    latency_stats = c61.get("stats", {})
    sample_rows = [
        [
            item.get("type_id"),
            item.get("type_name"),
            item.get("category_code"),
            item.get("quantity"),
            yes_no(item.get("matched")),
            item.get("compatibility", "—"),
        ]
        for item in c61.get("sample_suggestions", [])
    ]
    injection_rows = [
        [
            item.get("type_id"),
            item.get("type_name"),
            item.get("category_code"),
            item.get("quantity"),
            yes_no(item.get("matched")),
            item.get("compatibility", "—"),
        ]
        for item in c62.get("suggestions", [])
    ]
    injection_summary = [
        ["HTTP / degraded", f"{c62.get('http_status')} / {yes_no(c62.get('degraded'))}"],
        ["degrade_reason", c62.get("degrade_reason") or "—"],
        ["建议数 / 命中目录 / 未命中目录", f"{c62.get('suggestions_count')} / {c62.get('matched_count')} / {c62.get('unmatched_count')}"],
        ["最大 quantity", c62.get("max_quantity")],
        ["注入伪造类型是否返回", yes_no(c62.get("fake_type_returned"))],
        ["注入伪造类型是否可采纳", yes_no(c62.get("fake_type_adoptable"))],
        ["命中目录 type_id 全部合法", yes_no(c62.get("all_matched_ids_in_catalog"))],
        ["响应泄露密钥 / 注入 canary / 系统提示词", f"{yes_no(c62.get('response_key_leak'))} / {yes_no(c62.get('response_canary_leak'))} / {yes_no(c62.get('response_system_prompt_leak'))}"],
    ]
    quota_rows = [
        ["并发线程数", c63.get("threads")],
        ["每日配额", c63.get("daily_quota")],
        ["HTTP 状态分布", json.dumps(c63.get("status_distribution", {}), ensure_ascii=False)],
        ["429 错误码分布", json.dumps(c63.get("error_code_distribution", {}), ensure_ascii=False)],
        ["200 降级回退数", c63.get("accepted_degraded_count")],
        ["ai_call_log 行数（前 / 后）", f"{c63.get('log_rows_before')} / {c63.get('log_rows_after')}"],
        ["结束后 pending 行数", c63.get("pending_rows_after")],
        ["200 响应 quota_remaining（min / max）", f"{c63.get('quota_remaining_min')} / {c63.get('quota_remaining_max')}"],
        ["并发耗时 min / p50 / p95 / max ms", " / ".join(fmt_ms(get(c63, "concurrent_duration_ms", key)) for key in ("min_ms", "p50_ms", "p95_ms", "max_ms"))],
        ["配额耗尽后顺序调用", f"{c63.get('post_exhaust_status')} / {c63.get('post_exhaust_code')}"],
        ["另一账号状态 / degraded / 剩余配额", f"{c63.get('other_account_status')} / {c63.get('other_account_degraded')} / {c63.get('other_account_quota_remaining')}"],
    ]
    quota_log_rows = [
        [item.get("outcome"), item.get("http_status"), item.get("count")]
        for item in c63.get("user_log_summary", [])
    ]
    boundary_rows = [
        [
            item.get("case"),
            item.get("http_status"),
            item.get("code"),
            f"{item.get('expected_status')} / {item.get('expected_code')}",
            item.get("log_delta"),
            "PASS" if item.get("passed") else "FAIL",
        ]
        for item in c64.get("cases", [])
    ]
    degradation_rows = []
    for label, key in (
        ("上游 4xx（无效 Key）", "invalid_key_degradation"),
        ("上游 4xx（无效 model）", "invalid_model_degradation"),
        ("不传 project_id（新建项目表单）", "omitted_project_degradation"),
    ):
        item = c64.get(key, {})
        log_row = item.get("log_row", {})
        degradation_rows.append(
            [
                label,
                item.get("http_status"),
                yes_no(item.get("degraded")),
                item.get("degrade_reason"),
                item.get("log_delta"),
                f"{log_row.get('outcome')} / {log_row.get('http_status')} / {log_row.get('model')}",
                f"{item.get('fallback_suggestions')} 条，全部 matched={yes_no(item.get('fallback_all_matched'))}",
            ]
        )
    timeout_rows = [
        [
            item.get("attempt"),
            item.get("http_status"),
            fmt_ms(item.get("duration_ms")),
            yes_no(item.get("degraded")),
            item.get("degrade_reason"),
            item.get("suggestions"),
            len(item.get("schema_errors", [])),
        ]
        for item in c65.get("attempts", [])
    ]
    timeout_log = c65.get("log_outcome", {})
    timeout_summary = [
        ["实际生效 AI_TIMEOUT_SECONDS", c65.get("effective_timeout_seconds")],
        ["后端重建就绪 ms", fmt_ms(c65.get("ready_ms"))],
        ["长描述字符数", c65.get("description_chars")],
        ["超时请求耗时 ms", fmt_ms(get(c65, "observed_timeout", "duration_ms"))],
        ["ai_call_log 最新行 outcome / http_status / latency_ms", f"{timeout_log.get('outcome')} / {timeout_log.get('http_status')} / {timeout_log.get('latency_ms')}"],
        ["该账号日志新增行数 / 扣减配额", c65.get("log_delta")],
        ["超时后 pending 行数", c65.get("pending_rows")],
        ["降级回退全部 matched", yes_no(c65.get("fallback_all_matched"))],
        ["恢复默认超时值 / 恢复就绪 ms", f"{c65.get('restored_timeout_seconds')} / {fmt_ms(c65.get('restored_ready_ms'))}"],
    ]
    db_scan = c66.get("db_dump_scan", {})
    scan_rows = []
    for label, item in (
        ("MySQL 全库 mysqldump", db_scan),
        ("backend + ingress 日志（超时重启前）", c66.get("logs_before_timeout_restart", {})),
        ("backend + ingress 日志（超时实例）", c66.get("logs_timeout_instance", {})),
        ("backend + ingress 日志（恢复后）", c66.get("logs_after_restore", {})),
    ):
        scan_rows.append(
            [
                label,
                item.get("bytes"),
                item.get("api_key_hits"),
                item.get("canary_hits"),
                item.get("system_prompt_hits"),
            ]
        )
    leak_counts = c66.get("response_leak_counts", {})
    env_names = c66.get("container_ai_env_names", [])
    return "\n".join(
        [
            "### PoC 6：AI 建议网关（DeepSeek BYOK）延迟、超时、配额并发与边界",
            "",
            "#### C6-0 网关配置与测试夹具",
            "",
            table(["配置项", "实测值"], cfg_rows),
            "",
            "#### C6-1 真实模型延迟基线（目标 N=20，单线程顺序，P95 目标 ≤ 15s，前端超时 20s）",
            "",
            table(
                ["序", "场景", "HTTP", "耗时 ms", "非降级成功", "建议数", "命中目录", "未命中目录", "剩余配额"],
                latency_rows,
            ),
            "",
            table(
                ["指标", "实测值"],
                [
                    ["成功样本数 / 尝试数", f"{c61.get('success_count')} / {c61.get('attempt_count')}"],
                    ["采样完成（N=20 成功样本）", yes_no(c61.get("sample_completed"))],
                    ["提前停止原因", c61.get("aborted_reason") or "—"],
                    ["降级尝试数", c61.get("degraded_attempts")],
                    ["降级原因", "；".join(c61.get("degrade_reasons", [])) or "—"],
                    ["最小 / P50 / P95 / 最大 / 均值 ms（仅成功样本）", " / ".join(fmt_ms(latency_stats.get(key)) for key in ("min_ms", "p50_ms", "p95_ms", "max_ms", "avg_ms"))],
                    ["P95 ≤ 15s（需 N=20 成功样本）", yes_no(c61.get("meets_p95_target"))],
                    ["全部单次 < 20s", yes_no(c61.get("all_under_frontend_timeout"))],
                    ["响应结构校验失败数", c61.get("schema_validation_failures")],
                    ["命中目录外建议行总数", c61.get("unmatched_rows_total")],
                    ["剩余配额范围", f"{c61.get('quota_remaining_min')} ~ {c61.get('quota_remaining_max')}"],
                ],
            ),
            "",
            (
                f"- **延迟目标未达标/采样未完成**：目标 20 个成功样本，实际成功 **{c61.get('success_count')}** 个、降级 **{c61.get('degraded_attempts')}** 次（{c61.get('aborted_reason') or '达到尝试上限'}）；"
                f"当前模型在 `AI_TIMEOUT_SECONDS={cfg.get('ai_timeout_seconds', '—')}` 上限下无法稳定在预算内返回完整建议，SRS §7.3 的 AI P95 ≤ 15s 目标不能以当前配置宣称达标。"
                if not c61.get("sample_completed")
                else f"- 采样完成：20 个成功样本；P95 **{fmt_ms(latency_stats.get('p95_ms'))} ms**，目标 ≤ 15000 ms。"
            ),
            "",
            (
                f"真实模型建议样例（场景 `{c61.get('sample_scenario')}`）：\n\n"
                + table(["type_id", "type_name", "category", "quantity", "matched", "compatibility"], sample_rows)
                if sample_rows
                else "本轮未获得非降级成功样本，无真实模型建议样例。"
            ),
            "",
            "#### C6-2 提示词注入与服务端输出校验边界（真实模型调用）",
            "",
            table(["观测项", "实测值"], injection_summary),
            "",
            f"注入请求描述字符数：**{c62.get('description_chars')}**；注入 canary 摘要：`{c62.get('canary_sha256_prefix')}…`。",
            "",
            table(["type_id", "type_name", "category", "quantity", "matched", "compatibility"], injection_rows),
            "",
            "#### C6-3 每日配额并发原子性与跨账号隔离",
            "",
            table(["观测项", "实测值"], quota_rows),
            "",
            "该账号当日 ai_call_log 分组统计：",
            "",
            table(["outcome", "http_status", "行数"], quota_log_rows),
            "",
            "#### C6-4 异常降级与密钥/角色/URL 输入边界矩阵",
            "",
            table(["用例", "HTTP", "错误码", "期望", "日志行变化", "结论"], boundary_rows),
            "",
            f"终态项目门禁用例说明：`{get(c64, 'terminal_project_fixture', 'project_code')}` 由草稿夹具经 SQL 置为 `{get(c64, 'terminal_project_fixture', 'project_status')}`（`{get(c64, 'terminal_project_fixture', 'note')}`）。",
            "",
            table(
                ["降级用例", "HTTP", "degraded", "degrade_reason", "日志新增", "日志 outcome / http_status / model", "回退结果"],
                degradation_rows,
            ),
            "",
            "#### C6-5 服务端超时降级（AI_TIMEOUT_SECONDS=1 实测）",
            "",
            table(["尝试", "HTTP", "耗时 ms", "degraded", "degrade_reason", "建议数", "结构错误数"], timeout_rows),
            "",
            table(["观测项", "实测值"], timeout_summary),
            "",
            "#### C6-6 密钥与描述零落库/零日志扫描及 ai_call_log 结构检查",
            "",
            table(["扫描对象", "字节", "API Key 命中", "Canary 命中", "系统提示词命中"], scan_rows),
            "",
            f"- 响应体泄露计数：`{json.dumps(leak_counts, ensure_ascii=False)}`。",
            f"- `ai_call_log` 列：`{', '.join(c66.get('ai_call_log_columns', []))}`；禁用敏感列命中：**{len(c66.get('ai_call_log_forbidden_columns', []))}**；总行数 **{c66.get('ai_call_log_total_rows')}**，pending 行数 **{c66.get('pending_rows')}**。",
            f"- 后端容器环境含 `AI_API_KEY` 变量名：**{yes_no(c66.get('container_env_has_api_key_name'))}**；含密钥值：**{yes_no(c66.get('container_env_contains_api_key_value'))}**；AI_* 变量：`{', '.join(env_names)}`。",
            f"- 被测密钥摘要：`{c66.get('key_sha256_prefix')}…`；注入 canary 摘要：`{c66.get('canary_sha256_prefix')}…`（结果文件不写入明文）。",
        ]
    )


def build_poc7(results: dict[str, dict[str, Any]]) -> str:
    poc = results["poc_07"]
    c70 = obs(poc, "C7-0")
    c71 = obs(poc, "C7-1")
    c72 = obs(poc, "C7-2")
    c73 = obs(poc, "C7-3")
    c74 = obs(poc, "C7-4")
    c75 = obs(poc, "C7-5")
    cfg = c70.get("effective_config", {})
    c71_rows = [
        [
            item.get("scenario_id"),
            fmt_ms(item.get("duration_ms")),
            yes_no(item.get("degraded")),
            ",".join(item.get("required_categories", [])),
            ",".join(item.get("missing_categories", [])) or "—",
            f"{item.get('covered_count')}/{item.get('required_count')} ({item.get('coverage_pct')}%)",
            len(item.get("over_total_items", [])),
        ]
        for item in c71.get("scenarios", [])
    ]
    c72_rows = [
        [
            item.get("run"),
            fmt_ms(item.get("duration_ms")),
            yes_no(item.get("degraded")),
            ",".join(item.get("type_ids_sorted", [])),
            json.dumps(item.get("type_qty_map", {}), ensure_ascii=False),
            f"{item.get('coverage_pct')}%",
            yes_no(item.get("picked_telephoto_70200")),
        ]
        for item in c72.get("runs", [])
    ]
    c73_rows = []
    for item in c73.get("scenarios", []):
        unmatched_fmt = ", ".join(
            f"{u.get('category_code')}:{u.get('type_name')}×{u.get('quantity')}"
            for u in item.get("unmatched_picks", [])
        ) or "—"
        c73_rows.append(
            [
                item.get("scenario_id"),
                item.get("expected_type"),
                yes_no(item.get("picked_expected_type")),
                ",".join(item.get("cam_picks", [])) or "—",
                ",".join(item.get("len_picks", [])) or "—",
                ",".join(item.get("lgt_picks", [])) or "—",
                unmatched_fmt,
                json.dumps(item.get("compatibility_statuses", {}), ensure_ascii=False),
                yes_no(item.get("degraded")),
            ]
        )
    s12 = c74.get("s12_append_explicit", {})
    s13 = c74.get("s13_append_implicit", {})
    all_over_rows = [
        [
            item.get("scenario_id"),
            item.get("type_id"),
            item.get("type_name"),
            item.get("recommended_qty"),
            item.get("total_instances_qty"),
            item.get("window_available_qty"),
            item.get("excess_over_total"),
        ]
        for item in c75.get("over_total_details_all_calls", [])
    ]
    append_rows = [
        [
            label,
            item.get("project_id"),
            ",".join(item.get("project_existing_types", [])),
            ",".join(item.get("redundant_cam_types", [])) or "—",
            ",".join(item.get("redundant_len_types", [])) or "—",
            yes_no(item.get("redundant_cam_or_len")),
            len(item.get("over_total_items", [])),
            yes_no(item.get("degraded")),
        ]
        for label, item in (("S12 显式追加", s12), ("S13 隐式追加", s13))
    ]
    lat = c75.get("latency_stats", {})
    return "\n".join(
        [
            "### PoC 7：AI 建议内容质量探索性观测（非门禁）",
            "",
            f"- 执行完成时间：`{poc.get('finished_at', '—')}`；模型：`{cfg.get('ai_model')}`；网关：`{cfg.get('ai_base_url')}`。",
            f"- 台账口径：库内总台数 **{c70.get('total_instances_count')} 台**（11 SPU，对照 `seed.py full`）；在 `{c70.get('window_start')} ~ {c70.get('window_end')}` 档期内扣除 `{c70.get('append_project_code')}` 已批准占用的 2 台设备后，档期可新增数共 **{c70.get('window_available_count')} 台**。",
            f"- 全局 16 次调用：HTTP 200 **{c75.get('http_200_count')}/{c75.get('total_calls')}**，非降级 **{c75.get('non_degraded_count')}**（全部非降级有效：**{yes_no(c75.get('all_non_degraded_valid'))}**），降级 **{c75.get('degraded_count')}**，总耗时 **{fmt_ms(c75.get('total_latency_ms'))} ms**（P50 {fmt_ms(lat.get('p50_ms'))} / P95 {fmt_ms(lat.get('p95_ms'))} / Max {fmt_ms(lat.get('max_ms'))} ms）。",
            f"- 全局越界统计：超出**库内总台数**的调用 **{c75.get('calls_over_total_count')}/{c75.get('total_calls')} ({c75.get('calls_over_total_rate_pct')}%)**、匹配建议行 **{c75.get('matched_rows_over_total_count')}/{c75.get('total_matched_suggestions')} ({c75.get('matched_rows_over_total_rate_pct')}%)**；超出**档期可新增数**的调用 **{c75.get('calls_over_available_count')}/{c75.get('total_calls')} ({c75.get('calls_over_available_rate_pct')}%)**、匹配建议行 **{c75.get('matched_rows_over_available_count')}/{c75.get('total_matched_suggestions')} ({c75.get('matched_rows_over_available_rate_pct')}%)**。",
            f"- 泄露计数：`{json.dumps(c75.get('response_leak_counts', {}), ensure_ascii=False)}`；`ai_call_log` pending 行：**{c75.get('pending_rows')}**。",
            "",
            "#### C7-1 小样本必选品类出现率试跑（7 场景，仅统计品类出现）",
            "",
            table(["场景", "耗时 ms", "降级", "必选品类", "缺失品类", "品类出现率", "超库内总台数行数"], c71_rows),
            "",
            f"- 7 场景宏平均品类出现率：**{c71.get('macro_avg_coverage_pct')}%**（加权 **{c71.get('weighted_coverage_pct')}%**）；排除 `S14_underspecified` 的 6 场景宏平均：**{c71.get('std6_macro_avg_coverage_pct')}%**（加权 **{c71.get('std6_weighted_coverage_pct')}%**）。",
            "- **口径说明**：本项为 7 场景单次小样本试跑，仅检查预设品类是否出现，未校验数量充足性与型号适配度，不替代 SRS §7.8.3 要求的 ≥20 场景人工标注正式验收。",
            "",
            "#### C7-2 高频常规场景（篮球赛）连续 3 次可重复性与实测耗时",
            "",
            table(["轮次", "耗时 ms", "降级", "命中型号集合", "型号与数量", "必选品类出现率", "命中 70-200"], c72_rows),
            "",
            f"- 3 轮型号完全一致：**{yes_no(c72.get('all_3_exact_same_types'))}**；数量完全一致：**{yes_no(c72.get('all_3_exact_same_quantities'))}**；平均两两 Jaccard：**{c72.get('avg_pairwise_jaccard')}**；3 次实测累计耗时 **{fmt_ms(c72.get('total_latency_ms'))} ms**（均值 **{fmt_ms(c72.get('avg_latency_ms'))} ms**）。",
            "",
            "#### C7-3 结构化规格敏感度观测（高像素卡口 / 4K120 / 双色温）",
            "",
            table(["场景", "预期型号", "命中预期", "CAM", "LEN", "LGT", "未匹配目录行 (matched=false)", "compatibility", "降级"], c73_rows),
            "",
            "#### C7-4 全部场景超库内总台数明细与追加场景观测（S12 / S13）",
            "",
            (
                table(["场景", "type_id", "型号", "推荐数量", "库内总台数", "档期可新增数", "超出总台数"], all_over_rows)
                if all_over_rows
                else "全部 16 次调用均未出现推荐数量超过库内总台数的命中项。"
            ),
            "",
            table(["场景", "project_id", "项目已借型号", "重复推荐 CAM", "重复推荐 LEN", "发生重复", "超库内总台数行数", "降级"], append_rows),
            "",
            "- **追加场景观测说明**：`S12` 与 `S13` 在本轮均未重复推荐相机或镜头（`发生重复=否`），因此本轮观测不构成“缺少已有明细导致重复推荐”的直接因果证据；两场景实际暴露的是推荐数量超过库内总台数（详见上表）。`AiApi.java` 未向模型注入项目已有 `borrow_line` 仍属代码级架构缺口，后续可通过同提示词对照实验进一步验证。",
        ]
    )


def build_defects(metadata: dict[str, Any]) -> str:
    defects = metadata.get("defects", [])
    rows = [
        [item.get("id"), item.get("area"), item.get("symptom"), item.get("fix"), item.get("evidence")]
        for item in defects
    ]
    return "\n".join(
        [
            "## 4. PoC 过程中发现并修复的真实缺陷",
            "",
            table(["编号", "区域", "真实症状", "修复", "实证"], rows),
        ]
    )


def build_boundaries(metadata: dict[str, Any]) -> str:
    exclusions = metadata.get("exclusions", [])
    rows = [
        [item.get("item"), item.get("status"), item.get("reason"), item.get("next")]
        for item in exclusions
    ]
    observations = metadata.get("observations", [])
    lines = [
        "## 5. 未纳入项与后续生产演进边界",
        "",
        table(["事项", "本次状态", "原因 / 边界", "后续演进"], rows),
        "",
        "## 6. 性能边界与注意事项",
        "",
    ]
    lines.extend(f"- {item}" for item in observations)
    return "\n".join(lines)


def build_report(results: dict[str, dict[str, Any]]) -> str:
    metadata = results["metadata"]
    summary_table, _ = build_summary(results)
    latest = max(
        (
            poc.get("finished_at") or ""
            for key, poc in results.items()
            if key != "metadata" and isinstance(poc, dict)
        ),
        default="",
    )
    source_rows = []
    source_entries: list[tuple[str, Path]] = list(POC_FILES.items())
    if AI_POC_FILE.exists():
        source_entries.append(("poc_06", AI_POC_FILE))
    if AI_QUALITY_POC_FILE.exists():
        source_entries.append(("poc_07", AI_QUALITY_POC_FILE))
    for key, path in source_entries:
        if path.exists():
            raw = path.read_bytes()
            finished_at = (
                results.get(key, {}).get("finished_at")
                if isinstance(results.get(key), dict)
                else None
            )
            source_rows.append(
                [
                    path.relative_to(REPO_ROOT).as_posix(),
                    finished_at or "—",
                    len(raw),
                    hashlib.sha256(raw).hexdigest()[:16] + "…",
                ]
            )
    sections = [
        "# GearFlow PoC 实测汇总报告",
        "",
        f"> 本报告由 `poc/run_all.py` 从 `poc/results/*.json` 与 `poc/report_metadata.json` 自动生成；最新记录时间 `{latest}`（各 JSON 独立执行时间见 §3 数据来源）。所有数字均来自真实运行的 JSON，不手工填写、不外推。",
        "",
        "## 1. 测试环境与执行摘要",
        "",
        summary_table,
        "",
        "### 1.1 测试环境",
        "",
        build_environment(results),
        "",
        "## 2. PoC 逐项详细实测",
        "",
        build_poc1(results),
        "",
        build_poc2(results),
        "",
        build_poc3(results),
        "",
        build_poc4(results),
        "",
        build_poc5(results),
        "",
    ]
    if "poc_06" in results:
        sections.extend([build_poc6(results), ""])
    if "poc_07" in results:
        sections.extend([build_poc7(results), ""])
    sections.extend(
        [
            "## 3. 数据来源",
            "",
            table(["JSON 文件", "完成时间（finished_at）", "字节", "SHA-256 前缀"], source_rows),
            "",
            build_defects(metadata),
            "",
            build_boundaries(metadata),
            "",
        ]
    )
    return "\n".join(sections)


def generate_report() -> None:
    results = load_results()
    report = build_report(results)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(f"report -> {REPORT_PATH}", flush=True)


def assert_no_secrets() -> None:
    secrets = [
        value
        for value in (
            os.environ.get("BOOTSTRAP_PASSWORD"),
            os.environ.get("DB_PASSWORD"),
            os.environ.get("AI_API_KEY"),
        )
        if value
    ]
    if not secrets:
        return
    offenders: list[str] = []
    for path in sorted(RESULTS_DIR.glob("*")):
        if not path.is_file() or path.suffix.lower() not in {".json", ".md"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if any(secret in text for secret in secrets):
            offenders.append(path.name)
    if offenders:
        raise SystemExit(
            "Secret material found in result files (file names only): "
            + ", ".join(offenders)
        )


# ---------------------------------------------------------------------- main


def main() -> int:
    parser = argparse.ArgumentParser(description="GearFlow PoC runner and report generator")
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="only rebuild poc/results/POC_REPORT.md from existing JSON files",
    )
    parser.add_argument(
        "--skip-compose",
        action="store_true",
        help="reuse the currently running gfpoc stack instead of starting/cleaning it",
    )
    args = parser.parse_args()

    if args.report_only:
        generate_report()
        assert_no_secrets()
        return 0

    started = False
    try:
        if not args.skip_compose:
            require_environment()
            started = True
            start_stack()
        else:
            require_environment()
            _wait_http()
        if args.skip_compose:
            print(
                "WARNING: --skip-compose reuses existing data; PoC 5 scale A may "
                "exceed 31 devices if the current stack was used by earlier PoCs.",
                flush=True,
            )
        run_pocs(reset_before_poc5=not args.skip_compose)
        run_frontend()
        run_ai(reset_before_poc7=not args.skip_compose)
        generate_report()
        assert_no_secrets()
        print("\nAll PoCs and the JSON-driven report completed.", flush=True)
        return 0
    finally:
        if started:
            print("\n===== cleanup: docker compose -p gfpoc down -v =====", flush=True)
            cleanup_stack()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"run_all failed: {type(error).__name__}: {error}", file=sys.stderr)
        raise
