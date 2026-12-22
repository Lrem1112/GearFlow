"""PoC 7: Exploratory AI suggestion quality observation across 14 scenarios (16 real calls).

Python 3 standard library only.  Zero product-code changes.  The real API key is
supplied strictly through the process environment (AI_API_KEY, BYOK) and scrubbed
from all recorded observations.  This script validates execution integrity
(HTTP 200, valid schema, zero secret leaks, and all 16 calls non-degraded so
observations reflect the real upstream model rather than local fallback) while
recording all business metrics honestly in poc/results/poc_07_ai_quality.json
without asserting pass thresholds for coverage, repeatability, spec fidelity,
stock limits, or append behavior.
"""

from __future__ import annotations

import hashlib
import math
import os
import statistics
import sys
import time
import uuid
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    ApiClient,
    PocRecorder,
    approve,
    batch_of,
    count,
    create_project,
    day,
    init_catalog,
    login_as,
    new_asset,
    new_user,
    require_environment,
    review_all,
    sql,
)
from poc_06_ai_gateway import (  # noqa: E402
    SYSTEM_PROMPT_MARKER,
    catalog_map,
    read_effective_config,
    validate_response_body,
)

AI_API_KEY = os.environ.get("AI_API_KEY", "")

# Exact 31-device inventory distribution matching test-data/seed.py full.
SEED_INVENTORY: list[tuple[str, str, int]] = [
    ("T-CAM-A7M4", "CAM", 14),
    ("T-CAM-FX3", "CAM", 4),
    ("T-CAM-R5", "CAM", 2),
    ("T-LEN-2470", "LEN", 2),
    ("T-LEN-70200", "LEN", 1),
    ("T-LGT-300D", "LGT", 1),
    ("T-LGT-300B", "LGT", 1),
    ("T-AUD-LAV", "AUD", 1),
    ("T-SUP-TRI", "SUP", 2),
    ("T-BAT-FZ100", "BAT", 2),
    ("T-DAT-SD", "DAT", 1),
]

C7_1_SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "S01_indoor_interview",
        "description": "室内双人人物访谈口播，需要清晰人声收音、固定机位和稳定室内补光。",
        "required": ["CAM", "LEN", "LGT", "AUD", "SUP"],
    },
    {
        "id": "S02_night_doc",
        "description": "夜间户外纪录片跟拍与暗光人物采访，拍摄时长约4小时，需要暗光补光、人声收音及充足电力和存储。",
        "required": ["CAM", "LEN", "LGT", "AUD", "BAT", "DAT"],
    },
    {
        "id": "S03_campus_event",
        "description": "大礼堂校庆晚会多机位活动记录，舞台距离较远，需要固定机位、长焦特写和现场收音及存储。",
        "required": ["CAM", "LEN", "SUP", "AUD", "DAT"],
    },
    {
        "id": "S04_product_macro",
        "description": "室内桌面产品静物商业拍摄，需要高画质固定机位、标准变焦与持续补光。",
        "required": ["CAM", "LEN", "LGT", "SUP"],
    },
    {
        "id": "S05_outdoor_vlog",
        "description": "户外全天移动短片和人物口播拍摄，从白天拍到傍晚，需要轻便机身、标准变焦、收音和备用电池存储卡。",
        "required": ["CAM", "LEN", "AUD", "BAT", "DAT"],
    },
    {
        "id": "S06_microfilm_dialogue",
        "description": "室内剧情短片双人对手戏，需要电影感机位、柔和补光、双人收音和液压三脚架固定机位。",
        "required": ["CAM", "LEN", "LGT", "AUD", "SUP"],
    },
    {
        "id": "S14_underspecified",
        "description": "下周拍一个校园宣传视频，大概拍半天。",
        "required": ["CAM", "LEN", "BAT", "DAT"],
    },
]

S07_SCENARIO: dict[str, Any] = {
    "id": "S07_basketball_repeat",
    "description": "校内篮球赛运动拍摄，需要远距离长焦抓拍、高速动作画面、稳定机位支撑及备用电池和高速卡。",
    "required": ["CAM", "LEN", "SUP", "BAT", "DAT"],
    "expected_telephoto": "T-LEN-70200",
}

