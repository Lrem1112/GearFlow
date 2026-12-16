"""PoC 3: handover/evidence decoupling, abnormal inspection gates and file auth."""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    PocRecorder,
    approve,
    batch_of,
    checkout,
    count,
    create_project,
    day,
    db_asset,
    db_line,
    db_reservation,
    declare_return,
    evidence_file_count,
    init_catalog,
    inspect_intact,
    inspect_line,
    login_as,
    new_asset,
    new_user,
    oversize_png_bytes,
    png_bytes,
    receive,
    require_environment,
    review_all,
    scalar,
    sha256_hex,
    sql,
    text_png_bytes,
    truncated_png_bytes,
)


def checked_out_project(manager, lead, type_id: str, name: str):
    asset = new_asset(manager, type_id, "CAM")
    project, _, _ = create_project(
        lead, name, [asset["instance_id"]], day(0), day(3)
    )
    batch = batch_of(lead, project["project_code"])
    review_all(manager, batch)
    batch = batch_of(lead, project["project_code"])
    approve(manager, batch["request"]["request_id"], int(batch["request"]["version"]))
    line_id = batch["lines"][0]["line_id"]
    checkout(manager, [line_id])
    return asset, project, line_id


def awaiting_inspection_project(manager, lead, type_id: str, name: str):
    asset, project, line_id = checked_out_project(manager, lead, type_id, name)
    declare_return(lead, project["project_code"], [line_id])
    receive(manager, [line_id])
    return asset, project, line_id


def assert_awaiting(asset_id: str, line_id: str, label: str) -> dict:
    asset_state = db_asset(asset_id)
    line_state = db_line(line_id)
    reservation = db_reservation(line_id)
    if asset_state["physical_status"] != "awaiting_inspection":
        raise AssertionError(f"{label}: asset is {asset_state}")
    if line_state["line_status"] != "awaiting_inspection":
        raise AssertionError(f"{label}: line is {line_state}")
    if not reservation or reservation["status"] != "checked_out":
        raise AssertionError(f"{label}: reservation is {reservation}")
    return {
        "asset_physical_status": asset_state["physical_status"],
        "line_status": line_state["line_status"],
        "reservation_status": reservation["status"],
    }


