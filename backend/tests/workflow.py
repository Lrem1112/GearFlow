"""Workflow integration tests. Run only against an isolated gfaccept* Compose database.

Covers: project creation, initial submission, BR-10 avoidance, review, reallocation
confirmation, approval, checkout, return declaration/receipt, inspection, completion,
archiving, rejection/resubmission, loss closure, emergency swap, admin users/overview,
todos and AI suggestions.
"""
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path

from assets import sql, upload, write
from smoke import call, login

TODAY = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
END = (datetime.now(ZoneInfo("Asia/Shanghai")).date() + timedelta(days=3)).isoformat()


def key():
    return str(uuid.uuid4())


def add_user(account, role):
    uid = str(uuid.uuid4())
    sql(f"""INSERT INTO account(user_id,account,display_name,system_role,password_hash)
        SELECT '{uid}','{account}','{account}','{role}',password_hash
        FROM account WHERE account='manager';""")
    return uid


def login_as(account):
    return call("/api/auth/login", "POST",
                {"account": account, "password": os.environ["BOOTSTRAP_PASSWORD"]})


def new_asset(type_id):
    used = {item["asset_code"] for item in call("/api/assets")}
    prefix = "CAM" if type_id.startswith("T-CAM") else "AST"
    code = next(f"{prefix}-{i:04d}" for i in range(10000) if f"{prefix}-{i:04d}" not in used)
    body = dict(asset_code=code, type_id=type_id, storage_location="A-1",
                condition="good", serial_number=str(uuid.uuid4()), note="",
                evidence_id=upload())
    created = write("assets", body, 201)
    return created["instance_id"], created["asset_code"]


def create_project(account, name, instance_ids, code=None):
    body = {"name": name, "planned_start": TODAY, "planned_end": END,
            "description": "workflow integration"}
    project = write("projects", body, 201)
    if code:
        assert project["project_code"] == code
    detail = call("/api/projects/" + project["project_code"])
    request_id = detail["batches"][0]["request"]["request_id"]
    submitted = write(f"projects/{project['project_code']}/requests/initial", {
        "project_id": project["project_code"], "request_id": request_id,
        "name": name, "planned_start": TODAY, "planned_end": END,
        "description": "workflow integration", "instance_ids": instance_ids,
        "application_note": "integration",
    })
    assert submitted["status"] == "pending_approval"
    return project, submitted


def batch_of(project_code):
    return call("/api/projects/" + project_code)["batches"][0]


def review_all(batch):
    for line in batch["lines"]:
        if line["line_status"] not in ("cancelled", "awaiting_confirmation") \
                and line["review_result"] != "passed":
            write("lines/" + line["line_id"] + "/review",
                  {"expected_revision": line["revision"]}, 204)


def approve_current(project_code):
    batch = batch_of(project_code)
    return write("requests/" + batch["request"]["request_id"] + "/approve",
                 {"expected_version": batch["request"]["version"]}, 200)


def checked_out_line(lead_account, type_id, name):
    """Create, approve and check out a single-device project; return as manager."""
    login()
    instance, _ = new_asset(type_id)
    login_as(lead_account)
    project, _ = create_project(lead_account, name, [instance])
    login()
    batch = batch_of(project["project_code"])
    review_all(batch)
    approved = approve_current(project["project_code"])
    line = approved["lines"][0]["line_id"]
    checkout(approved, [line])
    return project, line, instance


def checkout(batch, line_ids, location="Studio A"):
    evidence = upload("handover_general")
    write("handovers/checkout", {
        "line_ids": line_ids,
        "proof": {"evidence_ids": [evidence], "location_description": location},
    }, 204)
    return evidence


def declare_return(project_code, line_ids):
    evidence = upload("handover_general")
    return write(f"projects/{project_code}/return-declarations", {
        "line_ids": line_ids,
        "input": {"evidence_ids": [evidence], "location_description": "Return shelf"},
    }, 201)


def receive_return(line_ids):
    write("handovers/receive", {"line_ids": line_ids}, 204)


