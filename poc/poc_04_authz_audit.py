"""PoC 4: authorization matrix, BR-10 avoidance, inspection amendments and audit."""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    BOOTSTRAP_PASSWORD,
    PocRecorder,
    approve,
    batch_of,
    checkout,
    complete_project,
    complete_repair,
    count,
    create_project,
    day,
    db_asset,
    db_line,
    db_request,
    db_reservation,
    declare_return,
    init_catalog,
    inspect_intact,
    inspect_line,
    login_as,
    new_asset,
    new_user,
    png_bytes,
    receive,
    require_environment,
    review_all,
    scalar,
    sql,
)


def draft_project(lead, name: str, instance_ids: list[str]) -> tuple[dict, dict]:
    project = lead.call(
        "/api/projects",
        "POST",
        {
            "name": name[:40],
            "planned_start": day(0),
            "planned_end": day(3),
            "description": "PoC draft project",
            "member_ids": [],
        },
        status=201,
        key=str(uuid.uuid4()),
    )
    detail = lead.call("/api/projects/" + project["project_code"])
    drafts = [
        batch
        for batch in detail["batches"]
        if batch["request"]["request_status"] == "draft"
    ]
    if not drafts:
        raise AssertionError("draft request missing")
    return project, drafts[0]["request"]


def inspection_row(inspection_id: str) -> dict:
    row = scalar(
        f"""SELECT inspection_id,result,version,is_current,previous_inspection_id,
            note,amended_by,amend_reason
            FROM inspection_record WHERE inspection_id='{inspection_id}';"""
    )
    values = row.split("\t")
    if len(values) != 8:
        raise AssertionError(f"unexpected inspection row: {row!r}")
    def optional(value: str) -> str | None:
        return None if value in {"", "NULL"} else value
    damage_raw = sql(
        f"SELECT damage FROM inspection_record WHERE inspection_id='{inspection_id}';"
    )
    if damage_raw == "NULL":
        damage_raw = ""
    evidence_raw = scalar(
        f"SELECT evidence_ids FROM inspection_record WHERE inspection_id='{inspection_id}';"
    )
    supplement_raw = sql(
        f"""SELECT supplement_evidence_ids FROM inspection_record
            WHERE inspection_id='{inspection_id}';"""
    )
    if supplement_raw == "NULL":
        supplement_raw = ""
    return {
        "inspection_id": values[0],
        "result": values[1],
        "version": int(values[2]),
        "is_current": values[3] == "1",
        "previous_inspection_id": optional(values[4]),
        "note": values[5],
        "amended_by": optional(values[6]),
        "amend_reason": optional(values[7]),
        "damage_raw": damage_raw,
        "damage": json.loads(damage_raw) if damage_raw else None,
        "evidence_ids_raw": evidence_raw,
        "evidence_ids": json.loads(evidence_raw),
        "supplement_evidence_ids_raw": supplement_raw,
        "supplement_evidence_ids": json.loads(supplement_raw) if supplement_raw else [],
    }


