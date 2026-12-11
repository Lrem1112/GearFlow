"""Workflow integration tests. Run only against an isolated gfaccept* Compose database.

Covers: project creation, initial submission, BR-10 avoidance, review, reallocation
confirmation, approval, checkout, return declaration/receipt, inspection, completion,
archiving, rejection/resubmission, loss closure, emergency swap, admin users/overview,
todos and AI suggestions.
"""
import os
import uuid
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


def checkout(batch, line_ids, location="Studio A"):
    evidence = upload("handover_general")
    write("handovers/checkout", {
        "line_ids": line_ids,
        "proof": {"evidence_ids": [evidence], "location_description": location},
    }, 204)
    return evidence


def return_all(project_code, line_ids):
    evidence = upload("handover_general")
    result = write(f"projects/{project_code}/return-declarations", {
        "line_ids": line_ids,
        "input": {"evidence_ids": [evidence], "location_description": "Return shelf"},
    }, 201)
    write("handovers/receive", {"line_ids": line_ids}, 204)
    return result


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

    login_as(lead_account)
    returned = return_all(project["project_code"], [line1, line2])
    assert returned["count"] == 2

    login()
    inspected = inspect_intact([line1, line2])
    assert inspected["done"] == 2 and not inspected["failed"]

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
    login()
    a5, _ = new_asset(cam["type_id"])
    a6, _ = new_asset(cam["type_id"])
    login_as(lead_account)
    project3, submitted3 = create_project(lead_account, "Swap path", [a5])
    login()
    batch3 = batch_of(project3["project_code"])
    review_all(batch3)
    approved3 = approve_current(project3["project_code"])
    checkout(approved3, [approved3["lines"][0]["line_id"]])
    swap_evidence = upload("handover_general")
    swap = write("handovers/emergency-swap", {
        "faulty_line_id": approved3["lines"][0]["line_id"],
        "spare_instance_id": a6,
        "fault_reason": "lens mount failure on location",
        "lead_confirmed": True,
        "checkout_proof": {"evidence_ids": [swap_evidence],
                           "location_description": "Studio B"},
    }, 200)
    assert swap["faulty_line_id"] == approved3["lines"][0]["line_id"]
    swapped = batch_of(project3["project_code"])
    spare = next(item for item in swapped["lines"] if item["line_id"] == swap["spare_line_id"])
    assert spare["line_status"] == "checked_out"

    # --- admin users / overview / todos
    login_as(admin_account)
    users = call("/api/admin/users")
    assert any(item["account"] == manager_account for item in users)
    created = write("admin/users", {
        "account": "nu" + suffix, "display_name": "New User",
        "system_role": "member", "password": "initial-pass-123",
    }, 201)
    assert created["account"] == "nu" + suffix
    write("admin/users/" + created["user_id"], {
        "account": created["account"], "display_name": "Renamed",
        "system_role": "member", "enabled": True,
    }, 200, "PUT")

    login()
    overview = call("/api/admin/overview")
    assert overview["open_disruptions"] >= 0 and overview["computed_at"].endswith("+08:00")
    todos = call("/api/admin/todos?kind=awaiting_inspection&limit=10")
    assert todos["kind"] == "awaiting_inspection" and "items" in todos

    # --- AI suggestions resolve against the catalogue only.
    login_as(lead_account)
    suggestion = call("/api/ai/suggestions", "POST", {
        "description": "夜景访谈拍摄，需要稳定三脚架",
    })
    assert suggestion["degraded"] is False
    assert all(item["matched"] for item in suggestion["suggestions"])

    print("Workflow integration tests passed")