def inspect_intact(line_ids):
    return write("lines/inspect-batch", {
        "line_ids": line_ids,
        "result": {"result": "intact", "damage": None, "missing_items": [],
                   "evidence_ids": [], "location_description": None},
    })


if __name__ == "__main__":
    if not os.environ.get("COMPOSE_PROJECT_NAME", "").startswith("gfaccept"):
        raise SystemExit("Use an isolated gfaccept* Compose project")

    login()
    sql(Path("tests/catalog.sql").read_text(encoding="utf8"))
    types = {item["type_id"]: item for item in call("/api/equipment-types")}
    cam = next(item for item in types.values() if item["category_code"] == "CAM")

    suffix = uuid.uuid4().hex[:6]
    lead_account = "lead" + suffix
    admin_account = "adm" + suffix
    manager_account = "mgr" + suffix
    add_user(lead_account, "member")
    add_user(admin_account, "system_admin")
    add_user(manager_account, "equipment_manager")

    # --- happy path: create -> submit -> review -> propose change -> approve ->
    # --- checkout -> return -> receive -> inspect -> complete -> archive
    login()
    a1, _ = new_asset(cam["type_id"])
    a2, _ = new_asset(cam["type_id"])
    a3, _ = new_asset(cam["type_id"])
    version_before = int(sql(
        f"SELECT version FROM equipment_instance WHERE instance_id='{a1}'"))
    login_as(lead_account)
    project, submitted = create_project(lead_account, "Happy path", [a1, a2])
    batch = batch_of(project["project_code"])
    line1, line2 = [line["line_id"] for line in batch["lines"]]

    login()
    review_all(batch)
    changed = write("lines/" + line2 + "/propose-change", {
        "new_instance_id": a3,
        "expected_revision": batch["lines"][1]["revision"],
        "reason": "original unavailable",
    }, 200)
    assert changed["line_status"] == "awaiting_confirmation"

    login_as(lead_account)
    inbox = call("/api/inbox")
    assert any(item["kind"] == "change_confirmation" and item["line_id"] == line2
               for item in inbox)
    write("confirmations/" + line2 + "/decision", {
        "decision": "accepted", "expected_revision": changed["revision"],
    }, 204)

    login()
    reviewed = batch_of(project["project_code"])
    review_all(reviewed)
    approved = approve_current(project["project_code"])
    assert approved["request"]["request_status"] == "approved"
    assert approved["request"]["request_id"] == submitted["request_id"]

    checkout(approved, [line1, line2])
    assert call("/api/projects/" + project["project_code"])["project"]["project_status"] == "active"
    assert int(sql(
        f"SELECT version FROM equipment_instance WHERE instance_id='{a1}'")) == version_before + 1

    login_as(lead_account)
    returned = declare_return(project["project_code"], [line1, line2])
    assert returned["count"] == 2

    # The project lead submits the declaration; only the warehouse manager receives it.
    write("handovers/receive", {"line_ids": [line1, line2]}, 403)
    login_as(manager_account)
    receive_return([line1, line2])
    assert int(sql(
        f"SELECT version FROM equipment_instance WHERE instance_id='{a1}'")) == version_before + 2

    login()
    inspected = inspect_intact([line1, line2])
    assert inspected["done"] == 2 and not inspected["failed"]
    assert int(sql(
        f"SELECT version FROM equipment_instance WHERE instance_id='{a1}'")) == version_before + 3
    stale = write(f"assets/{a1}/internal-damage", {
        "expected_version": version_before, "reason": "stale version", "evidence_ids": [],
    }, 409)
    assert stale["code"] == "CONFLICT_VERSION"

    login_as(lead_account)
    write(f"projects/{project['project_code']}/complete", None, 204)
    login()
    write(f"projects/{project['project_code']}/archive", None, 204)
    login_as(lead_account)
    assert call("/api/projects/" + project["project_code"])["project"]["project_status"] == "archived"

    # --- BR-10: a manager who leads the project cannot review it. Rejection and
    # --- resubmission keep the original REQ id.
    login()
    a4, _ = new_asset(cam["type_id"])
    login_as(manager_account)
    project2, submitted2 = create_project(manager_account, "BR-10 path", [a4])
    batch2 = batch_of(project2["project_code"])
    write("lines/" + batch2["lines"][0]["line_id"] + "/review",
          {"expected_revision": batch2["lines"][0]["revision"]}, 403)

    login()
    review_all(batch2)
    rejected = write("requests/" + submitted2["request_id"] + "/reject",
                     {"expected_version": batch2["request"]["version"],
                      "reason": "schedule conflict"}, 200)
    assert rejected["request"]["request_status"] == "rejected"

    login_as(manager_account)
    resubmitted = write("requests/" + submitted2["request_id"] + "/resubmit",
                        {"expected_version": rejected["request"]["version"]}, 200)
    assert resubmitted["request"]["request_id"] == submitted2["request_id"]
    assert resubmitted["request"]["request_status"] == "pending_approval"

    login()
    review_all(resubmitted)
    approved2 = approve_current(project2["project_code"])
    checkout(approved2, [approved2["lines"][0]["line_id"]])

    # --- loss closure: manager registers, lead confirms, device retires.
    line = approved2["lines"][0]["line_id"]
    closure = write("lines/" + line + "/loss-closure", {
        "project_id": project2["project_code"], "reason": "lost on location",
    }, 201)
    assert closure["status"] == "pending"
    login_as(manager_account)
    assert any(item["kind"] == "loss_confirmation" for item in call("/api/inbox"))
    write("lines/" + line + "/loss-confirmation",
          {"decision": "confirmed"}, 204)
    assert call("/api/projects/" + project2["project_code"])["batches"][0]["lines"][0]["line_status"] == "closed_lost"

    # --- emergency swap: same-SPU spare inherits the remaining booking window.
    # --- A spare-schedule conflict must leave the faulty receipt committed, and a
    # --- same-key retry after resolving it must not receive the faulty device twice.
    login()
    a5, _ = new_asset(cam["type_id"])
    a6, _ = new_asset(cam["type_id"])
    login_as(lead_account)
    project3, submitted3 = create_project(lead_account, "Swap path", [a5])
    login()
    batch3 = batch_of(project3["project_code"])
    review_all(batch3)
    approved3 = approve_current(project3["project_code"])
    faulty_line3 = approved3["lines"][0]["line_id"]
    checkout(approved3, [faulty_line3])
    swap_evidence = upload("handover_general")
    swap_body = {
        "faulty_line_id": faulty_line3,
        "spare_instance_id": a6,
        "fault_reason": "lens mount failure on location",
        "lead_confirmed": True,
        "checkout_proof": {"evidence_ids": [swap_evidence],
                           "location_description": "Studio B"},
    }
    # Seed a competing approved booking for the spare. Schedule checks join the
    # reservation through its line, request and project, so all four rows must exist.
    sql(f"""INSERT INTO project(project_id,project_code,name,creator_id,equipment_lead_id,
        planned_start,planned_end,project_status,description)
        SELECT 'conflict-project','PRJ-CONFLICT','Conflict project',user_id,user_id,
        CURRENT_DATE,CURRENT_DATE+INTERVAL 1 DAY,'active','conflict seed'
        FROM account WHERE account='manager';
        INSERT INTO borrow_request(request_id,project_id,request_type,request_status,
        submitted_by,note)
        SELECT 'conflict-request','conflict-project','supplement','approved',user_id,
        'conflict seed' FROM account WHERE account='manager';
        INSERT INTO borrow_line(line_id,request_id,instance_id,planned_start,planned_end,
        line_status)
        VALUES('conflict-line','conflict-request','{a6}',CURRENT_DATE,
        CURRENT_DATE+INTERVAL 1 DAY,'ready_for_checkout');
        INSERT INTO reservation(reservation_id,line_id,instance_id,project_id,project_code,
        project_name,lead_id,planned_start,planned_end,status)
        SELECT 'RES-CONFLICT','conflict-line','{a6}','conflict-project','PRJ-CONFLICT',
        'Conflict project',user_id,CURRENT_DATE,CURRENT_DATE+INTERVAL 1 DAY,'valid'
        FROM account WHERE account='manager';""")
    swap_key = str(uuid.uuid4())
    blocked = write("handovers/emergency-swap", swap_body, 409, key=swap_key)
    assert blocked["code"] == "GATE_CONFLICT"
    assert next(item for item in batch_of(project3["project_code"])["lines"]
                if item["line_id"] == faulty_line3)["line_status"] == "awaiting_inspection"
    assert sql(f"""SELECT COUNT(*) FROM handover_record
        WHERE line_id='{faulty_line3}' AND kind='receive'""") == "1"

    sql("""UPDATE reservation SET status='released' WHERE project_id='conflict-project';
        UPDATE borrow_line SET line_status='cancelled' WHERE line_id='conflict-line';""")
    swap = write("handovers/emergency-swap", swap_body, 200, key=swap_key)
    assert swap["faulty_line_id"] == faulty_line3
    swapped = batch_of(project3["project_code"])
    spare = next(item for item in swapped["lines"] if item["line_id"] == swap["spare_line_id"])
    assert spare["line_status"] == "checked_out"
    assert sql(f"""SELECT COUNT(*) FROM handover_record
        WHERE line_id='{faulty_line3}' AND kind='receive'""") == "1"
    assert sql(f"""SELECT COUNT(*) FROM emergency_swap
        WHERE faulty_line_id='{faulty_line3}'""") == "1"

    # --- emergency swap: spare that cannot be checked out must not roll back the
    # --- faulty receipt either; the same-key retry completes without a duplicate.
    login()
    a7, _ = new_asset(cam["type_id"])
    a8, _ = new_asset(cam["type_id"])
    login_as(lead_account)
    project4, submitted4 = create_project(lead_account, "Swap failure path", [a7])
    login()
    batch4 = batch_of(project4["project_code"])
    review_all(batch4)
    approved4 = approve_current(project4["project_code"])
    faulty_line4 = approved4["lines"][0]["line_id"]
    checkout(approved4, [faulty_line4])
    sql(f"UPDATE equipment_instance SET physical_status='under_repair' WHERE instance_id='{a8}';")
    swap_evidence4 = upload("handover_general")
    swap_body4 = {
        "faulty_line_id": faulty_line4,
        "spare_instance_id": a8,
        "fault_reason": "power failure on location",
        "lead_confirmed": True,
        "checkout_proof": {"evidence_ids": [swap_evidence4],
                           "location_description": "Studio C"},
    }
    swap_key4 = str(uuid.uuid4())
    unavailable = write("handovers/emergency-swap", swap_body4, 409, key=swap_key4)
    assert unavailable["code"] == "GATE_AVAILABILITY"
    assert next(item for item in batch_of(project4["project_code"])["lines"]
                if item["line_id"] == faulty_line4)["line_status"] == "awaiting_inspection"
    assert sql(f"""SELECT COUNT(*) FROM handover_record
        WHERE line_id='{faulty_line4}' AND kind='receive'""") == "1"

    sql(f"UPDATE equipment_instance SET physical_status='available' WHERE instance_id='{a8}';")
    swap4 = write("handovers/emergency-swap", swap_body4, 200, key=swap_key4)
    assert swap4["faulty_line_id"] == faulty_line4
    assert sql(f"""SELECT COUNT(*) FROM handover_record
        WHERE line_id='{faulty_line4}' AND kind='receive'""") == "1"

    # --- same-key retry replays the success committed with the phase-2 transaction;
    # --- a new key for the same completed line must be rejected, not replayed.
    replayed = write("handovers/emergency-swap", swap_body4, 200, key=swap_key4)
    assert replayed == swap4
    assert call.headers["X-Idempotency-Replayed"] == "true"
    assert sql(f"""SELECT COUNT(*) FROM emergency_swap
        WHERE faulty_line_id='{faulty_line4}'""") == "1"
    assert sql(f"""SELECT COUNT(*) FROM handover_record
        WHERE line_id='{faulty_line4}' AND kind='receive'""") == "1"
    assert sql(f"""SELECT COUNT(*) FROM borrow_line
        WHERE request_id=(SELECT request_id FROM borrow_line
            WHERE line_id='{faulty_line4}')""") == "2"

    different_key_body = dict(swap_body4, fault_reason="a different on-site failure")
    different_key = write("handovers/emergency-swap", different_key_body, 409, key=key())
    assert different_key["code"] == "LINE_STATE_INVALID"
    assert sql(f"""SELECT COUNT(*) FROM emergency_swap
        WHERE faulty_line_id='{faulty_line4}'""") == "1"
    assert sql(f"""SELECT COUNT(*) FROM handover_record
        WHERE line_id='{faulty_line4}' AND kind='receive'""") == "1"
    assert sql(f"""SELECT COUNT(*) FROM borrow_line
        WHERE request_id=(SELECT request_id FROM borrow_line
            WHERE line_id='{faulty_line4}')""") == "2"
    assert sql(f"""SELECT COUNT(*) FROM asset_audit
        WHERE action='emergency_swap' AND target_id='{faulty_line4}'""") == "1"

    # --- spare-only checks run after the faulty receipt: an unknown spare still
    # --- leaves the faulty device awaiting inspection and its reservation occupied.
    _, faulty_line5, faulty5 = checked_out_line(
        lead_account, cam["type_id"], "Swap missing spare")
    missing_evidence = upload("handover_general")
    missing_spare_body = {
        "faulty_line_id": faulty_line5,
        "spare_instance_id": str(uuid.uuid4()),
        "fault_reason": "spare battery missing on location",
        "lead_confirmed": True,
        "checkout_proof": {"evidence_ids": [missing_evidence],
                           "location_description": "Studio D"},
    }
    missing = write("handovers/emergency-swap", missing_spare_body, 404, key=key())
    assert missing["code"] == "NOT_FOUND"
    assert sql(f"""SELECT physical_status FROM equipment_instance
        WHERE instance_id='{faulty5}'""") == "awaiting_inspection"
    assert sql(f"""SELECT status FROM reservation
        WHERE line_id='{faulty_line5}'""") == "checked_out"
    assert sql(f"""SELECT COUNT(*) FROM handover_record
        WHERE line_id='{faulty_line5}' AND kind='receive'""") == "1"
    assert sql(f"""SELECT COUNT(*) FROM emergency_swap
        WHERE faulty_line_id='{faulty_line5}'""") == "0"

    # --- a missing checkout proof is likewise a phase-2 failure after the receipt.
    _, faulty_line6, faulty6 = checked_out_line(
        lead_account, cam["type_id"], "Swap missing proof")
    spare6, _ = new_asset(cam["type_id"])
    no_proof_body = {
        "faulty_line_id": faulty_line6,
        "spare_instance_id": spare6,
        "fault_reason": "video output died on location",
        "lead_confirmed": True,
        "checkout_proof": {"evidence_ids": [], "location_description": None},
    }
    no_proof = write("handovers/emergency-swap", no_proof_body, 422, key=key())
    assert no_proof["code"] == "GATE_EVIDENCE_REQUIRED"
    assert sql(f"""SELECT physical_status FROM equipment_instance
        WHERE instance_id='{faulty6}'""") == "awaiting_inspection"
    assert sql(f"""SELECT status FROM reservation
        WHERE line_id='{faulty_line6}'""") == "checked_out"
    assert sql(f"""SELECT COUNT(*) FROM handover_record
        WHERE line_id='{faulty_line6}' AND kind='receive'""") == "1"
    assert sql(f"""SELECT COUNT(*) FROM emergency_swap
        WHERE faulty_line_id='{faulty_line6}'""") == "0"

    # --- same-key concurrency: two simultaneous callers share one swap outcome.
    _, faulty_line7, _ = checked_out_line(
        lead_account, cam["type_id"], "Swap concurrent retry")
    spare7, _ = new_asset(cam["type_id"])
    concurrent_evidence = upload("handover_general")
    concurrent_body = {
        "faulty_line_id": faulty_line7,
        "spare_instance_id": spare7,
        "fault_reason": "monitor flicker on location",
        "lead_confirmed": True,
        "checkout_proof": {"evidence_ids": [concurrent_evidence],
                           "location_description": "Studio E"},
    }
    concurrent_key = key()

    def swap_once(_):
        return write("handovers/emergency-swap", concurrent_body, 200, key=concurrent_key)

    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(swap_once, range(2)))
    assert outcomes[0] == outcomes[1]
    assert sql(f"""SELECT COUNT(*) FROM emergency_swap
        WHERE faulty_line_id='{faulty_line7}'""") == "1"
    assert sql(f"""SELECT COUNT(*) FROM handover_record
        WHERE line_id='{faulty_line7}' AND kind='receive'""") == "1"
    assert sql(f"""SELECT COUNT(*) FROM borrow_line
        WHERE request_id=(SELECT request_id FROM borrow_line
            WHERE line_id='{faulty_line7}')""") == "2"

    # --- admin users / overview / todos
    login_as(admin_account)
    users = call("/api/admin/users")
    assert any(item["account"] == manager_account for item in users)
    created = write("admin/users", {
        "account": "nu" + suffix, "display_name": "New User",
        "system_role": "member", "password": "initial-pass-123",
    }, 201)
    assert created["account"] == "nu" + suffix
    assert sql("SELECT COUNT(*) FROM asset_audit WHERE payload LIKE '%initial-pass-123%'") == "0"
    assert sql("""SELECT COUNT(*) FROM asset_command
        WHERE action='create_account' AND result LIKE '%initial-pass-123%'""") == "0"

    auto = write("admin/users", {
        "account": "au" + suffix, "display_name": "Auto User", "system_role": "member",
    }, 201)
    generated = auto["initial_password"]
    assert generated
    assert sql(f"SELECT COUNT(*) FROM asset_audit WHERE payload LIKE '%{generated}%'") == "0"
    assert sql(f"""SELECT COUNT(*) FROM asset_command
        WHERE action='create_account' AND result LIKE '%{generated}%'""") == "0"

    write("admin/users/" + created["user_id"], {
        "account": created["account"], "display_name": "Renamed",
        "system_role": "member", "enabled": True, "password": "updated-pass-456",
    }, 200, "PUT")
    assert sql("SELECT COUNT(*) FROM asset_audit WHERE payload LIKE '%updated-pass-456%'") == "0"
    assert sql("""SELECT COUNT(*) FROM asset_command
        WHERE action='update_account' AND result LIKE '%updated-pass-456%'""") == "0"

    mgr_created = write("admin/users", {
        "account": "em" + suffix, "display_name": "Equipment Manager",
        "system_role": "equipment_manager", "password": "manager-pass-789",
    }, 201)
    assert mgr_created["system_role"] == "equipment_manager"

    promoted = write("admin/users/" + created["user_id"], {
        "account": created["account"], "display_name": "Promoted Manager",
        "system_role": "equipment_manager", "enabled": True,
    }, 200, "PUT")
    assert promoted["system_role"] == "equipment_manager"

    write("admin/users", {
        "account": "bad" + suffix, "display_name": "Bad Role",
        "system_role": "invalid_role", "password": "invalid-pass-123",
    }, 400)

    login()
    overview = call("/api/admin/overview")
    assert overview["open_disruptions"] >= 0 and overview["computed_at"].endswith("+08:00")
    todos = call("/api/admin/todos?kind=awaiting_inspection&limit=10")
    assert todos["kind"] == "awaiting_inspection" and "items" in todos

    # --- AI suggestions: a client-supplied key is required; without one the gateway refuses.
    login_as(lead_account)
    refused = call("/api/ai/suggestions", "POST", {
        "description": "夜景访谈拍摄，需要稳定三脚架",
    }, 400)
    assert refused["code"] == "AI_KEY_REQUIRED"

    # --- system_admin is refused outright (CR-16: admins cannot act as equipment lead).
    login_as(admin_account)
    admin_refused = call("/api/ai/suggestions", "POST", {
        "description": "夜景访谈拍摄，需要稳定三脚架",
        "api_key": "sk-demo-not-real",
    }, 403)
    assert admin_refused["code"] == "FORBIDDEN"

    # --- A fresh draft project owned by the lead (write keeps it draft, no submit).
    login_as(lead_account)
    draft = write("projects", {
        "name": "AI draft", "planned_start": TODAY, "planned_end": END,
        "description": "ai suggestion",
    }, 201)
    draft_code = draft["project_code"]

    # --- BYOK base_url is constrained to an HTTPS allowlist (SSRF guard): private host refused.
    blocked = call("/api/ai/suggestions", "POST", {
        "description": "夜景访谈拍摄，需要稳定三脚架",
        "project_id": draft_code,
        "api_key": "sk-demo-not-real",
        "base_url": "http://127.0.0.1:9",
    }, 400)
    assert blocked["code"] == "FORM_INVALID"

    # --- base_url with userinfo / query / non-standard port is refused.
    for bad_url in ("https://user@api.deepseek.com", "https://api.deepseek.com:8443",
                    "https://api.deepseek.com?x=1"):
        invalid = call("/api/ai/suggestions", "POST", {
            "description": "夜景访谈拍摄，需要稳定三脚架",
            "project_id": draft_code,
            "api_key": "sk-demo-not-real",
            "base_url": bad_url,
        }, 400)
        assert invalid["code"] == "FORM_INVALID", bad_url

    # --- Only the equipment lead of a named project may request AI: a manager is refused.
    login()
    forbidden = call("/api/ai/suggestions", "POST", {
        "description": "夜景访谈拍摄，需要稳定三脚架",
        "project_id": draft_code,
        "api_key": "sk-demo-not-real",
    }, 403)
    assert forbidden["code"] == "FORBIDDEN"

    # --- A lead on a terminal project is gated out (happy-path project is archived).
    login_as(lead_account)
    not_editable = call("/api/ai/suggestions", "POST", {
        "description": "夜景访谈拍摄，需要稳定三脚架",
        "project_id": project["project_code"],
        "api_key": "sk-demo-not-real",
    }, 409)
    assert not_editable["code"] == "PROJECT_STATE_INVALID"

    # --- With a real key set, the lead can request suggestions (LLM or deterministic
    # --- fallback). Skipped when AI_API_KEY is unset to avoid hitting the public model.
    if os.environ.get("AI_API_KEY"):
        login_as(lead_account)
        # Draft project form (project_id present).
        suggestion = call("/api/ai/suggestions", "POST", {
            "description": "夜景访谈拍摄，需要稳定三脚架",
            "project_id": draft_code,
            "api_key": os.environ["AI_API_KEY"],
        })
        assert isinstance(suggestion["degraded"], bool)
        assert isinstance(suggestion["suggestions"], list)
        catalog_ids = {item["type_id"] for item in call("/api/equipment-types")}
        required = {"suggestion_id", "type_id", "type_name", "category_code",
                    "quantity", "reason", "matched"}
        for item in suggestion["suggestions"]:
            assert required <= set(item)
            assert item["category_code"] in {"CAM", "LEN", "LGT", "AUD", "SUP", "BAT", "DAT"}
            assert isinstance(item["quantity"], int) and 1 <= item["quantity"] <= 8
            if item["matched"]:
                assert item["type_id"] in catalog_ids
        if suggestion["degraded"]:
            assert suggestion.get("degrade_reason")

        # New-project form (project_id omitted) is allowed for a non-admin lead.
        fresh = call("/api/ai/suggestions", "POST", {
            "description": "夜景访谈拍摄，需要稳定三脚架",
            "api_key": os.environ["AI_API_KEY"],
        })
        assert isinstance(fresh["degraded"], bool)
        assert isinstance(fresh["suggestions"], list)

    print("Workflow integration tests passed")
