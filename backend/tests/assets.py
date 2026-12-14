"""Use only with an isolated Compose test database. Run from backend/."""
import base64
import json
import os
import subprocess
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from smoke import call, client, cookies, login


def sql(script):
    return subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "sh", "-c",
         'MYSQL_PWD="$MYSQL_PASSWORD" mysql -N -B -ugearflow gearflow'],
        input=script.encode(), stdout=subprocess.PIPE, check=True
    ).stdout.decode().strip()


def upload(purpose="baseline"):
    image = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
    body = (b'--gf\r\nContent-Disposition: form-data; name="purpose"\r\n\r\n' + purpose.encode()
            + b'\r\n--gf\r\nContent-Disposition: form-data; name="file"; filename="x.png"\r\n'
              b'Content-Type: image/png\r\n\r\n' + image + b'\r\n--gf--\r\n')
    headers = {"Content-Type": "multipart/form-data; boundary=gf",
               "X-XSRF-TOKEN": next(c.value for c in cookies if c.name == "XSRF-TOKEN")}
    with client.open(urllib.request.Request("http://127.0.0.1:8080/api/files", body, headers)) as response:
        assert response.status == 201
        meta = json.load(response)
    with client.open("http://127.0.0.1:8080" + meta["object_reference"]) as response:
        assert response.read() == image
    return meta["evidence_id"]


def write(path, body=None, status=200, method="POST", key=None):
    return call("/api/" + path, method, body, status, key=key or str(uuid.uuid4()))


