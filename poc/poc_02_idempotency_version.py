"""PoC 2: idempotent replay, same-key races, stale versions and auth re-checks."""

from __future__ import annotations

import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    ApiClient,
    PocRecorder,
    approve,
    batch_of,
    checkout,
    count,
    create_project,
    day,
    db_request,
    declare_return,
    init_catalog,
    inspect_line,
    login_as,
    new_asset,
    new_user,
    png_bytes,
    receive,
    reject,
    require_environment,
    review_all,
    scalar,
    sql,
)


def race_same_key(client_a: ApiClient, client_b: ApiClient, call):
    barrier = threading.Barrier(2)

    def run(client: ApiClient):
        barrier.wait(timeout=20)
        try:
            return call(client)
        except Exception as error:
            return {"exception": f"{type(error).__name__}: {error}"}

    with ThreadPoolExecutor(max_workers=2) as pool:
        future_a = pool.submit(run, client_a)
        future_b = pool.submit(run, client_b)
        return future_a.result(), future_b.result()


def main() -> int:
    require_environment()
    recorder = PocRecorder(
        "poc_02_idempotency_version",
        "PoC 2：幂等重放与过期版本控制",
    )
    suffix = uuid.uuid4().hex[:6]
    try:
        init_catalog()
        manager_user = new_user("equipment_manager", "mg2")
        manager_b_user = new_user("equipment_manager", "mg2b")
        lead_user = new_user("member", "ld2")
        admin_user = new_user("system_admin", "ad2")
        manager = login_as(manager_user, label="manager")
        manager_b = login_as(manager_b_user, label="manager-B")
        lead = login_as(lead_user, label="lead")
        admin = login_as(admin_user, label="admin")
        type_id = scalar("SELECT type_id FROM equipment_type WHERE type_id='T-CAM-A7M4'")

        # ------------------------------------------------------------- C2-1
        with recorder.case(
            "C2-1",
            "核心工作流顺序重放（approve 打乱 JSON key 顺序）",
        ) as case:
            asset = new_asset(manager, type_id, "CAM")
            project, _, _ = create_project(
                lead, f"P2-{suffix}-C1", [asset["instance_id"]], day(0), day(3)
            )
            batch = batch_of(lead, project["project_code"])
            review_all(manager, batch)
            batch = batch_of(lead, project["project_code"])
            request_id = batch["request"]["request_id"]
            version = int(batch["request"]["version"])
            line_id = batch["lines"][0]["line_id"]
            approve_key = str(uuid.uuid4())
            first_approve = approve(
                manager,
                request_id,
                version,
                key=approve_key,
                extra={"client_note": "poc-replay"},
            )
            first_approve_meta = dict(manager.last)
            replay_body = {
                "client_note": "poc-replay",
                "expected_version": version,
            }
            replay_approve = manager.call(
                f"/api/requests/{request_id}/approve",
                "POST",
                replay_body,
                status=200,
                key=approve_key,
            )
            replay_approve_meta = dict(manager.last)
            if first_approve != replay_approve:
                raise AssertionError("approve replay returned a different body")
            if first_approve_meta["replayed"]:
                raise AssertionError("first approve was unexpectedly a replay")
            if not replay_approve_meta["replayed"]:
                raise AssertionError("approve replay header missing")
            reservations = count(
                f"SELECT COUNT(*) FROM reservation WHERE line_id='{line_id}';"
            )
            if reservations != 1:
                raise AssertionError(f"expected 1 reservation, got {reservations}")

            checkout_evidence = manager.upload(
                "handover_general", png_bytes(16, 16),
                "checkout.png", "image/png", 201,
            )["evidence_id"]
            checkout_key = str(uuid.uuid4())
            _, first_checkout_meta = checkout(
                manager,
                [line_id],
                evidence_id=checkout_evidence,
                key=checkout_key,
            )
            _, replay_checkout_meta = checkout(
                manager,
                [line_id],
                evidence_id=checkout_evidence,
                key=checkout_key,
            )
            if first_checkout_meta["replayed"]:
                raise AssertionError("first checkout was unexpectedly a replay")
            if not replay_checkout_meta["replayed"]:
                raise AssertionError("checkout replay header missing")
            checkouts = count(
                f"""SELECT COUNT(*) FROM handover_record
                    WHERE line_id='{line_id}' AND kind='checkout';"""
            )
            if checkouts != 1:
                raise AssertionError(f"expected 1 checkout record, got {checkouts}")

            declare_return(lead, project["project_code"], [line_id])
            receive(manager, [line_id])
            inspect_key = str(uuid.uuid4())
            inspect_body = {
                "result": "intact",
                "damage": None,
                "missing_items": [],
                "evidence_ids": [],
                "location_description": "PoC inspection bench",
            }
            inspect_line(manager, line_id, inspect_body, key=inspect_key)
            first_inspect_meta = dict(manager.last)
            inspect_line(manager, line_id, inspect_body, key=inspect_key)
            replay_inspect_meta = dict(manager.last)
            if first_inspect_meta["replayed"]:
                raise AssertionError("first inspect was unexpectedly a replay")
            if not replay_inspect_meta["replayed"]:
                raise AssertionError("inspect replay header missing")
            inspections = count(
                f"SELECT COUNT(*) FROM inspection_record WHERE line_id='{line_id}';"
            )
            if inspections != 1:
                raise AssertionError(f"expected 1 inspection record, got {inspections}")
            receives = count(
                f"""SELECT COUNT(*) FROM handover_record
                    WHERE line_id='{line_id}' AND kind='receive';"""
            )
            case.add(
                "approve",
                {
                    "request_id": request_id,
                    "version": version,
                    "first_status": first_approve_meta["status"],
                    "first_replayed": first_approve_meta["replayed"],
                    "first_duration_ms": first_approve_meta["duration_ms"],
                    "replay_status": replay_approve_meta["status"],
                    "replay_replayed": replay_approve_meta["replayed"],
                    "replay_duration_ms": replay_approve_meta["duration_ms"],
                    "bodies_equal": True,
                    "db_reservations": reservations,
                },
            )
            case.add(
                "checkout",
                {
                    "first_status": first_checkout_meta["status"],
                    "first_replayed": first_checkout_meta["replayed"],
                    "first_duration_ms": first_checkout_meta["duration_ms"],
                    "replay_status": replay_checkout_meta["status"],
                    "replay_replayed": replay_checkout_meta["replayed"],
                    "replay_duration_ms": replay_checkout_meta["duration_ms"],
                    "db_checkout_records": checkouts,
                },
            )
            case.add(
                "inspect",
                {
                    "first_status": first_inspect_meta["status"],
                    "first_replayed": first_inspect_meta["replayed"],
                    "first_duration_ms": first_inspect_meta["duration_ms"],
                    "replay_status": replay_inspect_meta["status"],
                    "replay_replayed": replay_inspect_meta["replayed"],
                    "replay_duration_ms": replay_inspect_meta["duration_ms"],
                    "db_inspection_records": inspections,
                    "db_receive_records": receives,
                },
            )

        # ------------------------------------------------------------- C2-2
        with recorder.case(
            "C2-2",
            "同键并发重放（approve 与 checkout）",
        ) as case:
            session_a = login_as(manager_user, label="manager-session-A")
            session_b = login_as(manager_user, label="manager-session-B")
            asset = new_asset(session_a, type_id, "CAM")
            project, _, _ = create_project(
                lead, f"P2-{suffix}-C2", [asset["instance_id"]], day(0), day(3)
            )
            batch = batch_of(lead, project["project_code"])
            review_all(session_a, batch)
            batch = batch_of(lead, project["project_code"])
            request_id = batch["request"]["request_id"]
            version = int(batch["request"]["version"])
            line_id = batch["lines"][0]["line_id"]
            approve_key = str(uuid.uuid4())
            approve_body = {"expected_version": version}

            def call_approve(client: ApiClient):
                body = client.call(
                    f"/api/requests/{request_id}/approve",
                    "POST",
                    approve_body,
                    status=200,
                    key=approve_key,
                )
                return {
                    "status": client.last["status"],
                    "replayed": client.last["replayed"],
                    "duration_ms": client.last["duration_ms"],
                    "body": body,
                }

            approve_a, approve_b = race_same_key(session_a, session_b, call_approve)
            for label, outcome in (("A", approve_a), ("B", approve_b)):
                if "exception" in outcome or outcome["status"] != 200:
                    raise AssertionError(f"concurrent approve {label}: {outcome}")
            if not (approve_a["replayed"] or approve_b["replayed"]):
                raise AssertionError("no approve response was marked replayed")
            reservations = count(
                f"SELECT COUNT(*) FROM reservation WHERE line_id='{line_id}';"
            )
            if reservations != 1:
                raise AssertionError(f"expected 1 reservation, got {reservations}")

            checkout_evidence = session_a.upload(
                "handover_general", png_bytes(16, 16),
                "checkout.png", "image/png", 201,
            )["evidence_id"]
            checkout_key = str(uuid.uuid4())
            checkout_body = {
                "line_ids": [line_id],
                "proof": {
                    "evidence_ids": [checkout_evidence],
                    "location_description": "PoC concurrent checkout",
                },
            }

            def call_checkout(client: ApiClient):
                client.call(
                    "/api/handovers/checkout",
                    "POST",
                    checkout_body,
                    status=204,
                    key=checkout_key,
                )
                return {
                    "status": client.last["status"],
                    "replayed": client.last["replayed"],
                    "duration_ms": client.last["duration_ms"],
                }

            checkout_a, checkout_b = race_same_key(session_a, session_b, call_checkout)
            for label, outcome in (("A", checkout_a), ("B", checkout_b)):
                if "exception" in outcome or outcome["status"] != 204:
                    raise AssertionError(f"concurrent checkout {label}: {outcome}")
            if not (checkout_a["replayed"] or checkout_b["replayed"]):
                raise AssertionError("no checkout response was marked replayed")
            checkout_records = count(
                f"""SELECT COUNT(*) FROM handover_record
                    WHERE line_id='{line_id}' AND kind='checkout';"""
            )
            if checkout_records != 1:
                raise AssertionError(
                    f"expected 1 checkout record, got {checkout_records}"
                )
            case.add(
                "approve",
                {
                    "statuses": {
                        "A": approve_a["status"],
                        "B": approve_b["status"],
                    },
                    "replayed": {
                        "A": approve_a["replayed"],
                        "B": approve_b["replayed"],
                    },
                    "durations_ms": {
                        "A": approve_a["duration_ms"],
                        "B": approve_b["duration_ms"],
                    },
                    "db_reservations": reservations,
                },
            )
            case.add(
                "checkout",
                {
                    "statuses": {
                        "A": checkout_a["status"],
                        "B": checkout_b["status"],
                    },
                    "replayed": {
                        "A": checkout_a["replayed"],
                        "B": checkout_b["replayed"],
                    },
                    "durations_ms": {
                        "A": checkout_a["duration_ms"],
                        "B": checkout_b["duration_ms"],
                    },
                    "db_checkout_records": checkout_records,
                },
            )

        # ------------------------------------------------------------- C2-3
        with recorder.case(
            "C2-3",
            "同键改参拦截",
        ) as case:
            asset = new_asset(manager, type_id, "CAM")
            project, _, _ = create_project(
                lead, f"P2-{suffix}-C3", [asset["instance_id"]], day(0), day(3)
            )
            batch = batch_of(lead, project["project_code"])
            review_all(manager, batch)
            batch = batch_of(lead, project["project_code"])
            request_id = batch["request"]["request_id"]
            version = int(batch["request"]["version"])
            key = str(uuid.uuid4())
            approve(
                manager,
                request_id,
                version,
                key=key,
                extra={"client_note": "original-body"},
            )
            conflict = manager.call(
                f"/api/requests/{request_id}/approve",
                "POST",
                {"expected_version": version + 1, "client_note": "changed-body"},
                status=409,
                key=key,
            )
            if conflict.get("code") != "IDEMPOTENCY_CONFLICT":
                raise AssertionError(f"unexpected code: {conflict}")
            reservations = count(
                f"""SELECT COUNT(*) FROM reservation rv
                    JOIN borrow_line l ON l.line_id=rv.line_id
                    WHERE l.request_id='{request_id}';"""
            )
            state = db_request(request_id)
            if reservations != 1:
                raise AssertionError(f"expected 1 reservation, got {reservations}")
            if state["request_status"] != "approved":
                raise AssertionError(f"request state changed: {state}")
            case.add(
                "result",
                {
                    "status": 409,
                    "error_code": conflict.get("code"),
                    "db_reservations": reservations,
                    "request_status": state["request_status"],
                },
            )

        # ------------------------------------------------------------- C2-4
        with recorder.case(
            "C2-4",
            "过期版本与已流转状态返回最新状态",
        ) as case:
            asset_1 = new_asset(manager, type_id, "CAM")
            asset_2 = new_asset(manager, type_id, "CAM")
            project_1, _, _ = create_project(
                lead, f"P2-{suffix}-C4A", [asset_1["instance_id"]], day(0), day(3)
            )
            batch = batch_of(lead, project_1["project_code"])
            review_all(manager, batch)
            batch = batch_of(lead, project_1["project_code"])
            request_1 = batch["request"]["request_id"]
            old_version = int(batch["request"]["version"])
            line_1 = batch["lines"][0]["line_id"]
            changed = manager.call(
                f"/api/lines/{line_1}/propose-change",
                "POST",
                {
                    "new_instance_id": asset_2["instance_id"],
                    "expected_revision": batch["lines"][0]["revision"],
                    "reason": "PoC reallocation",
                },
                status=200,
                key=str(uuid.uuid4()),
            )
            if changed["line_status"] != "awaiting_confirmation":
                raise AssertionError(f"propose-change did not await confirmation: {changed}")
            batch_after_change = batch_of(lead, project_1["project_code"])
            new_version = int(batch_after_change["request"]["version"])
            if new_version != old_version + 1:
                raise AssertionError(
                    f"expected version {old_version + 1}, got {new_version}"
                )
            stale_approve = manager_b.call(
                f"/api/requests/{request_1}/approve",
                "POST",
                {"expected_version": old_version},
                status=409,
                key=str(uuid.uuid4()),
            )
            stale_reject = manager_b.call(
                f"/api/requests/{request_1}/reject",
                "POST",
                {"expected_version": old_version, "reason": "stale reject"},
                status=409,
                key=str(uuid.uuid4()),
            )
            for label, body in (("approve", stale_approve), ("reject", stale_reject)):
                if body.get("code") != "CONFLICT_VERSION":
                    raise AssertionError(f"stale {label} code: {body}")
                if int(body.get("current_version")) != new_version:
                    raise AssertionError(
                        f"stale {label} current_version: {body.get('current_version')}"
                    )
                latest = body.get("latest_state") or {}
                if int(latest.get("request", {}).get("version")) != new_version:
                    raise AssertionError(f"stale {label} latest_state version: {latest}")
                lines = latest.get("lines") or []
                if not lines or lines[0].get("line_status") != "awaiting_confirmation":
                    raise AssertionError(f"stale {label} latest line state: {lines}")
                if lines[0].get("previous_instance_id") != asset_1["instance_id"]:
                    raise AssertionError(
                        f"stale {label} previous_instance_id: {lines[0].get('previous_instance_id')}"
                    )
            after_stale = db_request(request_1)
            line_after_stale = sql(
                f"SELECT line_status FROM borrow_line WHERE line_id='{line_1}';"
            )
            if after_stale["request_status"] != "pending_approval":
                raise AssertionError(f"stale calls changed request: {after_stale}")
            if line_after_stale != "awaiting_confirmation":
                raise AssertionError(f"stale calls changed line: {line_after_stale!r}")
            if int(after_stale["version"]) != new_version:
                raise AssertionError(f"stale calls changed version: {after_stale}")

            asset_3 = new_asset(manager, type_id, "CAM")
            project_2, _, _ = create_project(
                lead, f"P2-{suffix}-C4B", [asset_3["instance_id"]], day(0), day(3)
            )
            batch_2 = batch_of(lead, project_2["project_code"])
            review_all(manager, batch_2)
            batch_2 = batch_of(lead, project_2["project_code"])
            request_2 = batch_2["request"]["request_id"]
            old_version_2 = int(batch_2["request"]["version"])
            approved = approve(manager, request_2, old_version_2)
            if approved["request"]["request_status"] != "approved":
                raise AssertionError(f"batch not approved: {approved['request']}")
            after_approve = db_request(request_2)
            current_version_2 = int(after_approve["version"])
            late_reject = manager_b.call(
                f"/api/requests/{request_2}/reject",
                "POST",
                {"expected_version": old_version_2, "reason": "late reject"},
                status=409,
                key=str(uuid.uuid4()),
            )
            late_approve = manager_b.call(
                f"/api/requests/{request_2}/approve",
                "POST",
                {"expected_version": old_version_2},
                status=409,
                key=str(uuid.uuid4()),
            )
            for label, body in (("reject", late_reject), ("approve", late_approve)):
                if body.get("code") != "BATCH_STATE_INVALID":
                    raise AssertionError(f"late {label} code: {body}")
                if int(body.get("current_version")) != current_version_2:
                    raise AssertionError(
                        f"late {label} current_version: {body.get('current_version')}"
                    )
                latest = body.get("latest_state") or {}
                if latest.get("request", {}).get("request_status") != "approved":
                    raise AssertionError(f"late {label} latest_state: {latest}")
            final_state = db_request(request_2)
            if final_state["request_status"] != "approved":
                raise AssertionError(f"late calls rolled back approval: {final_state}")
            final_reservations = count(
                f"SELECT COUNT(*) FROM reservation WHERE line_id='{batch_2['lines'][0]['line_id']}';"
            )
            if final_reservations != 1:
                raise AssertionError(
                    f"expected 1 reservation, got {final_reservations}"
                )
            case.add(
                "propose_change_stale",
                {
                    "old_version": old_version,
                    "new_version": new_version,
                    "approve_status": 409,
                    "approve_code": stale_approve.get("code"),
                    "reject_status": 409,
                    "reject_code": stale_reject.get("code"),
                    "current_version": stale_approve.get("current_version"),
                    "latest_request_version": (
                        stale_approve.get("latest_state", {})
                        .get("request", {})
                        .get("version")
                    ),
                    "latest_line_status": (
                        stale_approve.get("latest_state", {})
                        .get("lines", [{}])[0]
                        .get("line_status")
                    ),
                    "previous_instance_id": asset_1["instance_id"],
                    "request_after": after_stale["request_status"],
                    "line_after": line_after_stale,
                },
            )
            case.add(
                "approved_then_stale",
                {
                    "old_version": old_version_2,
                    "current_version": current_version_2,
                    "reject_status": 409,
                    "reject_code": late_reject.get("code"),
                    "approve_status": 409,
                    "approve_code": late_approve.get("code"),
                    "latest_request_status": (
                        late_reject.get("latest_state", {})
                        .get("request", {})
                        .get("request_status")
                    ),
                    "final_request_status": final_state["request_status"],
                    "final_reservations": final_reservations,
                },
            )

        # ------------------------------------------------------------- C2-5
        with recorder.case(
            "C2-5",
            "权限降级与账号停用后旧幂等键重放拦截（§4.5.3）",
        ) as case:
            m_user = new_user("equipment_manager", "mg2m")
            n_user = new_user("equipment_manager", "mg2n")
            m_client = login_as(m_user, label="manager-M")
            n_client = login_as(n_user, label="manager-N")
            asset = new_asset(n_client, type_id, "CAM")
            project, _, _ = create_project(
                lead, f"P2-{suffix}-C5", [asset["instance_id"]], day(0), day(3)
            )
            batch = batch_of(lead, project["project_code"])
            review_all(n_client, batch)
            batch = batch_of(lead, project["project_code"])
            request_id = batch["request"]["request_id"]
            version = int(batch["request"]["version"])
            key = str(uuid.uuid4())
            approve(m_client, request_id, version, key=key)
            normal_replay = m_client.call(
                f"/api/requests/{request_id}/approve",
                "POST",
                {"expected_version": version},
                status=200,
                key=key,
            )
            normal_replay_meta = dict(m_client.last)
            if not normal_replay_meta["replayed"]:
                raise AssertionError("normal manager replay was not marked replayed")
            if normal_replay.get("request", {}).get("request_status") != "approved":
                raise AssertionError(f"normal replay body: {normal_replay}")

            admin.call(
                f"/api/admin/users/{m_user['user_id']}",
                "PUT",
                {
                    "account": m_user["account"],
                    "display_name": m_user["display_name"],
                    "system_role": "member",
                    "enabled": True,
                },
                status=200,
                key=str(uuid.uuid4()),
            )
            demoted_replay = m_client.call(
                f"/api/requests/{request_id}/approve",
                "POST",
                {"expected_version": version},
                status=403,
                key=key,
            )
            demoted_meta = dict(m_client.last)
            if demoted_replay.get("code") != "FORBIDDEN":
                raise AssertionError(f"demoted replay code: {demoted_replay}")
            if "request" in demoted_replay:
                raise AssertionError("demoted replay leaked a cached business result")

            admin.call(
                f"/api/admin/users/{m_user['user_id']}",
                "PUT",
                {
                    "account": m_user["account"],
                    "display_name": m_user["display_name"],
                    "system_role": "member",
                    "enabled": False,
                },
                status=200,
                key=str(uuid.uuid4()),
            )
            disabled_replay = m_client.call(
                f"/api/requests/{request_id}/approve",
                "POST",
                {"expected_version": version},
                status=403,
                key=key,
            )
            disabled_meta = dict(m_client.last)
            if disabled_replay.get("code") != "AUTH_ACCOUNT_DISABLED":
                raise AssertionError(f"disabled replay code: {disabled_replay}")
            if "request" in disabled_replay:
                raise AssertionError("disabled replay leaked a cached business result")
            db_user = sql(
                f"SELECT system_role,enabled FROM account WHERE user_id='{m_user['user_id']}';"
            )
            reservations = count(
                f"SELECT COUNT(*) FROM reservation WHERE line_id='{batch['lines'][0]['line_id']}';"
            )
            if reservations != 1:
                raise AssertionError(f"expected 1 reservation, got {reservations}")
            case.add(
                "result",
                {
                    "normal_replay_status": normal_replay_meta["status"],
                    "normal_replay_header": normal_replay_meta["headers"].get(
                        "X-Idempotency-Replayed"
                    ),
                    "normal_replay_duration_ms": normal_replay_meta["duration_ms"],
                    "demoted_status": demoted_meta["status"],
                    "demoted_code": demoted_replay.get("code"),
                    "demoted_duration_ms": demoted_meta["duration_ms"],
                    "disabled_status": disabled_meta["status"],
                    "disabled_code": disabled_replay.get("code"),
                    "disabled_duration_ms": disabled_meta["duration_ms"],
                    "cached_result_leaked": False,
                    "db_user_state": db_user.split("\t"),
                    "db_reservations": reservations,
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
        print(f"PoC 2 failed: {type(error).__name__}: {error}", file=sys.stderr)
        raise