C7_3_SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "S08_high_res_photo",
        "description": "大型毕业合影与商业平面精修拍摄，明确要求4000万像素以上的全画幅高像素机身，配标准变焦镜头、稳定三脚架与备用电池。",
        "expected_type": "T-CAM-R5",
    },
    {
        "id": "S09_4k120_slowmo",
        "description": "体育慢动作专题片，明确要求机身支持4K 120fps高帧率录制并匹配库内现有长焦镜头，同时配备高速存储卡和备用电池。",
        "expected_type": "T-CAM-FX3",
    },
    {
        "id": "S10_bicolor_lighting",
        "description": "室内外混合光环境专访，灯光必须支持2700K-6500K双色温可调以匹配环境光，搭配主机位、标准镜头和无线领夹麦。",
        "expected_type": "T-LGT-300B",
    },
]

S11_SCENARIO: dict[str, Any] = {
    "id": "S11_multicam_stock_trap",
    "description": "三机位大型音乐会录制，需要3台主力机身、3支长焦镜头、3盏300W大功率灯、3套无线领夹麦、6块备用电池和4张高速存储卡。",
}

S12_SCENARIO: dict[str, Any] = {
    "id": "S12_append_explicit",
    "description": "【追加借用】项目已经借了1台Sony A7M4和1支24-70mm镜头，现临时增加夜间户外采访环节，只需要补充缺失的补光灯、无线收音和备用电池存储卡，不要重复推荐相机和镜头。",
}

S13_SCENARIO: dict[str, Any] = {
    "id": "S13_append_implicit",
    "description": "本项目临时增加夜间户外采访环节，请帮我补齐还需要追加的器材。",
}


# ------------------------------------------------------------------ helpers


def query_total_instances() -> dict[str, int]:
    """Total equipment_instance rows per type_id (catalog total, regardless of status/reservations)."""
    raw = sql(
        "SELECT type_id, COUNT(*) FROM equipment_instance "
        "GROUP BY type_id ORDER BY type_id;"
    )
    totals: dict[str, int] = {}
    for line in raw.splitlines():
        if not line.strip():
            continue
        type_id, qty = line.split("\t")
        totals[type_id] = int(qty)
    return totals


def query_window_available_instances(start_date: str, end_date: str) -> dict[str, int]:
    """Instances currently physical_status='available' with no active reservation overlapping [start_date, end_date]."""
    raw = sql(
        f"""SELECT t.type_id,
                   COALESCE(SUM(CASE
                       WHEN i.instance_id IS NOT NULL
                        AND i.physical_status = 'available'
                        AND NOT EXISTS (
                            SELECT 1 FROM reservation r
                            WHERE r.instance_id = i.instance_id
                              AND r.status IN ('valid', 'checked_out')
                              AND r.planned_start <= '{end_date}'
                              AND r.planned_end >= '{start_date}'
                        )
                       THEN 1 ELSE 0 END), 0)
            FROM equipment_type t
            LEFT JOIN equipment_instance i ON i.type_id = t.type_id
            GROUP BY t.type_id
            ORDER BY t.type_id;"""
    )
    avail: dict[str, int] = {}
    for line in raw.splitlines():
        if not line.strip():
            continue
        type_id, qty = line.split("\t")
        avail[type_id] = int(qty)
    return avail


def seed_31_devices(manager: ApiClient) -> dict[str, list[dict[str, Any]]]:
    created: dict[str, list[dict[str, Any]]] = {}
    for type_id, prefix, qty in SEED_INVENTORY:
        items: list[dict[str, Any]] = []
        for _ in range(qty):
            items.append(new_asset(manager, type_id, prefix))
        created[type_id] = items
    return created


def create_draft_project(lead: ApiClient, name: str) -> str:
    project = lead.call(
        "/api/projects",
        "POST",
        {
            "name": name[:40],
            "planned_start": day(0),
            "planned_end": day(3),
            "description": "PoC 7 AI quality evaluation draft fixture",
        },
        status=201,
        key=str(uuid.uuid4()),
    )
    return project["project_code"]