def main() -> int:
    require_environment()
    recorder = PocRecorder(
        "poc_04_authz_audit",
        "PoC 4：权限边界与审计追加修订",
    )
    suffix = uuid.uuid4().hex[:6]
    created_admin_password: str | None = None
    try:
        init_catalog()
        admin_user = new_user("system_admin", "ad4")
        manager_user = new_user("equipment_manager", "mg4")
        manager_b_user = new_user("equipment_manager", "mg4b")
        lead_user = new_user("member", "ld4")
        nonmember_user = new_user("member", "nm4")
        admin = login_as(admin_user, label="admin")
        manager = login_as(manager_user, label="manager")
        manager_b = login_as(manager_b_user, label="manager-B")
        lead = login_as(lead_user, label="lead")
        nonmember = login_as(nonmember_user, label="nonmember")
        type_id = scalar("SELECT type_id FROM equipment_type WHERE type_id='T-CAM-A7M4'")

        # ------------------------------------------------------------- C4-1
        with recorder.case(
            "C4-1",
            "双维度权限矩阵",
        ) as case:
            asset_pending = new_asset(manager, type_id, "CAM")
            project_pending, _, _ = create_project(
                lead,
                f"P4-{suffix}-C1P",
                [asset_pending["instance_id"]],
                day(0),
                day(3),
            )
            pending_batch = batch_of(lead, project_pending["project_code"])
            pending_line = pending_batch["lines"][0]
            pending_request = pending_batch["request"]
            pending_version = int(pending_request["version"])

            admin_create_project = admin.call(
                "/api/projects",
                "POST",
                {
                    "name": f"P4-{suffix}-ADMIN",
                    "planned_start": day(0),
                    "planned_end": day(3),
                    "description": "admin must not create",
                },
                status=403,
                key=str(uuid.uuid4()),
            )
            admin_as_lead = lead.call(
                "/api/projects",
                "POST",
                {
                    "name": f"P4-{suffix}-ADMINLEAD",
                    "planned_start": day(0),
                    "planned_end": day(3),
                    "description": "admin must not be lead",
                    "equipment_lead_id": admin_user["user_id"],
                },
                status=403,
                key=str(uuid.uuid4()),
            )
            admin_review = admin.call(
                f"/api/lines/{pending_line['line_id']}/review",
                "POST",
                {"expected_revision": pending_line["revision"]},
                status=403,
                key=str(uuid.uuid4()),
            )
            admin_approve = admin.call(
                f"/api/requests/{pending_request['request_id']}/approve",
                "POST",
                {"expected_version": pending_version},
                status=403,
                key=str(uuid.uuid4()),
            )
            admin_asset = admin.call(
                "/api/assets",
                "POST",
                {
                    "asset_code": "ADM-9999",
                    "type_id": type_id,
                    "storage_location": "POC",
                    "condition": "good",
                    "serial_number": str(uuid.uuid4()),
                    "note": "admin must not create",
                },
                status=403,
                key=str(uuid.uuid4()),
            )
            created_account_name = "pocadm" + uuid.uuid4().hex[:6]
            created_admin_password = "Poc" + uuid.uuid4().hex[:12]
            recorder.add_secret(created_admin_password)
            created_account = admin.call(
                "/api/admin/users",
                "POST",
                {
                    "account": created_account_name,
                    "display_name": "PoC Admin Created",
                    "system_role": "member",
                    "password": created_admin_password,
                },
                status=201,
                key=str(uuid.uuid4()),
            )
            if created_account["account"] != created_account_name:
                raise AssertionError(f"admin account creation: {created_account}")

            asset_ready = new_asset(manager, type_id, "CAM")
            project_ready, _, _ = create_project(
                lead,
                f"P4-{suffix}-C1R",
                [asset_ready["instance_id"]],
                day(0),
                day(3),
            )
            ready_batch = batch_of(lead, project_ready["project_code"])
            review_all(manager, ready_batch)
            ready_batch = batch_of(lead, project_ready["project_code"])
            approve(
                manager,
                ready_batch["request"]["request_id"],
                int(ready_batch["request"]["version"]),
            )
            ready_batch = batch_of(lead, project_ready["project_code"])
            ready_line = ready_batch["lines"][0]["line_id"]
            admin_checkout = admin.call(
                "/api/handovers/checkout",
                "POST",
                {
                    "line_ids": [ready_line],
                    "proof": {
                        "evidence_ids": [],
                        "location_description": "admin must not checkout",
                    },
                },
                status=403,
                key=str(uuid.uuid4()),
            )
            lead_review = lead.call(
                f"/api/lines/{pending_line['line_id']}/review",
                "POST",
                {"expected_revision": pending_line["revision"]},
                status=403,
                key=str(uuid.uuid4()),
            )
            lead_approve = lead.call(
                f"/api/requests/{pending_request['request_id']}/approve",
                "POST",
                {"expected_version": pending_version},
                status=403,
                key=str(uuid.uuid4()),
            )
            lead_checkout = lead.call(
                "/api/handovers/checkout",
                "POST",
                {
                    "line_ids": [ready_line],
                    "proof": {
                        "evidence_ids": [],
                        "location_description": "lead must not checkout",
                    },
                },
                status=403,
                key=str(uuid.uuid4()),
            )
            lead_asset = lead.call(
                "/api/assets",
                "POST",
                {
                    "asset_code": "LED-9999",
                    "type_id": type_id,
                    "storage_location": "POC",
                    "condition": "good",
                    "serial_number": str(uuid.uuid4()),
                    "note": "lead must not create",
                },
                status=403,
                key=str(uuid.uuid4()),
            )

            checkout(manager, [ready_line])
            nonmember_detail = nonmember.call(
                "/api/projects/" + project_pending["project_code"], status=403
            )
            draft, draft_request = draft_project(
                lead,
                f"P4-{suffix}-C1D",
                [asset_pending["instance_id"]],
            )
            nonmember_submit = nonmember.call(
                f"/api/projects/{draft['project_code']}/requests/initial",
                "POST",
                {
                    "project_id": draft["project_code"],
                    "request_id": draft_request["request_id"],
                    "name": f"P4-{suffix}-C1D",
                    "planned_start": day(0),
                    "planned_end": day(3),
                    "description": "nonmember must not submit",
                    "instance_ids": [asset_pending["instance_id"]],
                },
                status=403,
                key=str(uuid.uuid4()),
            )
            nonmember_modify = nonmember.call(
                f"/api/requests/{draft_request['request_id']}",
                "PUT",
                {
                    "expected_version": int(draft_request["version"]),
                    "instance_ids": [asset_pending["instance_id"]],
                },
                status=403,
                key=str(uuid.uuid4()),
            )

            asset_r1 = new_asset(manager, type_id, "CAM")
            asset_r2 = new_asset(manager, type_id, "CAM")
            project_realloc, _, _ = create_project(
                lead,
                f"P4-{suffix}-C1C",
                [asset_r1["instance_id"]],
                day(0),
                day(3),
            )
            realloc_batch = batch_of(lead, project_realloc["project_code"])
            review_all(manager, realloc_batch)
            realloc_batch = batch_of(lead, project_realloc["project_code"])
            changed = manager.call(
                f"/api/lines/{realloc_batch['lines'][0]['line_id']}/propose-change",
                "POST",
                {
                    "new_instance_id": asset_r2["instance_id"],
                    "expected_revision": realloc_batch["lines"][0]["revision"],
                    "reason": "PoC reallocation for authz",
                },
                status=200,
                key=str(uuid.uuid4()),
            )
            nonmember_confirm = nonmember.call(
                f"/api/confirmations/{changed['line_id']}/decision",
                "POST",
                {
                    "decision": "accepted",
                    "expected_revision": changed["revision"],
                },
                status=403,
                key=str(uuid.uuid4()),
            )
            nonmember_return = nonmember.call(
                f"/api/projects/{project_ready['project_code']}/return-declarations",
                "POST",
                {
                    "line_ids": [ready_line],
                    "input": {
                        "evidence_ids": [],
                        "location_description": "nonmember must not return",
                    },
                },
                status=403,
                key=str(uuid.uuid4()),
            )
            declare_return(lead, project_ready["project_code"], [ready_line])
            receive(manager, [ready_line])
            lead_receive = lead.call(
                "/api/handovers/receive",
                "POST",
                {"line_ids": [ready_line]},
                status=403,
                key=str(uuid.uuid4()),
            )
            lead_inspect = lead.call(
                f"/api/lines/{ready_line}/inspect",
                "POST",
                {
                    "result": "intact",
                    "damage": None,
                    "missing_items": [],
                    "evidence_ids": [],
                    "location_description": "lead must not inspect",
                },
                status=403,
                key=str(uuid.uuid4()),
            )

            pending_after = db_request(pending_request["request_id"])
            pending_line_after = db_line(pending_line["line_id"])
            if pending_after["request_status"] != "pending_approval":
                raise AssertionError(f"admin/lead changed pending request: {pending_after}")
            if int(pending_after["version"]) != pending_version:
                raise AssertionError(f"admin/lead changed pending version: {pending_after}")
            if pending_line_after["review_result"] != "unreviewed":
                raise AssertionError(f"admin/lead reviewed pending line: {pending_line_after}")
            ready_after = db_line(ready_line)
            if ready_after["line_status"] != "awaiting_inspection":
                raise AssertionError(f"ready line state after flow: {ready_after}")
            case.add(
                "system_admin",
                {
                    "create_project": {
                        "status": 403,
                        "code": admin_create_project.get("code"),
                    },
                    "designated_as_lead": {
                        "status": 403,
                        "code": admin_as_lead.get("code"),
                    },
                    "review": {"status": 403, "code": admin_review.get("code")},
                    "approve": {"status": 403, "code": admin_approve.get("code")},
                    "checkout": {"status": 403, "code": admin_checkout.get("code")},
                    "create_asset": {"status": 403, "code": admin_asset.get("code")},
                    "create_account": {
                        "status": 201,
                        "account": created_account["account"],
                        "system_role": created_account["system_role"],
                    },
                },
            )
            case.add(
                "nonmember_member",
                {
                    "project_detail": {
                        "status": 403,
                        "code": nonmember_detail.get("code"),
                    },
                    "submit": {"status": 403, "code": nonmember_submit.get("code")},
                    "modify": {"status": 403, "code": nonmember_modify.get("code")},
                    "confirm_reallocation": {
                        "status": 403,
                        "code": nonmember_confirm.get("code"),
                    },
                    "declare_return": {
                        "status": 403,
                        "code": nonmember_return.get("code"),
                    },
                },
            )
            case.add(
                "project_lead_member",
                {
                    "review": {"status": 403, "code": lead_review.get("code")},
                    "approve": {"status": 403, "code": lead_approve.get("code")},
                    "checkout": {"status": 403, "code": lead_checkout.get("code")},
                    "receive": {"status": 403, "code": lead_receive.get("code")},
                    "inspect": {"status": 403, "code": lead_inspect.get("code")},
                    "create_asset": {"status": 403, "code": lead_asset.get("code")},
                },
            )
            case.add(
                "unchanged_state",
                {
                    "pending_request_status": pending_after["request_status"],
                    "pending_request_version": int(pending_after["version"]),
                    "pending_line_review_result": pending_line_after["review_result"],
                    "ready_line_status": ready_after["line_status"],
                },
            )

        # ------------------------------------------------------------- C4-2
        with recorder.case(
            "C4-2",
            "BR-10 审批回避全入口实证",
        ) as case:
            manager_a = login_as(manager_user, label="manager-A-lead")
            asset = new_asset(manager_a, type_id, "CAM")
            spare = new_asset(manager_a, type_id, "CAM")
            project, _, _ = create_project(
                manager_a,
                f"P4-{suffix}-C2",
                [asset["instance_id"]],
                day(0),
                day(3),
            )
            batch = batch_of(manager_a, project["project_code"])
            line = batch["lines"][0]
            request = batch["request"]
            version_before = int(request["version"])
            review_attempt = manager_a.call(
                f"/api/lines/{line['line_id']}/review",
                "POST",
                {"expected_revision": line["revision"]},
                status=403,
                key=str(uuid.uuid4()),
            )
            batch_review_attempt = manager_a.call(
                f"/api/requests/{request['request_id']}/batch-review",
                "POST",
                {"expected_version": version_before},
                status=403,
                key=str(uuid.uuid4()),
            )
            propose_attempt = manager_a.call(
                f"/api/lines/{line['line_id']}/propose-change",
                "POST",
                {
                    "new_instance_id": spare["instance_id"],
                    "expected_revision": line["revision"],
                    "reason": "lead manager must not reallocate",
                },
                status=403,
                key=str(uuid.uuid4()),
            )
            approve_attempt = manager_a.call(
                f"/api/requests/{request['request_id']}/approve",
                "POST",
                {"expected_version": version_before},
                status=403,
                key=str(uuid.uuid4()),
            )
            reject_attempt = manager_a.call(
                f"/api/requests/{request['request_id']}/reject",
                "POST",
                {"expected_version": version_before, "reason": "lead manager must not reject"},
                status=403,
                key=str(uuid.uuid4()),
            )
            request_after_attempts = db_request(request["request_id"])
            line_after_attempts = db_line(line["line_id"])
            if request_after_attempts["request_status"] != "pending_approval":
                raise AssertionError(
                    f"BR-10 attempts changed request: {request_after_attempts}"
                )
            if int(request_after_attempts["version"]) != version_before:
                raise AssertionError(
                    f"BR-10 attempts changed version: {request_after_attempts}"
                )
            if line_after_attempts["review_result"] != "unreviewed":
                raise AssertionError(f"BR-10 attempts changed review: {line_after_attempts}")

            review_all(manager_b, batch)
            batch = batch_of(manager_a, project["project_code"])
            approved = approve(
                manager_b,
                batch["request"]["request_id"],
                int(batch["request"]["version"]),
            )
            if approved["request"]["request_status"] != "approved":
                raise AssertionError(f"manager B approval failed: {approved}")
            checkout(manager_b, [line["line_id"]])
            swap_evidence = manager_a.upload(
                "handover_general", png_bytes(18, 18), "swap.png", "image/png", 201
            )["evidence_id"]
            swap_key_lead = str(uuid.uuid4())
            swap_attempt = manager_a.call(
                "/api/handovers/emergency-swap",
                "POST",
                {
                    "faulty_line_id": line["line_id"],
                    "spare_instance_id": spare["instance_id"],
                    "fault_reason": "lead manager must not swap",
                    "lead_confirmed": True,
                    "checkout_proof": {
                        "evidence_ids": [swap_evidence],
                        "location_description": "POC",
                    },
                },
                status=403,
                key=swap_key_lead,
            )
            swap_key_nonmanager = str(uuid.uuid4())
            nonmanager_swap_attempt = nonmember.call(
                "/api/handovers/emergency-swap",
                "POST",
                {
                    "faulty_line_id": line["line_id"],
                    "spare_instance_id": spare["instance_id"],
                    "fault_reason": "non-manager must not swap",
                    "lead_confirmed": True,
                    "checkout_proof": {
                        "evidence_ids": [swap_evidence],
                        "location_description": "POC",
                    },
                },
                status=403,
                key=swap_key_nonmanager,
            )
            swap_cmd_rows_lead = count(
                f"SELECT COUNT(*) FROM asset_command WHERE operation_id='{swap_key_lead}';"
            )
            swap_cmd_rows_nonmanager = count(
                f"SELECT COUNT(*) FROM asset_command WHERE operation_id='{swap_key_nonmanager}';"
            )
            if swap_cmd_rows_lead != 0 or swap_cmd_rows_nonmanager != 0:
                raise AssertionError(
                    f"403 emergency-swap wrote asset_command rows: "
                    f"lead={swap_cmd_rows_lead}, nonmanager={swap_cmd_rows_nonmanager}"
                )
            swap_rows = count(
                f"SELECT COUNT(*) FROM emergency_swap WHERE faulty_line_id='{line['line_id']}';"
            )
            receive_rows = count(
                f"""SELECT COUNT(*) FROM handover_record
                    WHERE line_id='{line['line_id']}' AND kind='receive';"""
            )
            line_after_swap = db_line(line["line_id"])
            asset_after_swap = db_asset(asset["instance_id"])
            if swap_rows != 0 or receive_rows != 0:
                raise AssertionError(
                    f"BR-10 swap wrote swap={swap_rows} receive={receive_rows}"
                )
            if line_after_swap["line_status"] != "checked_out":
                raise AssertionError(f"BR-10 swap changed line: {line_after_swap}")
            if asset_after_swap["physical_status"] != "in_use":
                raise AssertionError(f"BR-10 swap changed asset: {asset_after_swap}")
            case.add(
                "pre_approval_attempts",
                {
                    "review": {"status": 403, "code": review_attempt.get("code")},
                    "batch_review": {
                        "status": 403,
                        "code": batch_review_attempt.get("code"),
                    },
                    "propose_change": {
                        "status": 403,
                        "code": propose_attempt.get("code"),
                    },
                    "approve": {"status": 403, "code": approve_attempt.get("code")},
                    "reject": {"status": 403, "code": reject_attempt.get("code")},
                    "request_status": request_after_attempts["request_status"],
                    "request_version": int(request_after_attempts["version"]),
                    "line_review_result": line_after_attempts["review_result"],
                },
            )
            case.add(
                "manager_b_completion",
                {
                    "review_passed": True,
                    "approval_status": 200,
                    "checkout_status": 204,
                },
            )
            case.add(
                "post_checkout_swap_attempt",
                {
                    "status": 403,
                    "code": swap_attempt.get("code"),
                    "nonmanager_status": 403,
                    "nonmanager_code": nonmanager_swap_attempt.get("code"),
                    "asset_command_rows_lead": swap_cmd_rows_lead,
                    "asset_command_rows_nonmanager": swap_cmd_rows_nonmanager,
                    "emergency_swap_rows": swap_rows,
                    "receive_rows": receive_rows,
                    "line_status": line_after_swap["line_status"],
                    "asset_physical_status": asset_after_swap["physical_status"],
                },
            )

        # ------------------------------------------------------------- C4-3
        with recorder.case(
            "C4-3",
            "历史验收追加修订不覆盖原结论且不影响后续借用",
        ) as case:
            asset = new_asset(manager, type_id, "CAM")
            project_p1, _, _ = create_project(
                lead,
                f"P4-{suffix}-C3P1",
                [asset["instance_id"]],
                day(0),
                day(3),
            )
            p1_batch = batch_of(lead, project_p1["project_code"])
            review_all(manager, p1_batch)
            p1_batch = batch_of(lead, project_p1["project_code"])
            approve(
                manager,
                p1_batch["request"]["request_id"],
                int(p1_batch["request"]["version"]),
            )
            p1_line = p1_batch["lines"][0]["line_id"]
            checkout(manager, [p1_line])
            declare_return(lead, project_p1["project_code"], [p1_line])
            receive(manager, [p1_line])
            damage_photo = manager.upload(
                "damage_closeup", png_bytes(22, 22), "damage.png", "image/png", 201
            )["evidence_id"]
            inspect_line(
                manager,
                p1_line,
                {
                    "result": "abnormal",
                    "damage": {
                        "severity": "minor",
                        "description": "PoC original damage conclusion",
                        "responsibility_kind": "no_fault",
                    },
                    "missing_items": [],
                    "evidence_ids": [damage_photo],
                    "location_description": "PoC original inspection",
                },
                status=204,
                key=str(uuid.uuid4()),
            )
            ins_v1_id = scalar(
                f"""SELECT inspection_id FROM inspection_record
                    WHERE line_id='{p1_line}' ORDER BY inspected_at DESC LIMIT 1;"""
            )
            ins_v1 = inspection_row(ins_v1_id)
            if ins_v1["version"] != 1 or not ins_v1["is_current"]:
                raise AssertionError(f"INS v1 is not current version 1: {ins_v1}")
            complete_repair(manager, asset["instance_id"], "PoC repair complete")

            project_q, _, _ = create_project(
                lead,
                f"P4-{suffix}-C3Q",
                [asset["instance_id"]],
                day(0),
                day(3),
            )
            q_batch = batch_of(lead, project_q["project_code"])
            review_all(manager, q_batch)
            q_batch = batch_of(lead, project_q["project_code"])
            approve(
                manager,
                q_batch["request"]["request_id"],
                int(q_batch["request"]["version"]),
            )
            q_line = q_batch["lines"][0]["line_id"]
            checkout(manager, [q_line])
            q_before_amend = {
                "asset": db_asset(asset["instance_id"]),
                "line": db_line(q_line),
                "reservation": db_reservation(q_line),
            }
            if q_before_amend["asset"]["physical_status"] != "in_use":
                raise AssertionError(f"Q asset before amend: {q_before_amend}")
            if q_before_amend["reservation"]["status"] != "checked_out":
                raise AssertionError(f"Q reservation before amend: {q_before_amend}")

            supplement_photo = manager.upload(
                "damage_closeup", png_bytes(22, 22), "supplement.png", "image/png", 201
            )["evidence_id"]
            amend_reason = "PoC supplement: add a second close-up"
            amend_note = "PoC amendment note v2"
            wrong_version = manager.call(
                f"/api/inspections/{ins_v1_id}/amend",
                "POST",
                {
                    "expected_version": 0,
                    "reason": amend_reason,
                    "note": amend_note,
                    "supplement_evidence_ids": [supplement_photo],
                },
                status=409,
                key=str(uuid.uuid4()),
            )
            if wrong_version.get("code") != "CONFLICT_VERSION":
                raise AssertionError(f"wrong amend version: {wrong_version}")
            non_str_responsible = manager.call(
                f"/api/inspections/{ins_v1_id}/amend",
                "POST",
                {
                    "expected_version": 1,
                    "reason": "non-string responsible_user_id must return 400",
                    "responsibility_kind": "user",
                    "responsible_user_id": 123,
                    "supplement_evidence_ids": [],
                },
                status=400,
                key=str(uuid.uuid4()),
            )
            if non_str_responsible.get("code") != "FORM_INVALID":
                raise AssertionError(
                    f"non-string responsible_user_id: {non_str_responsible}"
                )
            empty_user_responsible = manager.call(
                f"/api/inspections/{ins_v1_id}/amend",
                "POST",
                {
                    "expected_version": 1,
                    "reason": "empty responsible_user_id for user must return 422",
                    "responsibility_kind": "user",
                    "responsible_user_id": "",
                    "supplement_evidence_ids": [],
                },
                status=422,
                key=str(uuid.uuid4()),
            )
            if empty_user_responsible.get("code") != "GATE_RESPONSIBILITY_REQUIRED":
                raise AssertionError(
                    f"empty responsible_user_id: {empty_user_responsible}"
                )
            invalid_responsibility_kind = manager.call(
                f"/api/inspections/{ins_v1_id}/amend",
                "POST",
                {
                    "expected_version": 1,
                    "reason": "invalid responsibility_kind must return 422",
                    "responsibility_kind": "invalid",
                    "supplement_evidence_ids": [],
                },
                status=422,
                key=str(uuid.uuid4()),
            )
            if invalid_responsibility_kind.get("code") != "GATE_RESPONSIBILITY_REQUIRED":
                raise AssertionError(
                    f"invalid responsibility_kind: {invalid_responsibility_kind}"
                )
            correct = manager.call(
                f"/api/inspections/{ins_v1_id}/amend",
                "POST",
                {
                    "expected_version": 1,
                    "reason": amend_reason,
                    "note": amend_note,
                    "supplement_evidence_ids": [supplement_photo],
                },
                status=200,
                key=str(uuid.uuid4()),
            )
            ins_v2_id = correct["inspection_id"]
            ins_v1_after = inspection_row(ins_v1_id)
            ins_v2_after = inspection_row(ins_v2_id)
            if ins_v1_after["is_current"]:
                raise AssertionError("INS v1 is still current")
            if ins_v1_after["note"] != ins_v1["note"]:
                raise AssertionError("INS v1 note changed")
            if ins_v1_after["damage"] != ins_v1["damage"]:
                raise AssertionError("INS v1 damage changed")
            if ins_v1_after["evidence_ids"] != ins_v1["evidence_ids"]:
                raise AssertionError("INS v1 evidence_ids changed")
            if ins_v1_after["damage_raw"] != ins_v1["damage_raw"]:
                raise AssertionError("INS v1 damage raw JSON changed")
            if ins_v1_after["evidence_ids_raw"] != ins_v1["evidence_ids_raw"]:
                raise AssertionError("INS v1 evidence_ids raw JSON changed")
            if ins_v2_after["version"] != 2 or not ins_v2_after["is_current"]:
                raise AssertionError(f"INS v2 version/current: {ins_v2_after}")
            if ins_v2_after["previous_inspection_id"] != ins_v1_id:
                raise AssertionError("INS v2 previous_inspection_id mismatch")
            if ins_v2_after["result"] != ins_v1["result"]:
                raise AssertionError("INS v2 result changed")
            if ins_v2_after["damage"]["severity"] != ins_v1["damage"]["severity"]:
                raise AssertionError("INS v2 damage severity changed")
            expected_evidence = ins_v1["evidence_ids"] + [supplement_photo]
            if ins_v2_after["evidence_ids"] != expected_evidence:
                raise AssertionError(
                    f"INS v2 evidence merge: {ins_v2_after['evidence_ids']}"
                )
            if ins_v2_after["supplement_evidence_ids"] != [supplement_photo]:
                raise AssertionError("INS v2 supplement evidence mismatch")
            if ins_v2_after["note"] != amend_note:
                raise AssertionError("INS v2 note mismatch")
            if ins_v2_after["amend_reason"] != amend_reason:
                raise AssertionError("INS v2 amend reason mismatch")
            if ins_v2_after["amended_by"] != manager_user["user_id"]:
                raise AssertionError("INS v2 amended_by mismatch")
            if correct["evidence_ids"] != expected_evidence:
                raise AssertionError("amend response evidence_ids mismatch")

            again = manager.call(
                f"/api/inspections/{ins_v1_id}/amend",
                "POST",
                {
                    "expected_version": 1,
                    "reason": "must be 404",
                    "note": "must be 404",
                    "supplement_evidence_ids": [],
                },
                status=404,
                key=str(uuid.uuid4()),
            )
            if again.get("code") != "NOT_FOUND":
                raise AssertionError(f"second amend of v1: {again}")
            q_after_amend = {
                "asset": db_asset(asset["instance_id"]),
                "line": db_line(q_line),
                "reservation": db_reservation(q_line),
            }
            if q_after_amend["asset"]["physical_status"] != "in_use":
                raise AssertionError(f"Q asset after amend: {q_after_amend}")
            if q_after_amend["reservation"]["status"] != "checked_out":
                raise AssertionError(f"Q reservation after amend: {q_after_amend}")
            if q_after_amend["line"]["line_status"] != "checked_out":
                raise AssertionError(f"Q line after amend: {q_after_amend}")

            declare_return(lead, project_q["project_code"], [q_line])
            receive(manager, [q_line])
            inspected = inspect_intact(manager, [q_line], location="PoC Q intact")
            if inspected["done"] != 1 or inspected["failed"]:
                raise AssertionError(f"Q intact inspection: {inspected}")
            complete_project(lead, project_q["project_code"])
            q_final = {
                "project": db_request(q_batch["request"]["request_id"]),
                "asset": db_asset(asset["instance_id"]),
                "line": db_line(q_line),
                "reservation": db_reservation(q_line),
                "project_status": scalar(
                    f"SELECT project_status FROM project WHERE project_code='{project_q['project_code']}';"
                ),
            }
            if q_final["asset"]["physical_status"] != "available":
                raise AssertionError(f"Q final asset: {q_final}")
            if q_final["line"]["line_status"] != "inspected":
                raise AssertionError(f"Q final line: {q_final}")
            if q_final["reservation"]["status"] != "released":
                raise AssertionError(f"Q final reservation: {q_final}")
            if q_final["project_status"] != "completed":
                raise AssertionError(f"Q final project: {q_final}")
            case.add(
                "ins_v1",
                {
                    "inspection_id": ins_v1_id,
                    "result": ins_v1["result"],
                    "version": ins_v1["version"],
                    "note": ins_v1["note"],
                    "damage": ins_v1["damage"],
                    "evidence_ids": ins_v1["evidence_ids"],
                },
            )
            case.add(
                "wrong_version_amend",
                {
                    "status": 409,
                    "code": wrong_version.get("code"),
                    "current_version": wrong_version.get("current_version"),
                },
            )
            case.add(
                "invalid_amend_checks",
                {
                    "non_string_responsible_user_id": {
                        "status": 400,
                        "code": non_str_responsible.get("code"),
                    },
                    "user_empty_responsible_user_id": {
                        "status": 422,
                        "code": empty_user_responsible.get("code"),
                    },
                    "invalid_responsibility_kind": {
                        "status": 422,
                        "code": invalid_responsibility_kind.get("code"),
                    },
                },
            )
            case.add(
                "ins_v2",
                {
                    "inspection_id": ins_v2_id,
                    "version": ins_v2_after["version"],
                    "is_current": ins_v2_after["is_current"],
                    "previous_inspection_id": ins_v2_after["previous_inspection_id"],
                    "result": ins_v2_after["result"],
                    "damage_severity": ins_v2_after["damage"]["severity"],
                    "evidence_ids": ins_v2_after["evidence_ids"],
                    "supplement_evidence_ids": ins_v2_after["supplement_evidence_ids"],
                    "note": ins_v2_after["note"],
                    "amend_reason": ins_v2_after["amend_reason"],
                },
            )
            case.add(
                "immutability",
                {
                    "ins_v1_is_current": ins_v1_after["is_current"],
                    "ins_v1_note_unchanged": True,
                    "ins_v1_damage_unchanged": True,
                    "ins_v1_evidence_unchanged": True,
                    "second_amend_v1_status": 404,
                    "second_amend_v1_code": again.get("code"),
                },
            )
            case.add(
                "q_invariant",
                {
                    "before_amend": q_before_amend,
                    "after_amend": q_after_amend,
                    "final": q_final,
                },
            )

        # ------------------------------------------------------------- C4-4
        with recorder.case(
            "C4-4",
            "审计留痕与敏感信息防泄露",
        ) as case:
            rows = sql(
                "SELECT action,COUNT(*) FROM asset_audit GROUP BY action ORDER BY action;"
            )
            audit_counts = {}
            for row in rows.splitlines():
                action, value = row.split("\t")
                audit_counts[action] = int(value)
            required = [
                "create_project",
                "submit",
                "record_review",
                "approve",
                "checkout",
                "receive",
                "inspect",
                "amend_inspection",
                "create_account",
            ]
            missing = [action for action in required if audit_counts.get(action, 0) < 1]
            if missing:
                raise AssertionError(f"missing audit actions: {missing}")
            secrets = [
                value
                for value in (BOOTSTRAP_PASSWORD, created_admin_password)
                if value
            ]
            leak_counts = {}
            for index, secret in enumerate(secrets):
                leak_counts[f"audit_payload_secret_{index}"] = count(
                    f"SELECT COUNT(*) FROM asset_audit WHERE payload LIKE '%{secret}%';"
                )
                leak_counts[f"command_result_secret_{index}"] = count(
                    f"SELECT COUNT(*) FROM asset_command WHERE result LIKE '%{secret}%';"
                )
            leak_counts["audit_payload_password_keys"] = count(
                """SELECT COUNT(*) FROM asset_audit WHERE JSON_CONTAINS_PATH(
                    payload,'one','$.password','$.password_hash','$.initial_password');"""
            )
            leak_counts["command_result_password_keys"] = count(
                """SELECT COUNT(*) FROM asset_command WHERE JSON_CONTAINS_PATH(
                    result,'one','$.value.password','$.value.password_hash',
                    '$.value.initial_password');"""
            )
            leak_counts["command_result_initial_password_text"] = count(
                "SELECT COUNT(*) FROM asset_command WHERE result LIKE '%initial_password%';"
            )
            leak_counts["command_result_password_hash_text"] = count(
                "SELECT COUNT(*) FROM asset_command WHERE result LIKE '%password_hash%';"
            )
            if any(value != 0 for value in leak_counts.values()):
                raise AssertionError(f"sensitive leak counts: {leak_counts}")
            case.add(
                "audit_action_counts",
                {action: audit_counts.get(action, 0) for action in required},
            )
            case.add("all_actions_present", True)
            case.add("sensitive_leak_counts", leak_counts)
            case.add("secrets_checked", len(secrets))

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
        print(f"PoC 4 failed: {type(error).__name__}: {error}", file=sys.stderr)
        raise
