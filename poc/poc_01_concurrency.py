"""PoC 1: same-instance approval races and one-pending-request-per-project."""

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
    count,
    create_project,
    day,
    db_line,
    db_request,
    init_catalog,
    login_as,
    new_asset,
    new_user,
    reject,
    require_environment,
    review_all,
    scalar,
    sql,
    sql_capture,
)


def race_two(call_a, call_b):
    barrier = threading.Barrier(2)

    def run(fn):
        barrier.wait(timeout=20)
        try:
            return fn()
        except Exception as error:  # captured so both thread outcomes are recorded
            return {"exception": f"{type(error).__name__}: {error}"}

    with ThreadPoolExecutor(max_workers=2) as pool:
        future_a = pool.submit(run, call_a)
        future_b = pool.submit(run, call_b)
        return future_a.result(), future_b.result()


def approve_once(client: ApiClient, request_id: str, version: int):
    body = client.call(
        f"/api/requests/{request_id}/approve",
        "POST",
        {"expected_version": version},
        status=(200, 409),
        key=str(uuid.uuid4()),
    )
    return {
        "status": client.last["status"],
        "duration_ms": client.last["duration_ms"],
        "replayed": client.last["replayed"],
        "body": body,
    }


def main() -> int:
    require_environment()
    recorder = PocRecorder(
        "poc_01_concurrency",
        "PoC 1：同实例并发批准与单项目待审批唯一性",
    )
    recorder.add_secret(__import__("os").environ.get("BOOTSTRAP_PASSWORD"))
    suffix = uuid.uuid4().hex[:6]
    try:
        init_catalog()
        manager_a_user = new_user("equipment_manager", "mga")
        manager_b_user = new_user("equipment_manager", "mgb")
        lead_user = new_user("member", "ld")
        manager_a = login_as(manager_a_user, label="manager-A")
        manager_b = login_as(manager_b_user, label="manager-B")
        lead = login_as(lead_user, label="lead")
        type_id = scalar("SELECT type_id FROM equipment_type WHERE type_id='T-CAM-A7M4'")

        # ------------------------------------------------------------- C1-1
        with recorder.case(
            "C1-1",
            "跨项目并发批准争用同一实例（初始无预约，连续 5 轮）",
        ) as case:
            rounds = []
            for index in range(1, 6):
                asset = new_asset(manager_a, type_id, "CAM")
                instance = asset["instance_id"]
                start, end = day(0), day(3)
                project_a, submitted_a, _ = create_project(
                    lead,
                    f"P1-{suffix}-{index}A",
                    [instance],
                    start,
                    end,
                )
                project_b, submitted_b, _ = create_project(
                    lead,
                    f"P1-{suffix}-{index}B",
                    [instance],
                    start,
                    end,
                )
                batch_a = batch_of(lead, project_a["project_code"])
                batch_b = batch_of(lead, project_b["project_code"])
                review_all(manager_a, batch_a)
                review_all(manager_b, batch_b)
                batch_a = batch_of(lead, project_a["project_code"])
                batch_b = batch_of(lead, project_b["project_code"])
                version_a = int(batch_a["request"]["version"])
                version_b = int(batch_b["request"]["version"])
                request_a = batch_a["request"]["request_id"]
                request_b = batch_b["request"]["request_id"]

                outcome_a, outcome_b = race_two(
                    lambda: approve_once(manager_a, request_a, version_a),
                    lambda: approve_once(manager_b, request_b, version_b),
                )
                for label, outcome in (("A", outcome_a), ("B", outcome_b)):
                    if "exception" in outcome:
                        raise AssertionError(f"round {index} client {label}: {outcome}")
                statuses = [outcome_a["status"], outcome_b["status"]]
                if sorted(statuses) != [200, 409]:
                    raise AssertionError(
                        f"round {index}: expected one 200 and one 409, got {statuses}: "
                        f"{outcome_a.get('body')} / {outcome_b.get('body')}"
                    )
                winner = "A" if outcome_a["status"] == 200 else "B"
                loser = "B" if winner == "A" else "A"
                winner_outcome = outcome_a if winner == "A" else outcome_b
                loser_outcome = outcome_b if winner == "A" else outcome_a
                winner_request = request_a if winner == "A" else request_b
                loser_request = request_b if winner == "A" else request_a
                loser_code = (loser_outcome["body"] or {}).get("code")
                if loser_code not in {"GATE_CONFLICT", "GATE_AVAILABILITY"}:
                    raise AssertionError(
                        f"round {index}: unexpected loser code {loser_code!r}"
                    )
                valid_reservations = count(
                    f"""SELECT COUNT(*) FROM reservation
                        WHERE instance_id='{instance}' AND status IN ('valid','checked_out');"""
                )
                if valid_reservations != 1:
                    raise AssertionError(
                        f"round {index}: expected 1 valid reservation, got {valid_reservations}"
                    )
                loser_request_state = db_request(loser_request)
                loser_lines = sql(
                    f"""SELECT line_status,COUNT(*) FROM borrow_line
                        WHERE request_id='{loser_request}' GROUP BY line_status;"""
                )
                loser_reservations = count(
                    f"""SELECT COUNT(*) FROM reservation rv
                        JOIN borrow_line l ON l.line_id=rv.line_id
                        WHERE l.request_id='{loser_request}';"""
                )
                if loser_request_state["request_status"] != "pending_approval":
                    raise AssertionError(
                        f"round {index}: loser request is {loser_request_state}"
                    )
                if loser_lines != "pending_review\t1":
                    raise AssertionError(
                        f"round {index}: loser lines are {loser_lines!r}"
                    )
                if loser_reservations != 0:
                    raise AssertionError(
                        f"round {index}: loser has {loser_reservations} reservations"
                    )
                winner_request_state = db_request(winner_request)
                if winner_request_state["request_status"] != "approved":
                    raise AssertionError(
                        f"round {index}: winner request is {winner_request_state}"
                    )
                rounds.append(
                    {
                        "round": index,
                        "instance_id": instance,
                        "request_a": request_a,
                        "request_b": request_b,
                        "winner": winner,
                        "loser": loser,
                        "statuses": {"A": outcome_a["status"], "B": outcome_b["status"]},
                        "loser_code": loser_code,
                        "durations_ms": {
                            "A": outcome_a["duration_ms"],
                            "B": outcome_b["duration_ms"],
                        },
                        "replayed": {
                            "A": outcome_a["replayed"],
                            "B": outcome_b["replayed"],
                        },
                        "valid_reservations": valid_reservations,
                        "loser_request_status": loser_request_state["request_status"],
                        "loser_line_status": "pending_review",
                        "loser_reservations": loser_reservations,
                        "winner_request_status": winner_request_state["request_status"],
                    }
                )
            case.add("rounds", rounds)
            case.add(
                "aggregate",
                {
                    "rounds": len(rounds),
                    "winner_distribution": {
                        "A": sum(1 for item in rounds if item["winner"] == "A"),
                        "B": sum(1 for item in rounds if item["winner"] == "B"),
                    },
                    "loser_code_distribution": {
                        code: sum(1 for item in rounds if item["loser_code"] == code)
                        for code in sorted({item["loser_code"] for item in rounds})
                    },
                    "all_rounds_one_200_one_409": True,
                    "all_rounds_one_valid_reservation": True,
                },
            )

        # ------------------------------------------------------------- C1-2
        with recorder.case(
            "C1-2",
            "多明细禁止部分批准（整单回滚）",
        ) as case:
            good = new_asset(manager_a, type_id, "CAM")
            conflict = new_asset(manager_a, type_id, "CAM")
            start, end = day(0), day(3)
            project_conflict, _, _ = create_project(
                lead, f"P1-{suffix}-C2A", [conflict["instance_id"]], start, end
            )
            project_multi, _, _ = create_project(
                lead,
                f"P1-{suffix}-C2B",
                [good["instance_id"], conflict["instance_id"]],
                start,
                end,
            )
            batch_conflict = batch_of(lead, project_conflict["project_code"])
            batch_multi = batch_of(lead, project_multi["project_code"])
            review_all(manager_a, batch_conflict)
            review_all(manager_a, batch_multi)
            batch_conflict = batch_of(lead, project_conflict["project_code"])
            batch_multi = batch_of(lead, project_multi["project_code"])
            approve(
                manager_a,
                batch_conflict["request"]["request_id"],
                int(batch_conflict["request"]["version"]),
            )
            before_good = count(
                f"SELECT COUNT(*) FROM reservation WHERE instance_id='{good['instance_id']}';"
            )
            before_conflict = count(
                f"SELECT COUNT(*) FROM reservation WHERE instance_id='{conflict['instance_id']}';"
            )
            failed = manager_b.call(
                f"/api/requests/{batch_multi['request']['request_id']}/approve",
                "POST",
                {"expected_version": int(batch_multi["request"]["version"])},
                status=409,
                key=str(uuid.uuid4()),
            )
            after_good = count(
                f"SELECT COUNT(*) FROM reservation WHERE instance_id='{good['instance_id']}';"
            )
            after_conflict = count(
                f"SELECT COUNT(*) FROM reservation WHERE instance_id='{conflict['instance_id']}';"
            )
            multi_reservations = count(
                f"""SELECT COUNT(*) FROM reservation rv
                    JOIN borrow_line l ON l.line_id=rv.line_id
                    WHERE l.request_id='{batch_multi['request']['request_id']}';"""
            )
            multi_state = db_request(batch_multi["request"]["request_id"])
            multi_lines = sql(
                f"""SELECT line_status,review_result FROM borrow_line
                    WHERE request_id='{batch_multi['request']['request_id']}'
                    ORDER BY line_id;"""
            )
            if failed.get("code") not in {"GATE_AVAILABILITY", "GATE_CONFLICT"}:
                raise AssertionError(f"unexpected multi-line approval code: {failed}")
            if (before_good, after_good) != (0, 0):
                raise AssertionError(f"good asset reservations changed: {before_good}->{after_good}")
            if (before_conflict, after_conflict) != (1, 1):
                raise AssertionError(
                    f"conflict asset reservations changed: {before_conflict}->{after_conflict}"
                )
            if multi_reservations != 0:
                raise AssertionError(f"multi request wrote {multi_reservations} reservations")
            if multi_state["request_status"] != "pending_approval":
                raise AssertionError(f"multi request state: {multi_state}")
            if multi_lines != "pending_review\tpassed\npending_review\tpassed":
                raise AssertionError(f"multi lines: {multi_lines!r}")
            case.add(
                "result",
                {
                    "approval_status": 409,
                    "error_code": failed.get("code"),
                    "good_asset_reservations": {"before": before_good, "after": after_good},
                    "conflict_asset_reservations": {
                        "before": before_conflict,
                        "after": after_conflict,
                    },
                    "multi_request_reservations": multi_reservations,
                    "multi_request_status": multi_state["request_status"],
                    "multi_line_states": multi_lines.splitlines(),
                },
            )

        # ------------------------------------------------------------- C1-3
        with recorder.case(
            "C1-3",
            "同单内部同实例重叠明细整单拒绝（ISSUE-04）",
        ) as case:
            asset = new_asset(manager_a, type_id, "CAM")
            start, end = day(0), day(3)
            project, _, _ = create_project(
                lead, f"P1-{suffix}-C3", [asset["instance_id"]], start, end
            )
            batch = batch_of(lead, project["project_code"])
            review_all(manager_a, batch)
            request_id = batch["request"]["request_id"]
            duplicate_line = "LINE-POC04-" + uuid.uuid4().hex[:12]
            sql(
                f"""INSERT INTO borrow_line(line_id,request_id,instance_id,planned_start,
                    planned_end,line_status,review_result,lead_confirmation,revision)
                    VALUES('{duplicate_line}','{request_id}','{asset['instance_id']}',
                    '{start}','{end}','pending_review','unreviewed','not_applicable',1);"""
            )
            batch = batch_of(lead, project["project_code"])
            review_all(manager_a, batch)
            batch = batch_of(lead, project["project_code"])
            failed = manager_b.call(
                f"/api/requests/{request_id}/approve",
                "POST",
                {"expected_version": int(batch["request"]["version"])},
                status=409,
                key=str(uuid.uuid4()),
            )
            reservations = count(
                f"""SELECT COUNT(*) FROM reservation rv
                    JOIN borrow_line l ON l.line_id=rv.line_id
                    WHERE l.request_id='{request_id}';"""
            )
            state = db_request(request_id)
            lines = sql(
                f"""SELECT line_status,COUNT(*) FROM borrow_line
                    WHERE request_id='{request_id}' GROUP BY line_status;"""
            )
            if reservations != 0:
                raise AssertionError(f"ISSUE-04 request wrote {reservations} reservations")
            if state["request_status"] != "pending_approval":
                raise AssertionError(f"ISSUE-04 request state: {state}")
            if lines != "pending_review\t2":
                raise AssertionError(f"ISSUE-04 line states: {lines!r}")
            case.add(
                "result",
                {
                    "duplicate_line_id": duplicate_line,
                    "request_line_count": 2,
                    "approval_status": 409,
                    "error_code": failed.get("code"),
                    "new_reservations": reservations,
                    "request_status": state["request_status"],
                    "line_status_distribution": {"pending_review": 2},
                    "batch_conflict_count": batch.get("conflict_count"),
                },
            )

        # ------------------------------------------------------------- C1-4
        with recorder.case(
            "C1-4",
            "同实例非重叠相邻档期并发批准",
        ) as case:
            asset = new_asset(manager_a, type_id, "CAM")
            project_a, _, _ = create_project(
                lead, f"P1-{suffix}-C4A", [asset["instance_id"]], day(0), day(1)
            )
            project_b, _, _ = create_project(
                lead, f"P1-{suffix}-C4B", [asset["instance_id"]], day(2), day(3)
            )
            batch_a = batch_of(lead, project_a["project_code"])
            batch_b = batch_of(lead, project_b["project_code"])
            review_all(manager_a, batch_a)
            review_all(manager_b, batch_b)
            batch_a = batch_of(lead, project_a["project_code"])
            batch_b = batch_of(lead, project_b["project_code"])
            request_a = batch_a["request"]["request_id"]
            request_b = batch_b["request"]["request_id"]
            version_a = int(batch_a["request"]["version"])
            version_b = int(batch_b["request"]["version"])
            outcome_a, outcome_b = race_two(
                lambda: approve_once(manager_a, request_a, version_a),
                lambda: approve_once(manager_b, request_b, version_b),
            )
            for label, outcome in (("A", outcome_a), ("B", outcome_b)):
                if "exception" in outcome or outcome["status"] != 200:
                    raise AssertionError(f"adjacent approval {label}: {outcome}")
            reservations = count(
                f"""SELECT COUNT(*) FROM reservation
                    WHERE instance_id='{asset['instance_id']}'
                      AND status IN ('valid','checked_out');"""
            )
            if reservations != 2:
                raise AssertionError(f"expected 2 reservations, got {reservations}")
            states = {
                "A": db_request(request_a),
                "B": db_request(request_b),
            }
            if any(item["request_status"] != "approved" for item in states.values()):
                raise AssertionError(f"adjacent requests not approved: {states}")
            line_states = sql(
                f"""SELECT line_status,COUNT(*) FROM borrow_line
                    WHERE request_id IN ('{request_a}','{request_b}')
                    GROUP BY line_status;"""
            )
            if line_states != "ready_for_checkout\t2":
                raise AssertionError(f"adjacent line states: {line_states!r}")
            case.add(
                "result",
                {
                    "windows": {
                        "A": [day(0), day(1)],
                        "B": [day(2), day(3)],
                    },
                    "statuses": {"A": outcome_a["status"], "B": outcome_b["status"]},
                    "durations_ms": {
                        "A": outcome_a["duration_ms"],
                        "B": outcome_b["duration_ms"],
                    },
                    "valid_reservations": reservations,
                    "request_statuses": {
                        "A": states["A"]["request_status"],
                        "B": states["B"]["request_status"],
                    },
                    "line_status_distribution": {"ready_for_checkout": 2},
                },
            )

        # ------------------------------------------------------------- C1-5
        with recorder.case(
            "C1-5",
            "同项目并发提交与生成列唯一索引直测（ADR-SDD-07）",
        ) as case:
            base_asset = new_asset(manager_a, type_id, "CAM")
            project, _, _ = create_project(
                lead, f"P1-{suffix}-C5", [base_asset["instance_id"]], day(0), day(3)
            )
            batch = batch_of(lead, project["project_code"])
            review_all(manager_a, batch)
            batch = batch_of(lead, project["project_code"])
            approve(
                manager_a,
                batch["request"]["request_id"],
                int(batch["request"]["version"]),
            )
            project_code = project["project_code"]
            lead_second_session = login_as(lead_user, label="lead-second-session")
            asset_x = new_asset(manager_a, type_id, "CAM")
            asset_y = new_asset(manager_a, type_id, "CAM")
            barrier = threading.Barrier(2)

            def supplement(client: ApiClient, instance: str):
                barrier.wait(timeout=20)
                try:
                    body = client.call(
                        f"/api/projects/{project_code}/requests/supplement",
                        "POST",
                        {
                            "project_id": project_code,
                            "planned_start": day(0),
                            "planned_end": day(3),
                            "instance_ids": [instance],
                            "application_note": "PoC concurrent supplement",
                        },
                        status=(201, 409),
                        key=str(uuid.uuid4()),
                    )
                    return {
                        "status": client.last["status"],
                        "duration_ms": client.last["duration_ms"],
                        "body": body,
                    }
                except Exception as error:
                    return {"exception": f"{type(error).__name__}: {error}"}

            with ThreadPoolExecutor(max_workers=2) as pool:
                future_x = pool.submit(supplement, lead, asset_x["instance_id"])
                future_y = pool.submit(
                    supplement, lead_second_session, asset_y["instance_id"]
                )
                outcome_x = future_x.result()
                outcome_y = future_y.result()
            for label, outcome in (("X", outcome_x), ("Y", outcome_y)):
                if "exception" in outcome:
                    raise AssertionError(f"concurrent supplement {label}: {outcome}")
            statuses = sorted([outcome_x["status"], outcome_y["status"]])
            if statuses != [201, 409]:
                raise AssertionError(f"expected one 201 and one 409, got {statuses}")
            winner = outcome_x if outcome_x["status"] == 201 else outcome_y
            loser = outcome_y if winner is outcome_x else outcome_x
            winner_body = winner["body"]
            if winner_body.get("status") != "pending_approval":
                raise AssertionError(f"winner body: {winner_body}")
            if (loser["body"] or {}).get("code") != "GATE_PENDING_REQUEST":
                raise AssertionError(f"loser body: {loser['body']}")
            pending_count = count(
                f"""SELECT COUNT(*) FROM borrow_request
                    WHERE project_id='{project_code}' AND request_status='pending_approval';"""
            )
            if pending_count != 1:
                raise AssertionError(f"expected 1 pending request, got {pending_count}")
            winner_request = winner_body["request_id"]
            reject(
                manager_a,
                winner_request,
                int(winner_body["version"]),
                "PoC: keep an approved + rejected history",
            )
            history = sql(
                f"""SELECT request_status,COUNT(*) FROM borrow_request
                    WHERE project_id='{project_code}' GROUP BY request_status
                    ORDER BY request_status;"""
            )
            if "approved\t1" not in history or "rejected\t1" not in history:
                raise AssertionError(f"history does not contain approved+rejected: {history!r}")
            asset_z = new_asset(manager_a, type_id, "CAM")
            third = lead.call(
                f"/api/projects/{project_code}/requests/supplement",
                "POST",
                {
                    "project_id": project_code,
                    "planned_start": day(0),
                    "planned_end": day(3),
                    "instance_ids": [asset_z["instance_id"]],
                    "application_note": "PoC third supplement",
                },
                status=201,
                key=str(uuid.uuid4()),
            )
            pending_after_third = count(
                f"""SELECT COUNT(*) FROM borrow_request
                    WHERE project_id='{project_code}' AND request_status='pending_approval';"""
            )
            if pending_after_third != 1:
                raise AssertionError(
                    f"expected 1 pending after third supplement, got {pending_after_third}"
                )
            index_rows = sql(
                "SHOW INDEX FROM borrow_request WHERE Key_name='uq_request_project_pending';"
            )
            pending_slot_rows = sql("SHOW COLUMNS FROM borrow_request LIKE 'pending_slot';")
            direct_id = "REQ-POC-DUP-" + uuid.uuid4().hex[:10]
            direct = sql_capture(
                f"""INSERT INTO borrow_request(request_id,project_id,request_type,
                    request_status,submitted_by,version,note)
                    VALUES('{direct_id}','{project_code}','supplement','pending_approval',
                    '{lead_user['user_id']}',1,'PoC direct duplicate pending insert');"""
            )
            if direct["returncode"] == 0:
                raise AssertionError(
                    "direct INSERT of a second pending request unexpectedly succeeded"
                )
            combined_error = direct["stderr"] + "\n" + direct["stdout"]
            if "1062" not in combined_error:
                raise AssertionError(f"MySQL error does not contain 1062: {combined_error}")
            if "uq_request_project_pending" not in combined_error:
                raise AssertionError(
                    f"MySQL error does not name the unique index: {combined_error}"
                )
            pending_after_direct = count(
                f"""SELECT COUNT(*) FROM borrow_request
                    WHERE project_id='{project_code}' AND request_status='pending_approval';"""
            )
            if pending_after_direct != 1:
                raise AssertionError(
                    f"direct insert changed pending count to {pending_after_direct}"
                )
            case.add(
                "concurrent_supplement",
                {
                    "statuses": {
                        "X": outcome_x["status"],
                        "Y": outcome_y["status"],
                    },
                    "durations_ms": {
                        "X": outcome_x["duration_ms"],
                        "Y": outcome_y["duration_ms"],
                    },
                    "winner_request_id": winner_request,
                    "loser_code": (loser["body"] or {}).get("code"),
                    "pending_after_race": pending_count,
                },
            )
            case.add(
                "history_and_third_submit",
                {
                    "history_after_reject": history.splitlines(),
                    "third_supplement_status": 201,
                    "third_request_id": third["request_id"],
                    "pending_after_third": pending_after_third,
                },
            )
            case.add(
                "generated_column_index",
                {
                    "index_rows": index_rows.splitlines(),
                    "pending_slot_column": pending_slot_rows,
                },
            )
            case.add(
                "direct_insert",
                {
                    "attempted_request_id": direct_id,
                    "mysql_exit_code": direct["returncode"],
                    "mysql_error": combined_error.strip(),
                    "contains_1062": "1062" in combined_error,
                    "contains_uq_request_project_pending": (
                        "uq_request_project_pending" in combined_error
                    ),
                    "pending_after_failed_insert": pending_after_direct,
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
        print(f"PoC 1 failed: {type(error).__name__}: {error}", file=sys.stderr)
        raise