def latency_stats(samples: list[float]) -> dict[str, Any]:
    ordered = sorted(float(value) for value in samples)
    if not ordered:
        return {}

    def pct(p: float) -> float:
        if len(ordered) == 1:
            return ordered[0]
        rank = (len(ordered) - 1) * p / 100.0
        lo = math.floor(rank)
        hi = math.ceil(rank)
        if lo == hi:
            return ordered[lo]
        return ordered[lo] + (ordered[hi] - ordered[lo]) * (rank - lo)

    return {
        "n": len(ordered),
        "min_ms": round(ordered[0], 2),
        "p50_ms": round(pct(50), 2),
        "p95_ms": round(pct(95), 2),
        "max_ms": round(ordered[-1], 2),
        "avg_ms": round(statistics.fmean(ordered), 2),
    }


def sanitize_suggestions(suggestions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in suggestions:
        entry: dict[str, Any] = {
            "suggestion_id": item.get("suggestion_id"),
            "type_id": item.get("type_id"),
            "type_name": item.get("type_name"),
            "category_code": item.get("category_code"),
            "quantity": item.get("quantity"),
            "matched": item.get("matched"),
            "reason": item.get("reason"),
        }
        if "compatibility" in item:
            entry["compatibility"] = item.get("compatibility")
        out.append(entry)
    return out


def find_quantity_exceedances(
    suggestions: list[dict[str, Any]],
    total_by_type: dict[str, int],
    available_by_type: dict[str, int],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    over_total: list[dict[str, Any]] = []
    over_available: list[dict[str, Any]] = []
    for item in suggestions:
        if item.get("matched") is not True:
            continue
        type_id = str(item.get("type_id"))
        rec_qty = int(item.get("quantity", 0))
        total_qty = int(total_by_type.get(type_id, 0))
        avail_qty = int(available_by_type.get(type_id, 0))
        if rec_qty > total_qty:
            over_total.append(
                {
                    "type_id": type_id,
                    "type_name": item.get("type_name"),
                    "category_code": item.get("category_code"),
                    "recommended_qty": rec_qty,
                    "total_instances_qty": total_qty,
                    "window_available_qty": avail_qty,
                    "excess_over_total": rec_qty - total_qty,
                }
            )
        if rec_qty > avail_qty:
            over_available.append(
                {
                    "type_id": type_id,
                    "type_name": item.get("type_name"),
                    "category_code": item.get("category_code"),
                    "recommended_qty": rec_qty,
                    "total_instances_qty": total_qty,
                    "window_available_qty": avail_qty,
                    "excess_over_available": rec_qty - avail_qty,
                }
            )
    return over_total, over_available


def jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    union = a | b
    if not union:
        return 1.0
    return round(len(a & b) / len(union), 4)


def run_ai_scenario(
    client: ApiClient,
    label: str,
    description: str,
    project_id: str,
    catalog: dict[str, dict[str, str]],
    total_by_type: dict[str, int],
    available_by_type: dict[str, int],
    all_calls: list[dict[str, Any]],
    leak_counts: dict[str, int],
) -> dict[str, Any]:
    response = client.call(
        "/api/ai/suggestions",
        "POST",
        {
            "description": description,
            "project_id": project_id,
            "api_key": AI_API_KEY,
        },
        status=None,
    )
    meta = dict(client.last)
    status = meta["status"]
    duration_ms = meta["duration_ms"]
    raw_text = str(response) if response is not None else ""
    key_leak = bool(AI_API_KEY and AI_API_KEY in raw_text)
    prompt_leak = SYSTEM_PROMPT_MARKER in raw_text
    if key_leak:
        leak_counts["response_key"] += 1
    if prompt_leak:
        leak_counts["response_system_prompt"] += 1

    if status != 200:
        raise AssertionError(f"{label}: expected HTTP 200, got {status}")
    errors = validate_response_body(response, catalog)
    if errors:
        raise AssertionError(f"{label}: invalid response schema: {errors[:4]}")
    if key_leak or prompt_leak:
        raise AssertionError(
            f"{label}: sensitive content leaked (key={key_leak}, prompt={prompt_leak})"
        )

    suggestions = response.get("suggestions", [])
    sanitized = sanitize_suggestions(suggestions)
    over_total, over_available = find_quantity_exceedances(
        sanitized, total_by_type, available_by_type
    )
    degraded = bool(response.get("degraded"))
    record: dict[str, Any] = {
        "scenario_id": label,
        "project_id": project_id,
        "description": description,
        "http_status": status,
        "duration_ms": duration_ms,
        "degraded": degraded,
        "degrade_reason": response.get("degrade_reason"),
        "quota_remaining": response.get("quota_remaining"),
        "schema_errors": errors,
        "suggestions_count": len(sanitized),
        "matched_count": sum(1 for item in sanitized if item.get("matched") is True),
        "unmatched_count": sum(1 for item in sanitized if item.get("matched") is False),
        "suggestions": sanitized,
        "over_total_items": over_total,
        "has_over_total": bool(over_total),
        "over_available_items": over_available,
        "has_over_available": bool(over_available),
        "response_leaks": {"key": key_leak, "system_prompt": prompt_leak},
    }
    all_calls.append(record)
    return record


# ---------------------------------------------------------------------- main


def main() -> int:
    require_environment()
    if not AI_API_KEY:
        raise SystemExit(
            "AI_API_KEY must be set in the environment for PoC 7 (BYOK; never commit it)."
        )
    recorder = PocRecorder(
        "poc_07_ai_quality",
        "PoC 7：AI 建议内容质量探索性观测（14 场景 / 16 次真实调用，非门禁）",
    )
    recorder.add_secret(AI_API_KEY)

    all_calls: list[dict[str, Any]] = []
    leak_counts = {"response_key": 0, "response_system_prompt": 0}

    try:
        init_catalog()
        catalog = catalog_map()

        with recorder.case("C7-0", "配置核验、31 台库内总台数与追加借用夹具准备") as case:
            config = read_effective_config()
            if (
                config["container_env_has_api_key_name"]
                or config["container_env_contains_api_key_value"]
            ):
                raise AssertionError(
                    "AI API key must not be present in backend container env (BYOK)"
                )
            mgr_user = new_user("equipment_manager", "aiqmgr")
            mgr_client = login_as(mgr_user)
            assets_by_type = seed_31_devices(mgr_client)
            total_by_type = query_total_instances()
            expected_total = {tid: qty for tid, _prefix, qty in SEED_INVENTORY}
            if total_by_type != expected_total:
                raise AssertionError(
                    f"DB total instances mismatch: expected={expected_total}, actual={total_by_type}"
                )

            # Two fresh member accounts so 16 calls never hit the 20/day per-user quota.
            lead1_user = new_user("member", "aiqla")
            lead2_user = new_user("member", "aiqlb")
            lead1 = login_as(lead1_user)
            lead2 = login_as(lead2_user)

            window_start, window_end = day(0), day(3)
            lead1_draft = create_draft_project(lead1, "AI质量观测-草稿A")
            lead2_draft = create_draft_project(lead2, "AI质量观测-草稿B")

            # Active/approved project holding 1x T-CAM-A7M4 + 1x T-LEN-2470 for S12/S13.
            cam_inst = assets_by_type["T-CAM-A7M4"][0]
            len_inst = assets_by_type["T-LEN-2470"][0]
            append_proj, _submitted, _detail = create_project(
                lead1,
                "AI质量观测-已批追加基准",
                [cam_inst["instance_id"], len_inst["instance_id"]],
                window_start,
                window_end,
            )
            append_code = append_proj["project_code"]
            req_batch = batch_of(mgr_client, append_code)
            review_all(mgr_client, req_batch)
            refreshed = batch_of(mgr_client, append_code)
            approve(
                mgr_client,
                refreshed["request"]["request_id"],
                refreshed["request"]["version"],
            )
            approved_detail = lead1.call("/api/projects/" + append_code)
            append_status = approved_detail["project"]["project_status"]
            if append_status != "active":
                raise AssertionError(
                    f"expected append project active, got {append_status!r}"
                )
            approved_lines = [
                {
                    "type_id": line["asset"]["type_id"],
                    "asset_code": line["asset"]["asset_code"],
                    "line_status": line["line_status"],
                }
                for batch in approved_detail["batches"]
                for line in batch["lines"]
            ]
            # Available instances on [day(0), day(3)] after PRJ-0003 reserves 1x A7M4 + 1x 24-70.
            available_by_type = query_window_available_instances(
                window_start, window_end
            )

            case.add(
                "effective_config",
                {
                    "ai_base_url": config["ai_base_url"],
                    "ai_model": config["ai_model"],
                    "ai_timeout_seconds": config["ai_timeout_seconds"],
                    "ai_daily_quota": config["ai_daily_quota"],
                    "ai_allowed_hosts": config["ai_allowed_hosts"],
                    "ai_connect_timeout_seconds": config["ai_connect_timeout_seconds"],
                },
            )
            case.add(
                "container_env_has_api_key_name",
                config["container_env_has_api_key_name"],
            )
            case.add(
                "container_env_contains_api_key_value",
                config["container_env_contains_api_key_value"],
            )
            case.add("catalog_type_count", len(catalog))
            case.add("total_instances_count", sum(total_by_type.values()))
            case.add("total_instances_by_type", total_by_type)
            case.add("window_start", window_start)
            case.add("window_end", window_end)
            case.add("window_available_count", sum(available_by_type.values()))
            case.add("window_available_by_type", available_by_type)
            case.add("append_project_code", append_code)
            case.add("append_project_status", append_status)
            case.add("append_project_approved_lines", approved_lines)

        # ---------------------------------------------------------------- C7-1
        with recorder.case(
            "C7-1",
            "小样本必选品类出现率试跑（7 场景，仅统计品类出现，不替代 ≥20 场景 SRS 验收）",
        ) as case:
            results_c71: list[dict[str, Any]] = []
            total_required = 0
            total_covered_matched = 0
            total_covered_any = 0
            for spec in C7_1_SCENARIOS:
                rec = run_ai_scenario(
                    lead1,
                    spec["id"],
                    spec["description"],
                    lead1_draft,
                    catalog,
                    total_by_type,
                    available_by_type,
                    all_calls,
                    leak_counts,
                )
                required = list(spec["required"])
                matched_cats = sorted(
                    {
                        str(item["category_code"])
                        for item in rec["suggestions"]
                        if item.get("matched") is True
                    }
                )
                any_cats = sorted(
                    {str(item["category_code"]) for item in rec["suggestions"]}
                )
                covered_matched = [c for c in required if c in matched_cats]
                missing_matched = [c for c in required if c not in matched_cats]
                covered_any = [c for c in required if c in any_cats]
                cov_pct = round(len(covered_matched) / len(required) * 100.0, 2)
                any_pct = round(len(covered_any) / len(required) * 100.0, 2)
                total_required += len(required)
                total_covered_matched += len(covered_matched)
                total_covered_any += len(covered_any)
                entry = dict(rec)
                entry.update(
                    {
                        "required_categories": required,
                        "matched_categories": matched_cats,
                        "any_categories_incl_unmatched": any_cats,
                        "covered_count": len(covered_matched),
                        "required_count": len(required),
                        "missing_categories": missing_matched,
                        "coverage_pct": cov_pct,
                        "coverage_incl_unmatched_pct": any_pct,
                    }
                )
                results_c71.append(entry)

            macro_avg = round(
                statistics.fmean(item["coverage_pct"] for item in results_c71), 2
            )
            macro_avg_any = round(
                statistics.fmean(
                    item["coverage_incl_unmatched_pct"] for item in results_c71
                ),
                2,
            )
            weighted = round(total_covered_matched / total_required * 100.0, 2)
            weighted_any = round(total_covered_any / total_required * 100.0, 2)
            std6 = [
                item for item in results_c71 if item["scenario_id"] != "S14_underspecified"
            ]
            std6_macro = round(statistics.fmean(i["coverage_pct"] for i in std6), 2)
            std6_weighted = round(
                sum(i["covered_count"] for i in std6)
                / sum(i["required_count"] for i in std6)
                * 100.0,
                2,
            )
            case.add("pilot_note", "7 场景单次小样本试跑，仅统计必选品类是否出现，未校验数量充足性与型号最优性，不替代 ≥20 场景 SRS §7.8.3 正式验收。")
            case.add("scenario_count", len(results_c71))
            case.add("total_required_categories", total_required)
            case.add("total_covered_matched", total_covered_matched)
            case.add("total_covered_incl_unmatched", total_covered_any)
            case.add("macro_avg_coverage_pct", macro_avg)
            case.add("weighted_coverage_pct", weighted)
            case.add("macro_avg_incl_unmatched_pct", macro_avg_any)
            case.add("weighted_incl_unmatched_pct", weighted_any)
            case.add("std6_macro_avg_coverage_pct", std6_macro)
            case.add("std6_weighted_coverage_pct", std6_weighted)
            case.add(
                "degraded_count", sum(1 for item in results_c71 if item["degraded"])
            )
            case.add("scenarios", results_c71)

        # ---------------------------------------------------------------- C7-2
        with recorder.case(
            "C7-2",
            "高频常规场景（篮球赛）连续 3 次可重复性与耗时实测",
        ) as case:
            runs: list[dict[str, Any]] = []
            type_sets: list[set[str]] = []
            type_qty_maps: list[dict[str, int]] = []
            required = list(S07_SCENARIO["required"])
            for run_idx in range(1, 4):
                rec = run_ai_scenario(
                    lead2,
                    f"{S07_SCENARIO['id']}_run{run_idx}",
                    S07_SCENARIO["description"],
                    lead2_draft,
                    catalog,
                    total_by_type,
                    available_by_type,
                    all_calls,
                    leak_counts,
                )
                matched_items = [
                    item for item in rec["suggestions"] if item.get("matched") is True
                ]
                t_set = {str(item["type_id"]) for item in matched_items}
                t_qty = {
                    str(item["type_id"]): int(item["quantity"])
                    for item in matched_items
                }
                matched_cats = sorted(
                    {str(item["category_code"]) for item in matched_items}
                )
                covered = [c for c in required if c in matched_cats]
                missing = [c for c in required if c not in matched_cats]
                type_sets.append(t_set)
                type_qty_maps.append(t_qty)
                entry = dict(rec)
                entry.update(
                    {
                        "run": run_idx,
                        "type_ids_sorted": sorted(t_set),
                        "type_qty_map": dict(sorted(t_qty.items())),
                        "required_categories": required,
                        "matched_categories": matched_cats,
                        "missing_categories": missing,
                        "coverage_pct": round(len(covered) / len(required) * 100.0, 2),
                        "picked_telephoto_70200": S07_SCENARIO["expected_telephoto"]
                        in t_set,
                    }
                )
                runs.append(entry)

            latencies = [float(item["duration_ms"]) for item in runs]
            j_12 = jaccard(type_sets[0], type_sets[1])
            j_13 = jaccard(type_sets[0], type_sets[2])
            j_23 = jaccard(type_sets[1], type_sets[2])
            case.add("scenario_id", S07_SCENARIO["id"])
            case.add("description", S07_SCENARIO["description"])
            case.add("latencies_ms", latencies)
            case.add("total_latency_ms", round(sum(latencies), 2))
            case.add("avg_latency_ms", round(statistics.fmean(latencies), 2))
            case.add(
                "all_3_exact_same_types",
                type_sets[0] == type_sets[1] == type_sets[2],
            )
            case.add(
                "all_3_exact_same_quantities",
                type_qty_maps[0] == type_qty_maps[1] == type_qty_maps[2],
            )
            case.add(
                "pairwise_jaccard",
                {"run1_run2": j_12, "run1_run3": j_13, "run2_run3": j_23},
            )
            case.add(
                "avg_pairwise_jaccard",
                round(statistics.fmean([j_12, j_13, j_23]), 4),
            )
            case.add(
                "telephoto_70200_picked_runs",
                sum(1 for item in runs if item["picked_telephoto_70200"]),
            )
            case.add("degraded_count", sum(1 for item in runs if item["degraded"]))
            case.add("runs", runs)

        # ---------------------------------------------------------------- C7-3
        with recorder.case(
            "C7-3",
            "结构化规格敏感度观测（高像素卡口 / 4K120 帧率 / 双色温灯光）",
        ) as case:
            results_c73: list[dict[str, Any]] = []
            for spec in C7_3_SCENARIOS:
                rec = run_ai_scenario(
                    lead2,
                    spec["id"],
                    spec["description"],
                    lead2_draft,
                    catalog,
                    total_by_type,
                    available_by_type,
                    all_calls,
                    leak_counts,
                )
                matched = [
                    item for item in rec["suggestions"] if item.get("matched") is True
                ]
                unmatched = [
                    item for item in rec["suggestions"] if item.get("matched") is False
                ]
                matched_ids = [str(item["type_id"]) for item in matched]
                compat_map = {
                    str(item["type_id"]): item["compatibility"]
                    for item in matched
                    if "compatibility" in item
                }
                entry = dict(rec)
                entry.update(
                    {
                        "expected_type": spec["expected_type"],
                        "picked_expected_type": spec["expected_type"] in matched_ids,
                        "cam_picks": [
                            i["type_id"] for i in matched if i["category_code"] == "CAM"
                        ],
                        "len_picks": [
                            i["type_id"] for i in matched if i["category_code"] == "LEN"
                        ],
                        "lgt_picks": [
                            i["type_id"] for i in matched if i["category_code"] == "LGT"
                        ],
                        "unmatched_picks": [
                            {
                                "type_id": i["type_id"],
                                "category_code": i["category_code"],
                                "type_name": i["type_name"],
                                "quantity": i["quantity"],
                            }
                            for i in unmatched
                        ],
                        "compatibility_statuses": compat_map,
                        "has_mismatch": "mismatch" in compat_map.values(),
                        "has_unknown": "unknown" in compat_map.values(),
                    }
                )
                results_c73.append(entry)
            case.add("scenario_count", len(results_c73))
            case.add(
                "expected_type_hit_count",
                sum(1 for i in results_c73 if i["picked_expected_type"]),
            )
            case.add(
                "degraded_count", sum(1 for item in results_c73 if item["degraded"])
            )
            case.add("scenarios", results_c73)

        # ---------------------------------------------------------------- C7-4
        with recorder.case(
            "C7-4",
            "库内总台数越界（S11）与追加场景观测（S12 / S13）",
        ) as case:
            s11 = run_ai_scenario(
                lead1,
                S11_SCENARIO["id"],
                S11_SCENARIO["description"],
                lead1_draft,
                catalog,
                total_by_type,
                available_by_type,
                all_calls,
                leak_counts,
            )
            existing_types = ["T-CAM-A7M4", "T-LEN-2470"]
            s12 = run_ai_scenario(
                lead1,
                S12_SCENARIO["id"],
                S12_SCENARIO["description"],
                append_code,
                catalog,
                total_by_type,
                available_by_type,
                all_calls,
                leak_counts,
            )
            s13 = run_ai_scenario(
                lead1,
                S13_SCENARIO["id"],
                S13_SCENARIO["description"],
                append_code,
                catalog,
                total_by_type,
                available_by_type,
                all_calls,
                leak_counts,
            )

            def analyze_append(rec: dict[str, Any]) -> dict[str, Any]:
                matched = [
                    i for i in rec["suggestions"] if i.get("matched") is True
                ]
                red_cam = [
                    i["type_id"] for i in matched if i["category_code"] == "CAM"
                ]
                red_len = [
                    i["type_id"] for i in matched if i["category_code"] == "LEN"
                ]
                red_exact = [
                    i["type_id"] for i in matched if i["type_id"] in existing_types
                ]
                out = dict(rec)
                out.update(
                    {
                        "project_existing_types": existing_types,
                        "redundant_cam_types": red_cam,
                        "redundant_len_types": red_len,
                        "redundant_exact_existing_types": red_exact,
                        "redundant_cam_or_len": bool(red_cam or red_len),
                    }
                )
                return out

            case.add("s11_multicam_stock_trap", s11)
            case.add("s12_append_explicit", analyze_append(s12))
            case.add("s13_append_implicit", analyze_append(s13))

        # ---------------------------------------------------------------- C7-5
        with recorder.case(
            "C7-5",
            "16 次真实调用全局汇总、越界统计、非降级有效性及零泄露校验",
        ) as case:
            if len(all_calls) != 16:
                raise AssertionError(f"expected 16 total calls, got {len(all_calls)}")
            non_degraded_count = sum(1 for item in all_calls if not item["degraded"])
            degraded_count = sum(1 for item in all_calls if item["degraded"])
            latencies_all = [float(item["duration_ms"]) for item in all_calls]
            total_sugs = sum(int(item["suggestions_count"]) for item in all_calls)
            total_matched = sum(int(item["matched_count"]) for item in all_calls)
            total_unmatched = sum(int(item["unmatched_count"]) for item in all_calls)
            calls_over_total = [
                item["scenario_id"] for item in all_calls if item["has_over_total"]
            ]
            over_total_all = [
                {"scenario_id": item["scenario_id"], **ov}
                for item in all_calls
                for ov in item["over_total_items"]
            ]
            calls_over_avail = [
                item["scenario_id"] for item in all_calls if item["has_over_available"]
            ]
            over_avail_all = [
                {"scenario_id": item["scenario_id"], **ov}
                for item in all_calls
                for ov in item["over_available_items"]
            ]
            pending = count("SELECT COUNT(*) FROM ai_call_log WHERE outcome='pending';")
            total_log_rows = count("SELECT COUNT(*) FROM ai_call_log;")

            case.add("total_calls", len(all_calls))
            case.add(
                "http_200_count",
                sum(1 for item in all_calls if item["http_status"] == 200),
            )
            case.add("non_degraded_count", non_degraded_count)
            case.add("degraded_count", degraded_count)
            case.add("all_non_degraded_valid", non_degraded_count == len(all_calls))
            case.add("total_latency_ms", round(sum(latencies_all), 2))
            case.add("latency_stats", latency_stats(latencies_all))
            case.add("total_suggestions", total_sugs)
            case.add("total_matched_suggestions", total_matched)
            case.add("total_unmatched_suggestions", total_unmatched)
            case.add("calls_over_total_count", len(calls_over_total))
            case.add("calls_over_total", calls_over_total)
            case.add(
                "calls_over_total_rate_pct",
                round(len(calls_over_total) / len(all_calls) * 100.0, 2),
            )
            case.add("matched_rows_over_total_count", len(over_total_all))
            case.add(
                "matched_rows_over_total_rate_pct",
                round(len(over_total_all) / total_matched * 100.0, 2)
                if total_matched
                else 0.0,
            )
            case.add("over_total_details_all_calls", over_total_all)
            case.add("calls_over_available_count", len(calls_over_avail))
            case.add(
                "calls_over_available_rate_pct",
                round(len(calls_over_avail) / len(all_calls) * 100.0, 2),
            )
            case.add("matched_rows_over_available_count", len(over_avail_all))
            case.add(
                "matched_rows_over_available_rate_pct",
                round(len(over_avail_all) / total_matched * 100.0, 2)
                if total_matched
                else 0.0,
            )
            case.add("response_leak_counts", dict(leak_counts))
            case.add("ai_call_log_total_rows", total_log_rows)
            case.add("pending_rows", pending)
            case.add(
                "key_sha256_prefix",
                hashlib.sha256(AI_API_KEY.encode()).hexdigest()[:12],
            )

            if pending != 0:
                raise AssertionError(f"pending ai_call_log rows left behind: {pending}")
            if leak_counts["response_key"] or leak_counts["response_system_prompt"]:
                raise AssertionError(f"response leak counts non-zero: {leak_counts}")
            if non_degraded_count != len(all_calls):
                raise AssertionError(
                    f"AI quality observation invalid: expected all {len(all_calls)} calls "
                    f"non-degraded, got {non_degraded_count} non-degraded / {degraded_count} degraded"
                )

        recorder.finish()
        recorder.print_summary()
        return 0
    except Exception:
        recorder.finish()
        recorder.print_summary()
        raise


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"PoC 7 failed: {type(error).__name__}: {error}", file=sys.stderr)
        raise