if __name__ == "__main__":
    if not os.environ.get("COMPOSE_PROJECT_NAME", "").startswith("gfaccept"):
        raise SystemExit("Use an isolated gfaccept* Compose project")
    login()
    sql(Path("tests/catalog.sql").read_text(encoding="utf8"))
    types = {t["type_id"]: t for t in call("/api/equipment-types")}
    cam = types["T-CAM-A7M4"]
    specs = {"structured_specs": cam["structured_specs"], "expected_revision": cam["spec_revision"]}
    route = "equipment-types/T-CAM-A7M4/specs"
    write(route, {"structured_specs": {"kind": "BAT"}}, 422, "PUT")
    assert write(route, specs, 200, "PUT")["spec_revision"] == cam["spec_revision"] + 1
    assert write(route, specs, 409, "PUT")["code"] == "CONFLICT_VERSION"
    pair = {"camera_type_id": cam["type_id"], "target_type_id": "T-LEN-2470"}
    assert write("compatibility/check", pair)["status"] == "match"
    pair["required_video_mode"] = {"width_px": 3840, "height_px": 2160, "fps": 120}
    assert write("compatibility/check", pair)["status"] == "mismatch"
    pair["camera_type_id"] = "T-CAM-R5"
    pair["required_video_mode"]["fps"] = 240
    assert write("compatibility/check", pair)["status"] == "unknown"

    used = {item["asset_code"] for item in call("/api/assets")}
    code = next(f"CAM-{i:04d}" for i in range(10000) if f"CAM-{i:04d}" not in used)
    asset = dict(asset_code=code, type_id=cam["type_id"], storage_location="A",
                 condition="good", serial_number=str(uuid.uuid4()), note="")
    write("assets", asset, 422)
    asset["evidence_id"] = upload()
    key = str(uuid.uuid4())
    created = write("assets", asset, 201, key=key)
    assert write("assets", dict(reversed(list(asset.items()))), 201, key=key) == created
    assert call.headers["X-Idempotency-Replayed"] == "true"
    assert write("assets", dict(asset, note="other"), 409, key=key)["code"] == "IDEMPOTENCY_CONFLICT"
    assert created in call("/api/assets")
    instance = str(uuid.UUID(created["instance_id"]))
    path = "assets/" + instance
    write(path + "/baseline", {"evidence_id": asset["evidence_id"]}, 422, "PUT")
    write(path + "/baseline", {"evidence_id": upload()}, 200, "PUT")
    part = dict(name="battery", unit="pc", expected_qty=1)
    accessory = write(path + "/accessories", part, 201)
    item = "accessories/" + accessory["accessory_id"]
    write(item, dict(part, expected_qty=0), 400, "PUT")
    write(item, dict(part, expected_qty=2), 200, "PUT")
    assert call("/api/assets/" + code)["accessories"][0]["expected_qty"] == 2
    write(item, None, 204, "DELETE")

    sql(f"""INSERT INTO reservation(reservation_id,line_id,instance_id,project_id,project_code,
        project_name,lead_id,planned_start,planned_end,status)
        SELECT UUID(),UUID(),'{instance}','{instance}','PRJ-0001','Test',user_id,
        CURRENT_DATE,CURRENT_DATE+INTERVAL 2 DAY,'valid' FROM account WHERE account='manager';""")
    damage = dict(expected_version=2, reason="broken", evidence_ids=[upload("damage_closeup")])
    write(path + "/internal-damage", dict(damage, expected_version=1), 409)
    with ThreadPoolExecutor(2) as pool:
        def compete(_):
            try:
                return write(path + "/internal-damage", damage)["asset"]["physical_status"]
            except AssertionError as error:
                assert error.args[0][1] == 409 and b"CONFLICT_VERSION" in error.args[0][2], error
                return "conflict"
        assert sorted(pool.map(compete, range(2))) == ["conflict", "under_repair"]
    query = "/api/disruptions?status=open&project_id=" + instance
    blocked, = call(query)
    recovery = "disruptions/" + blocked["disruption_id"] + "/review-recovery"
    write(recovery, None, 409)
    write(path + "/complete-repair", {"note": "fixed"}, 204)
    assert call(query) == [blocked]
    sql(f"""INSERT INTO reservation(reservation_id,line_id,instance_id,project_id,project_code,
        project_name,lead_id,planned_start,planned_end,status)
        SELECT UUID(),UUID(),'{instance}','other','PRJ-0002','Test',user_id,
        CURRENT_DATE+INTERVAL 2 DAY,CURRENT_DATE+INTERVAL 3 DAY,'valid' FROM account WHERE account='manager';""")
    assert write(recovery, None, 409)["code"] == "GATE_CONFLICT"
    sql(f"UPDATE reservation SET status='released' WHERE instance_id='{instance}' AND project_id='other';")
    sql(f"""UPDATE reservation SET planned_start=CURRENT_DATE-INTERVAL 2 DAY,
        planned_end=CURRENT_DATE-INTERVAL 1 DAY WHERE project_id='{instance}';""")
    assert write(recovery, None, 422)["code"] == "OUT_OF_BOOKING_WINDOW"
    sql(f"""UPDATE reservation SET planned_start=CURRENT_DATE,
        planned_end=CURRENT_DATE+INTERVAL 2 DAY WHERE project_id='{instance}';""")
    assert write(recovery)["status"] == "recovered"
    assert call(query) == []
    write(path + "/retire", {"kind": "damage_scrap", "reason": "broken"}, 409)
    write(path + "/retire", {"kind": "obsolete", "reason": "old"}, 204)
    assert call(query)[0]["trigger_event_type"] == "retire"
    assert call("/api/assets/" + code)["asset"]["physical_status"] == "retired"
    assert sql(f"SELECT COUNT(*) FROM disruption_inbox WHERE project_id='{instance}'") == "1"
    # Re-check role and enabled flag on each request, even with an existing session.
    test_id = str(uuid.uuid4())
    sql(f"""INSERT INTO account(user_id,account,display_name,system_role,password_hash)
        SELECT '{test_id}','{test_id}','Test member','member',password_hash FROM account WHERE account='manager';""")
    try:
        call("/api/auth/login", "POST", {"account": test_id, "password": os.environ["BOOTSTRAP_PASSWORD"]})
        assert write("assets", asset, 403)["code"] == "FORBIDDEN"
        assert not call("/api/assets/" + code)["audit"]
        call("/api/files/" + asset["evidence_id"], status=403)
        sql(f"UPDATE account SET enabled=0 WHERE user_id='{test_id}'")
        assert call("/api/auth/me", status=403)["code"] == "AUTH_ACCOUNT_DISABLED"
    finally:
        sql(f"DELETE FROM account WHERE user_id='{test_id}'")
    print("Asset integration tests passed")