def main() -> int:
    require_environment()
    recorder = PocRecorder(
        "poc_03_handover_evidence",
        "PoC 3：交接与证据解耦",
    )
    suffix = uuid.uuid4().hex[:6]
    try:
        init_catalog()
        manager_user = new_user("equipment_manager", "mg3")
        lead_user = new_user("member", "ld3")
        manager = login_as(manager_user, label="manager")
        lead = login_as(lead_user, label="lead")
        type_id = scalar("SELECT type_id FROM equipment_type WHERE type_id='T-CAM-A7M4'")

        # ------------------------------------------------------------- C3-1
        with recorder.case(
            "C3-1",
            "接收实物后图片上传失败不回滚接收事实",
        ) as case:
            asset, project, line_id = awaiting_inspection_project(
                manager, lead, type_id, f"P3-{suffix}-C1"
            )
            baseline_evidence = count("SELECT COUNT(*) FROM asset_evidence;")
            baseline_files = evidence_file_count()
            state_before = assert_awaiting(
                asset["instance_id"], line_id, "before failed uploads"
            )
            failures = []
            attempts = [
                (
                    "text_disguised_png",
                    "damage_closeup",
                    text_png_bytes(),
                    "fake.png",
                    "image/png",
                    400,
                ),
                (
                    "truncated_png",
                    "damage_closeup",
                    truncated_png_bytes(),
                    "truncated.png",
                    "image/png",
                    400,
                ),
                (
                    "oversize_5_2mb",
                    "damage_closeup",
                    oversize_png_bytes(),
                    "oversize.png",
                    "image/png",
                    413,
                ),
            ]
            for name, purpose, payload, filename, content_type, expected in attempts:
                body = manager.upload(
                    purpose,
                    payload,
                    filename,
                    content_type,
                    expected,
                )
                evidence_after = count("SELECT COUNT(*) FROM asset_evidence;")
                files_after = evidence_file_count()
                state_after = assert_awaiting(
                    asset["instance_id"], line_id, name
                )
                inspections = count(
                    f"SELECT COUNT(*) FROM inspection_record WHERE line_id='{line_id}';"
                )
                if evidence_after != baseline_evidence:
                    raise AssertionError(
                        f"{name}: evidence rows changed {baseline_evidence}->{evidence_after}"
                    )
                if files_after != baseline_files:
                    raise AssertionError(
                        f"{name}: private files changed {baseline_files}->{files_after}"
                    )
                if inspections != 0:
                    raise AssertionError(f"{name}: inspection rows={inspections}")
                failures.append(
                    {
                        "case": name,
                        "http_status": manager.last["status"],
                        "error_code": (body or {}).get("code"),
                        "duration_ms": manager.last["duration_ms"],
                        "evidence_rows": evidence_after,
                        "private_files": files_after,
                        "state": state_after,
                        "inspection_rows": inspections,
                    }
                )
            case.add(
                "baseline",
                {
                    "asset_evidence_rows": baseline_evidence,
                    "private_evidence_files": baseline_files,
                    "state": state_before,
                },
            )
            case.add("failed_uploads", failures)
            case.add(
                "final",
                {
                    "asset_evidence_rows": count("SELECT COUNT(*) FROM asset_evidence;"),
                    "private_evidence_files": evidence_file_count(),
                    "state": assert_awaiting(
                        asset["instance_id"], line_id, "after failed uploads"
                    ),
                },
            )

        # ------------------------------------------------------------- C3-2
        with recorder.case(
            "C3-2",
            "应急换机两阶段解耦不回滚",
        ) as case:
            # A. Truly empty checkout proof: phase 1 commits, phase 2 fails.  A
            # changed body under the same key is intentionally rejected by the
            # idempotency fingerprint; a new key completes the swap.
            faulty_a, project_a, faulty_line_a = checked_out_project(
                manager, lead, type_id, f"P3-{suffix}-C2A"
            )
            spare_a = new_asset(manager, type_id, "CAM")
            key_a = str(uuid.uuid4())
            empty_body = {
                "faulty_line_id": faulty_line_a,
                "spare_instance_id": spare_a["instance_id"],
                "fault_reason": "PoC empty checkout proof",
                "lead_confirmed": True,
                "checkout_proof": {
                    "evidence_ids": [],
                    "location_description": None,
                },
            }
            empty_failure = manager.call(
                "/api/handovers/emergency-swap",
                "POST",
                empty_body,
                status=422,
                key=key_a,
            )
            if empty_failure.get("code") != "GATE_EVIDENCE_REQUIRED":
                raise AssertionError(f"empty proof code: {empty_failure}")
            state_a = assert_awaiting(
                faulty_a["instance_id"], faulty_line_a, "empty proof phase 1"
            )
            receive_a = count(
                f"""SELECT COUNT(*) FROM handover_record
                    WHERE line_id='{faulty_line_a}' AND kind='receive';"""
            )
            if receive_a != 1:
                raise AssertionError(f"empty proof receive records={receive_a}")
            same_key_again = manager.call(
                "/api/handovers/emergency-swap",
                "POST",
                empty_body,
                status=422,
                key=key_a,
            )
            if same_key_again.get("code") != "GATE_EVIDENCE_REQUIRED":
                raise AssertionError(f"same-key empty proof retry: {same_key_again}")
            if count(
                f"""SELECT COUNT(*) FROM handover_record
                    WHERE line_id='{faulty_line_a}' AND kind='receive';"""
            ) != 1:
                raise AssertionError("same-key retry duplicated the receive record")
            valid_evidence_a = manager.upload(
                "handover_general", png_bytes(20, 20), "swap-a.png", "image/png", 201
            )["evidence_id"]
            changed_body = dict(
                empty_body,
                checkout_proof={
                    "evidence_ids": [valid_evidence_a],
                    "location_description": "PoC spare checkout",
                },
            )
            changed_same_key = manager.call(
                "/api/handovers/emergency-swap",
                "POST",
                changed_body,
                status=409,
                key=key_a,
            )
            if changed_same_key.get("code") != "IDEMPOTENCY_CONFLICT":
                raise AssertionError(
                    f"same-key changed body should conflict: {changed_same_key}"
                )
            new_key_a = str(uuid.uuid4())
            swap_a = manager.call(
                "/api/handovers/emergency-swap",
                "POST",
                changed_body,
                status=200,
                key=new_key_a,
            )
            receive_a_after = count(
                f"""SELECT COUNT(*) FROM handover_record
                    WHERE line_id='{faulty_line_a}' AND kind='receive';"""
            )
            swaps_a = count(
                f"SELECT COUNT(*) FROM emergency_swap WHERE faulty_line_id='{faulty_line_a}';"
            )
            if receive_a_after != 1 or swaps_a != 1:
                raise AssertionError(
                    f"empty proof recovery receive={receive_a_after} swaps={swaps_a}"
                )

            # B. Expired checkout proof: the exact same body/key succeeds after
            # refreshing the evidence row, so the same-key retry is genuinely tested.
            faulty_b, project_b, faulty_line_b = checked_out_project(
                manager, lead, type_id, f"P3-{suffix}-C2B"
            )
            spare_b = new_asset(manager, type_id, "CAM")
            expired_evidence = manager.upload(
                "handover_general", png_bytes(20, 20), "swap-b.png", "image/png", 201
            )["evidence_id"]
            sql(
                f"""UPDATE asset_evidence SET uploaded_at=NOW(3)-INTERVAL 25 HOUR
                    WHERE evidence_id='{expired_evidence}';"""
            )
            key_b = str(uuid.uuid4())
            expired_body = {
                "faulty_line_id": faulty_line_b,
                "spare_instance_id": spare_b["instance_id"],
                "fault_reason": "PoC expired checkout proof",
                "lead_confirmed": True,
                "checkout_proof": {
                    "evidence_ids": [expired_evidence],
                    "location_description": None,
                },
            }
            expired_failure = manager.call(
                "/api/handovers/emergency-swap",
                "POST",
                expired_body,
                status=422,
                key=key_b,
            )
            if expired_failure.get("code") != "GATE_EVIDENCE_REQUIRED":
                raise AssertionError(f"expired proof code: {expired_failure}")
            state_b = assert_awaiting(
                faulty_b["instance_id"], faulty_line_b, "expired proof phase 1"
            )
            receive_b = count(
                f"""SELECT COUNT(*) FROM handover_record
                    WHERE line_id='{faulty_line_b}' AND kind='receive';"""
            )
            if receive_b != 1:
                raise AssertionError(f"expired proof receive records={receive_b}")
            sql(
                f"""UPDATE asset_evidence SET uploaded_at=NOW(3)
                    WHERE evidence_id='{expired_evidence}';"""
            )
            swap_b = manager.call(
                "/api/handovers/emergency-swap",
                "POST",
                expired_body,
                status=200,
                key=key_b,
            )
            receive_b_after = count(
                f"""SELECT COUNT(*) FROM handover_record
                    WHERE line_id='{faulty_line_b}' AND kind='receive';"""
            )
            swaps_b = count(
                f"SELECT COUNT(*) FROM emergency_swap WHERE faulty_line_id='{faulty_line_b}';"
            )
            if receive_b_after != 1 or swaps_b != 1:
                raise AssertionError(
                    f"expired proof retry receive={receive_b_after} swaps={swaps_b}"
                )

            # C. Spare schedule conflict: phase 1 commits, release the competing
            # reservation, then the exact same body/key completes the swap.
            faulty_c, project_c, faulty_line_c = checked_out_project(
                manager, lead, type_id, f"P3-{suffix}-C2C"
            )
            spare_c = new_asset(manager, type_id, "CAM")
            competing_project, _, _ = create_project(
                lead,
                f"P3-{suffix}-C2C-block",
                [spare_c["instance_id"]],
                day(0),
                day(3),
            )
            competing_batch = batch_of(lead, competing_project["project_code"])
            review_all(manager, competing_batch)
            competing_batch = batch_of(lead, competing_project["project_code"])
            approve(
                manager,
                competing_batch["request"]["request_id"],
                int(competing_batch["request"]["version"]),
            )
            competing_line = competing_batch["lines"][0]["line_id"]
            proof_c = manager.upload(
                "handover_general", png_bytes(20, 20), "swap-c.png", "image/png", 201
            )["evidence_id"]
            key_c = str(uuid.uuid4())
            conflict_body = {
                "faulty_line_id": faulty_line_c,
                "spare_instance_id": spare_c["instance_id"],
                "fault_reason": "PoC spare schedule conflict",
                "lead_confirmed": True,
                "checkout_proof": {
                    "evidence_ids": [proof_c],
                    "location_description": "PoC spare checkout",
                },
            }
            conflict_failure = manager.call(
                "/api/handovers/emergency-swap",
                "POST",
                conflict_body,
                status=409,
                key=key_c,
            )
            if conflict_failure.get("code") != "GATE_CONFLICT":
                raise AssertionError(f"conflict code: {conflict_failure}")
            state_c = assert_awaiting(
                faulty_c["instance_id"], faulty_line_c, "conflict phase 1"
            )
            receive_c = count(
                f"""SELECT COUNT(*) FROM handover_record
                    WHERE line_id='{faulty_line_c}' AND kind='receive';"""
            )
            if receive_c != 1:
                raise AssertionError(f"conflict receive records={receive_c}")
            manager.call(
                f"/api/lines/{competing_line}/cancel",
                "POST",
                {"expected_revision": competing_batch["lines"][0]["revision"]},
                status=204,
                key=str(uuid.uuid4()),
            )
            swap_c = manager.call(
                "/api/handovers/emergency-swap",
                "POST",
                conflict_body,
                status=200,
                key=key_c,
            )
            receive_c_after = count(
                f"""SELECT COUNT(*) FROM handover_record
                    WHERE line_id='{faulty_line_c}' AND kind='receive';"""
            )
            swaps_c = count(
                f"SELECT COUNT(*) FROM emergency_swap WHERE faulty_line_id='{faulty_line_c}';"
            )
            if receive_c_after != 1 or swaps_c != 1:
                raise AssertionError(
                    f"conflict retry receive={receive_c_after} swaps={swaps_c}"
                )
            spare_c_state = db_asset(spare_c["instance_id"])
            spare_c_reservation = db_reservation(
                swap_c["spare_line_id"]
            )
            case.add(
                "empty_proof",
                {
                    "failure_status": 422,
                    "failure_code": empty_failure.get("code"),
                    "phase1_state": state_a,
                    "receive_records": receive_a,
                    "same_key_unchanged_status": 422,
                    "same_key_unchanged_code": same_key_again.get("code"),
                    "same_key_changed_body_status": 409,
                    "same_key_changed_body_code": changed_same_key.get("code"),
                    "new_key_recovery_status": 200,
                    "receive_records_after_recovery": receive_a_after,
                    "emergency_swap_rows": swaps_a,
                },
            )
            case.add(
                "expired_proof_same_key",
                {
                    "failure_status": 422,
                    "failure_code": expired_failure.get("code"),
                    "phase1_state": state_b,
                    "receive_records": receive_b,
                    "retry_status": 200,
                    "receive_records_after_retry": receive_b_after,
                    "emergency_swap_rows": swaps_b,
                    "swap_id": swap_b.get("swap_id"),
                },
            )
            case.add(
                "schedule_conflict_same_key",
                {
                    "failure_status": 409,
                    "failure_code": conflict_failure.get("code"),
                    "phase1_state": state_c,
                    "receive_records": receive_c,
                    "retry_status": 200,
                    "receive_records_after_retry": receive_c_after,
                    "emergency_swap_rows": swaps_c,
                    "spare_asset_state": spare_c_state,
                    "spare_reservation_status": (
                        spare_c_reservation["status"] if spare_c_reservation else None
                    ),
                },
            )

        # ------------------------------------------------------------- C3-3
        with recorder.case(
            "C3-3",
            "异常验收全维度证据门禁",
        ) as case:
            asset = new_asset(manager, type_id, "CAM")
            current_project, _, _ = create_project(
                lead, f"P3-{suffix}-C3", [asset["instance_id"]], day(0), day(1)
            )
            current_batch = batch_of(lead, current_project["project_code"])
            review_all(manager, current_batch)
            current_batch = batch_of(lead, current_project["project_code"])
            approve(
                manager,
                current_batch["request"]["request_id"],
                int(current_batch["request"]["version"]),
            )
            current_line = current_batch["lines"][0]["line_id"]

            future_project, _, _ = create_project(
                lead,
                f"P3-{suffix}-C3-future",
                [asset["instance_id"]],
                day(10),
                day(12),
            )
            future_batch = batch_of(lead, future_project["project_code"])
            review_all(manager, future_batch)
            future_batch = batch_of(lead, future_project["project_code"])
            approve(
                manager,
                future_batch["request"]["request_id"],
                int(future_batch["request"]["version"]),
            )
            future_line = future_batch["lines"][0]["line_id"]
            future_reservation = db_reservation(future_line)
            if not future_reservation or future_reservation["status"] != "valid":
                raise AssertionError(f"future reservation: {future_reservation}")

            checkout(manager, [current_line])
            declare_return(lead, current_project["project_code"], [current_line])
            receive(manager, [current_line])
            assert_awaiting(asset["instance_id"], current_line, "C3-3 setup")

            valid_closeup = manager.upload(
                "damage_closeup", png_bytes(24, 24), "damage.png", "image/png", 201
            )["evidence_id"]
            inspection_general = manager.upload(
                "inspection_general", png_bytes(24, 24), "general.png", "image/png", 201
            )["evidence_id"]
            expired_closeup = manager.upload(
                "damage_closeup", png_bytes(24, 24), "expired.png", "image/png", 201
            )["evidence_id"]
            sql(
                f"""UPDATE asset_evidence SET uploaded_at=NOW(3)-INTERVAL 25 HOUR
                    WHERE evidence_id='{expired_closeup}';"""
            )
            random_evidence = str(uuid.uuid4())
            base_damage = {
                "severity": "minor",
                "description": "PoC lens mount scratch",
                "responsibility_kind": "no_fault",
            }
            attempts = [
                (
                    "1_missing_severity",
                    {
                        "result": "abnormal",
                        "damage": {
                            "description": "missing severity",
                            "responsibility_kind": "no_fault",
                        },
                        "missing_items": [],
                        "evidence_ids": [valid_closeup],
                        "location_description": "PoC bench",
                    },
                    "GATE_DAMAGE_INCOMPLETE",
                ),
                (
                    "2_missing_description",
                    {
                        "result": "abnormal",
                        "damage": {
                            "severity": "minor",
                            "responsibility_kind": "no_fault",
                        },
                        "missing_items": [],
                        "evidence_ids": [valid_closeup],
                        "location_description": "PoC bench",
                    },
                    "GATE_DAMAGE_INCOMPLETE",
                ),
                (
                    "3_user_without_responsible",
                    {
                        "result": "abnormal",
                        "damage": {
                            "severity": "minor",
                            "description": "responsibility missing",
                            "responsibility_kind": "user",
                        },
                        "missing_items": [],
                        "evidence_ids": [valid_closeup],
                        "location_description": "PoC bench",
                    },
                    "GATE_RESPONSIBILITY_REQUIRED",
                ),
                (
                    "4_general_without_closeup",
                    {
                        "result": "abnormal",
                        "damage": base_damage,
                        "missing_items": [],
                        "evidence_ids": [inspection_general],
                        "location_description": "PoC bench",
                    },
                    "GATE_EVIDENCE_REQUIRED",
                ),
                (
                    "5a_random_nonexistent_evidence",
                    {
                        "result": "abnormal",
                        "damage": base_damage,
                        "missing_items": [],
                        "evidence_ids": [random_evidence],
                        "location_description": "PoC bench",
                    },
                    "GATE_EVIDENCE_REQUIRED",
                ),
                (
                    "5b_evidence_bound_elsewhere",
                    {
                        "result": "abnormal",
                        "damage": base_damage,
                        "missing_items": [],
                        "evidence_ids": [asset["baseline_id"]],
                        "location_description": "PoC bench",
                    },
                    "GATE_EVIDENCE_REQUIRED",
                ),
                (
                    "6_expired_closeup",
                    {
                        "result": "abnormal",
                        "damage": base_damage,
                        "missing_items": [],
                        "evidence_ids": [expired_closeup],
                        "location_description": "PoC bench",
                    },
                    "GATE_EVIDENCE_REQUIRED",
                ),
            ]
            observed = []
            for name, body, expected_code in attempts:
                response = inspect_line(
                    manager,
                    current_line,
                    body,
                    status=422,
                    key=str(uuid.uuid4()),
                )
                if (response or {}).get("code") != expected_code:
                    raise AssertionError(
                        f"{name}: expected {expected_code}, got {response}"
                    )
                state = assert_awaiting(
                    asset["instance_id"], current_line, name
                )
                inspections = count(
                    f"SELECT COUNT(*) FROM inspection_record WHERE line_id='{current_line}';"
                )
                if inspections != 0:
                    raise AssertionError(f"{name}: inspection rows={inspections}")
                observed.append(
                    {
                        "attempt": name,
                        "http_status": manager.last["status"],
                        "error_code": response.get("code"),
                        "state": state,
                        "inspection_rows": inspections,
                    }
                )
            final_closeup = manager.upload(
                "damage_closeup", png_bytes(24, 24), "final.png", "image/png", 201
            )["evidence_id"]
            inspect_line(
                manager,
                current_line,
                {
                    "result": "abnormal",
                    "damage": {
                        "severity": "minor",
                        "description": "PoC final abnormal inspection",
                        "responsibility_kind": "no_fault",
                    },
                    "missing_items": [],
                    "evidence_ids": [final_closeup],
                    "location_description": "PoC bench",
                },
                status=204,
                key=str(uuid.uuid4()),
            )
            asset_after = db_asset(asset["instance_id"])
            line_after = db_line(current_line)
            current_reservation = db_reservation(current_line)
            future_after = db_reservation(future_line)
            disruption = sql(
                f"""SELECT d.status,d.trigger_event_type,d.reservation_id
                    FROM reservation_disruption d
                    JOIN reservation rv USING(reservation_id)
                    WHERE rv.line_id='{future_line}';"""
            )
            if asset_after["physical_status"] != "under_repair":
                raise AssertionError(f"final asset state: {asset_after}")
            if line_after["line_status"] != "inspected":
                raise AssertionError(f"final line state: {line_after}")
            if not current_reservation or current_reservation["status"] != "released":
                raise AssertionError(f"current reservation: {current_reservation}")
            if not future_after or future_after["status"] != "valid":
                raise AssertionError(f"future reservation: {future_after}")
            expected_disruption = (
                f"open\tdamage_inspection\t{future_reservation['reservation_id']}"
            )
            if disruption != expected_disruption:
                raise AssertionError(
                    f"future disruption: {disruption!r}, expected {expected_disruption!r}"
                )
            case.add("illegal_attempts", observed)
            case.add(
                "final_abnormal",
                {
                    "http_status": 204,
                    "asset_physical_status": asset_after["physical_status"],
                    "line_status": line_after["line_status"],
                    "current_reservation_status": current_reservation["status"],
                    "future_reservation_status": future_after["status"],
                    "future_disruption": disruption.split("\t"),
                    "inspection_rows": count(
                        f"SELECT COUNT(*) FROM inspection_record WHERE line_id='{current_line}';"
                    ),
                },
            )

        # ------------------------------------------------------------- C3-4
        with recorder.case(
            "C3-4",
            "私有图片鉴权矩阵",
        ) as case:
            member_user = new_user("member", "mb3")
            nonmember_user = new_user("member", "nm3")
            admin_user = new_user("system_admin", "ad3")
            member = login_as(member_user, label="project-member")
            nonmember = login_as(nonmember_user, label="nonmember")
            admin = login_as(admin_user, label="system-admin")

            asset = new_asset(manager, type_id, "CAM")
            project, _, _ = create_project(
                member,
                f"P3-{suffix}-C4",
                [asset["instance_id"]],
                day(0),
                day(3),
                member_ids=[lead_user["user_id"]],
            )
            batch = batch_of(member, project["project_code"])
            review_all(manager, batch)
            batch = batch_of(member, project["project_code"])
            approve(manager, batch["request"]["request_id"], int(batch["request"]["version"]))
            line_id = batch["lines"][0]["line_id"]

            handover_bytes = png_bytes(28, 28)
            handover_photo = manager.upload(
                "handover_general", handover_bytes, "handover.png", "image/png", 201
            )["evidence_id"]
            checkout(manager, [line_id], evidence_id=handover_photo)
            declare_return(member, project["project_code"], [line_id])
            receive(manager, [line_id])
            inspection_bytes = png_bytes(28, 28)
            inspection_photo = manager.upload(
                "inspection_general", inspection_bytes, "inspection.png", "image/png", 201
            )["evidence_id"]
            inspect_intact(
                manager,
                [line_id],
                evidence_ids=[inspection_photo],
                location="PoC inspection bench",
            )

            def check_download(
                label: str,
                client,
                evidence_id: str,
                expected_status: int,
                expected_bytes: bytes | None = None,
            ) -> dict:
                raw = client.download(f"/api/files/{evidence_id}", status=expected_status)
                meta = dict(client.last)
                if expected_status == 200:
                    if expected_bytes is None or raw != expected_bytes:
                        raise AssertionError(f"{label}: downloaded bytes differ")
                code = None
                if expected_status != 200:
                    try:
                        code = json.loads(raw.decode("utf-8")).get("code")
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        code = None
                return {
                    "label": label,
                    "status": meta["status"],
                    "code": code,
                    "duration_ms": meta["duration_ms"],
                    "sha256": meta["sha256"],
                }

            bound_checks = []
            for label, client, expected in (
                ("manager", manager, 200),
                ("project_member", member, 200),
                ("nonmember", nonmember, 403),
                ("system_admin", admin, 403),
            ):
                bound_checks.append(
                    check_download(
                        f"handover/{label}",
                        client,
                        handover_photo,
                        expected,
                        handover_bytes if expected == 200 else None,
                    )
                )
                bound_checks.append(
                    check_download(
                        f"inspection/{label}",
                        client,
                        inspection_photo,
                        expected,
                        inspection_bytes if expected == 200 else None,
                    )
                )

            unbound_bytes = png_bytes(30, 30)
            unbound_photo = nonmember.upload(
                "handover_general", unbound_bytes, "unbound.png", "image/png", 201
            )["evidence_id"]
            unbound_checks = [
                check_download(
                    "unbound/uploader_within_24h",
                    nonmember,
                    unbound_photo,
                    200,
                    unbound_bytes,
                ),
                check_download(
                    "unbound/other_member_within_24h",
                    member,
                    unbound_photo,
                    403,
                ),
            ]
            sql(
                f"""UPDATE asset_evidence SET uploaded_at=NOW(3)-INTERVAL 25 HOUR
                    WHERE evidence_id='{unbound_photo}';"""
            )
            unbound_checks.append(
                check_download(
                    "unbound/uploader_after_25h",
                    nonmember,
                    unbound_photo,
                    403,
                )
            )
            if any(item["status"] != 200 for item in bound_checks[:2]):
                raise AssertionError(f"bound manager checks failed: {bound_checks[:2]}")
            if any(item["status"] != 200 for item in bound_checks[2:4]):
                raise AssertionError(f"bound member checks failed: {bound_checks[2:4]}")
            if any(item["status"] != 403 for item in bound_checks[4:]):
                raise AssertionError(f"bound nonmember/admin checks failed: {bound_checks[4:]}")
            if [item["status"] for item in unbound_checks] != [200, 403, 403]:
                raise AssertionError(f"unbound checks: {unbound_checks}")
            case.add("bound_photos", bound_checks)
            case.add("unbound_photo", unbound_checks)
            case.add(
                "hashes",
                {
                    "handover_upload": sha256_hex(handover_bytes),
                    "inspection_upload": sha256_hex(inspection_bytes),
                    "unbound_upload": sha256_hex(unbound_bytes),
                },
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
        print(f"PoC 3 failed: {type(error).__name__}: {error}", file=sys.stderr)
        raise
