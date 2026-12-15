# -*- coding: utf-8 -*-
"""GearFlow 本地测试数据生成器（配合 Issue #43 前端功能测试矩阵使用）。

用法（在任意目录执行均可，需已安装 Docker 且 Docker Desktop 已启动）：

    python seed.py empty --yes     # 重置为「空白基线」：3 个账号 + 11 条型号，无项目无设备
    python seed.py full  --yes     # 重置为「完整业务数据」：空白基线 + 12 个项目 + 31 台设备

注意：
  * 两种数据集都会先执行 `docker compose down -v` 清空数据库与证据卷，再重新启动后端，
    因此会删除本机已有全部数据；必须带 --yes 才会执行。
  * 三个账号（manager / sysadmin / member1）的密码都等于 backend/.env 的 BOOTSTRAP_PASSWORD。
  * 所有日期以执行脚本当天的 Asia/Shanghai 日期为基准生成，项目状态与相对日期保持固定结构。

本脚本只使用 Python 3 标准库；Windows 下请确认运行它的是 Python 3 而非 Python 2。
数据集内容与用例对应关系见同目录 README.md。
"""
import argparse
import json
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
import zlib
from datetime import datetime, timedelta, timezone
from http.cookiejar import CookieJar
from pathlib import Path

HERE = Path(__file__).resolve().parent            # 仓库根目录/test-data
BACKEND = HERE.parent / "backend"                 # 仓库根目录/backend
BASE = "http://127.0.0.1:8080"

SYSADMIN_UID = "11111111-1111-4111-8111-111111111111"
MEMBER1_UID = "22222222-2222-4222-8222-222222222222"

# 固定 UTC+8，避免 Windows 上 zoneinfo 需要额外安装 tzdata
TODAY = datetime.now(timezone(timedelta(hours=8))).date()
ASSETS = {}   # asset_code -> instance_id


def day(offset):
    return (TODAY + timedelta(days=offset)).isoformat()


# ------------------------------------------------------------------ shell / db

def read_env():
    env = {}
    for line in (BACKEND / ".env").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip()
    return env


PASSWORD = None


def load_config():
    global PASSWORD
    path = BACKEND / ".env"
    if not path.is_file():
        raise SystemExit("找不到 %s，请确认 GearFlow 仓库路径" % path)
    password = read_env().get("BOOTSTRAP_PASSWORD")
    if not password:
        raise SystemExit("%s 缺少 BOOTSTRAP_PASSWORD" % path)
    PASSWORD = password


def compose(*args):
    proc = subprocess.run(["docker", "compose", *args], cwd=str(BACKEND),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if proc.returncode != 0:
        raise RuntimeError("docker compose " + " ".join(args) + " 失败：\n" + proc.stdout)
    return proc.stdout


def sql(script):
    proc = subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "sh", "-c",
         'MYSQL_PWD="$MYSQL_PASSWORD" mysql -N -B -ugearflow gearflow'],
        cwd=str(BACKEND), input=("SET NAMES utf8mb4;\n" + script).encode("utf-8"),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise RuntimeError("SQL 执行失败：\n" + proc.stderr.decode("utf-8", "replace"))
    return proc.stdout.decode("utf-8").strip()


def reset_and_boot():
    print("[1/5] 重置数据库（docker compose down -v）…")
    compose("down", "-v")
    print("[2/5] 启动后端（docker compose up -d）…")
    compose("up", "-d")
    for _ in range(90):
        try:
            with urllib.request.urlopen(BASE + "/actuator/health", timeout=3) as resp:
                if json.load(resp).get("status") == "UP":
                    print("      后端已就绪")
                    return
        except Exception:
            pass
        time.sleep(2)
    raise RuntimeError("后端未在 180 秒内就绪，请检查 docker compose logs app")


def import_catalog_and_accounts():
    print("[3/5] 导入 11 条型号目录并创建 sysadmin / member1 …")
    script = (BACKEND / "tests" / "catalog.sql").read_text(encoding="utf-8")
    sql(script)
    sql(f"""
        INSERT INTO account(user_id,account,display_name,system_role,enabled,password_hash)
        SELECT '{SYSADMIN_UID}','sysadmin','系统管理员','system_admin',TRUE,password_hash
        FROM account WHERE account='manager';
        INSERT INTO account(user_id,account,display_name,system_role,enabled,password_hash)
        SELECT '{MEMBER1_UID}','member1','成员一','member',TRUE,password_hash
        FROM account WHERE account='manager';
    """)
    count = sql("SELECT COUNT(*) FROM equipment_type;")
    assert count == "11", "型号目录应为 11 条，实际 " + count
    accounts = sql("SELECT COUNT(*) FROM account;")
    assert accounts == "3", "账号应为 3 个（manager / sysadmin / member1），实际 " + accounts


# ------------------------------------------------------------------ tiny PNG

PURPOSE_COLORS = {
    "baseline": (86, 120, 176),
    "handover_general": (76, 150, 116),
    "inspection_general": (170, 150, 80),
    "damage_closeup": (182, 86, 86),
}


def png_bytes(color, index=0):
    width, height = 320, 240
    r, g, b = color
    shade = (index * 17) % 60 - 30
    rgb = bytes(max(0, min(255, c + shade)) for c in (r, g, b))
    stripe = bytes(max(0, min(255, c + shade + 40)) for c in (r, g, b))
    rows = []
    for y in range(height):
        base = stripe if y < 40 else rgb
        rows.append(b"\x00" + base * width)
    raw = b"".join(rows)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6))
            + chunk(b"IEND", b""))


# ------------------------------------------------------------------ HTTP client

class Client:
    def __init__(self):
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(self.jar))

    def cookie(self, name):
        for item in self.jar:
            if item.name == name:
                return item.value
        return None

    def call(self, path, method="GET", data=None, raw=None, content_type=None):
        headers = {}
        if data is not None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if content_type:
            headers["Content-Type"] = content_type
        if method not in ("GET", "HEAD", "OPTIONS"):
            token = self.cookie("XSRF-TOKEN")
            if token:
                headers["X-XSRF-TOKEN"] = token
            headers["Idempotency-Key"] = str(uuid.uuid4())
        request = urllib.request.Request(BASE + path, raw, headers, method=method)
        try:
            response = self.opener.open(request, timeout=30)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            body = response.read()
            if not (200 <= response.status < 300):
                raise RuntimeError(
                    "%s %s -> %s: %s" % (method, path, response.status,
                                         body.decode("utf-8", "replace")))
            return json.loads(body) if body else None

    def login(self, account):
        self.call("/api/auth/login", "POST", {"account": account, "password": PASSWORD})
        if not self.cookie("XSRF-TOKEN"):
            raise RuntimeError(
                "登录后未保存会话 Cookie：请确认 backend/.env 已设置 COOKIE_SECURE=false"
                "（脚本通过 http://127.0.0.1:8080 访问）")

    def upload(self, purpose, index=0):
        image = png_bytes(PURPOSE_COLORS[purpose], index)
        boundary = "gfseed"
        body = (
            ("--%s\r\nContent-Disposition: form-data; name=\"purpose\"\r\n\r\n%s\r\n"
             % (boundary, purpose)).encode("utf-8")
            + ("--%s\r\nContent-Disposition: form-data; name=\"file\"; "
               "filename=\"fixture-%s.png\"\r\nContent-Type: image/png\r\n\r\n"
               % (boundary, purpose)).encode("utf-8")
            + image + ("\r\n--%s--\r\n" % boundary).encode("utf-8"))
        meta = self.call("/api/files", "POST", raw=body,
                         content_type="multipart/form-data; boundary=" + boundary)
        return meta["evidence_id"]


# ------------------------------------------------------------------ workflow helpers

mgr = Client()
mem = Client()


def batches(code):
    # 项目详情只对项目成员开放；member1 是本数据集 12 个项目的负责人或参与成员。
    return mem.call("/api/projects/" + code)["batches"]


def batch(code):
    return batches(code)[0]


def line_of(code, asset_code):
    for line in batch(code)["lines"]:
        if line["asset"]["asset_code"] == asset_code:
            return line
    raise KeyError("%s 中找不到设备 %s" % (code, asset_code))


def add_asset(code, type_id, storage, condition, serial, note, accessories=(), index=0):
    evidence = mgr.upload("baseline", index)
    created = mgr.call("/api/assets", "POST", {
        "asset_code": code, "type_id": type_id, "storage_location": storage,
        "condition": condition, "serial_number": serial, "note": note,
        "evidence_id": evidence,
    })
    instance = created["instance_id"]
    for name, unit, qty in accessories:
        mgr.call("/api/assets/%s/accessories" % instance, "POST",
                 {"name": name, "unit": unit, "expected_qty": qty})
    ASSETS[code] = instance
    return instance


def create_project(client, name, start, end, description, asset_codes, member_ids=None):
    body = {"name": name, "planned_start": start, "planned_end": end,
            "description": description}
    if member_ids:
        body["member_ids"] = member_ids
    project = client.call("/api/projects", "POST", body)
    code = project["project_code"]
    request_id = batches(code)[0]["request"]["request_id"]
    payload = {
        "project_id": code, "request_id": request_id, "name": name,
        "planned_start": start, "planned_end": end, "description": description,
        "instance_ids": [ASSETS[a] for a in asset_codes],
        "application_note": "工作区测试数据集初始化",
    }
    if member_ids:
        payload["member_ids"] = member_ids
    client.call("/api/projects/%s/requests/initial" % code, "POST", payload)
    return code


def review_all(code):
    for line in batch(code)["lines"]:
        if line["line_status"] in ("cancelled", "awaiting_confirmation"):
            continue
        if line["review_result"] != "passed":
            mgr.call("/api/lines/%s/review" % line["line_id"], "POST",
                     {"expected_revision": line["revision"]})


def clear_review(code, asset_code):
    line = line_of(code, asset_code)
    mgr.call("/api/lines/%s/review?expected_revision=%s"
             % (line["line_id"], line["revision"]), "DELETE")


def approve(code):
    info = batch(code)["request"]
    return mgr.call("/api/requests/%s/approve" % info["request_id"], "POST",
                    {"expected_version": info["version"]})


def reject(code, reason):
    info = batch(code)["request"]
    return mgr.call("/api/requests/%s/reject" % info["request_id"], "POST",
                    {"expected_version": info["version"], "reason": reason})


def propose(code, asset_code, new_asset_code, reason):
    line = line_of(code, asset_code)
    mgr.call("/api/lines/%s/propose-change" % line["line_id"], "POST", {
        "new_instance_id": ASSETS[new_asset_code],
        "expected_revision": line["revision"], "reason": reason,
    })


def checkout(code, asset_codes, location):
    line_ids = [line_of(code, a)["line_id"] for a in asset_codes]
    evidence = mgr.upload("handover_general")
    mgr.call("/api/handovers/checkout", "POST", {
        "line_ids": line_ids,
        "proof": {"evidence_ids": [evidence], "location_description": location},
    })


def declare_return(code, asset_codes, location):
    line_ids = [line_of(code, a)["line_id"] for a in asset_codes]
    evidence = mem.upload("handover_general")
    mem.call("/api/projects/%s/return-declarations" % code, "POST", {
        "line_ids": line_ids,
        "input": {"evidence_ids": [evidence], "location_description": location},
    })


def receive(code, asset_codes):
    line_ids = [line_of(code, a)["line_id"] for a in asset_codes]
    mgr.call("/api/handovers/receive", "POST", {"line_ids": line_ids})


def inspect_intact(code, asset_code):
    line = line_of(code, asset_code)
    mgr.call("/api/lines/%s/inspect" % line["line_id"], "POST", {
        "result": "intact", "damage": None, "missing_items": [],
        "evidence_ids": [], "location_description": None,
    })


def inspect_damage(code, asset_code, severity, description, responsible_uid):
    line = line_of(code, asset_code)
    evidence = mgr.upload("damage_closeup")
    mgr.call("/api/lines/%s/inspect" % line["line_id"], "POST", {
        "result": "abnormal",
        "damage": {"severity": severity, "description": description,
                   "responsibility_kind": "user", "responsible_user_id": responsible_uid},
        "missing_items": [], "evidence_ids": [evidence],
        "location_description": None,
    })


def complete(code):
    mem.call("/api/projects/%s/complete" % code, "POST")


def archive(code):
    mgr.call("/api/projects/%s/archive" % code, "POST")


def internal_damage(asset_code, reason):
    detail = mgr.call("/api/assets/" + asset_code)["asset"]
    evidence = mgr.upload("damage_closeup")
    return mgr.call("/api/assets/%s/internal-damage" % ASSETS[asset_code], "POST", {
        "expected_version": detail["version"], "reason": reason,
        "evidence_ids": [evidence],
    })


def retire_obsolete(asset_code, reason):
    mgr.call("/api/assets/%s/retire" % ASSETS[asset_code], "POST",
             {"kind": "obsolete", "reason": reason})


def shift_project_dates(code, start_offset, end_offset):
    start = "DATE_ADD(CURDATE(),INTERVAL %d DAY)" % start_offset
    end = "DATE_ADD(CURDATE(),INTERVAL %d DAY)" % end_offset
    sql(f"""
        UPDATE project SET planned_start={start},planned_end={end} WHERE project_id='{code}';
        UPDATE borrow_line SET planned_start={start},planned_end={end}
          WHERE request_id=(SELECT request_id FROM borrow_request WHERE project_id='{code}');
        UPDATE reservation SET planned_start={start},planned_end={end} WHERE project_id='{code}';
    """)


def clear_receive_proof(code, asset_code):
    """模拟「已签收但未补录归还总体留证」（P4-05）：清掉签收记录的地点与照片。

    公开 API 只允许补录、不能清空，因此这里直接写库构造该历史状态。
    """
    line_id = line_of(code, asset_code)["line_id"]
    record_id = sql(f"""SELECT record_id FROM handover_record
        WHERE line_id='{line_id}' AND kind='receive'
        ORDER BY occurred_at DESC, record_id DESC LIMIT 1""")
    assert record_id, "未找到 %s 的签收记录" % asset_code
    sql(f"""DELETE FROM handover_evidence WHERE record_id='{record_id}';
        UPDATE handover_record SET location_description=NULL WHERE record_id='{record_id}';""")


# ------------------------------------------------------------------ datasets

def seed_empty():
    reset_and_boot()
    import_catalog_and_accounts()
    print("[4/5] 空白基线就绪：3 个账号、11 条型号，无项目、无设备")
    print("[5/5] 登录校验 …")
    mgr.login("manager")
    mem.login("member1")
    print_summary()


def seed_full():
    reset_and_boot()
    import_catalog_and_accounts()
    mgr.login("manager")
    mem.login("member1")

    print("[4/5] 写入 31 台设备 …")
    assets = [
        # (资产编号, 型号, 储位, 成色, 出厂序列号, 备注, 配件)
        ("CAM-0001", "T-CAM-A7M4", "A 柜-第 2 层-01 号格", "九成新", "SN-CAM-0001", "外观完好",
         [("电池 NP-FZ100", "块", 2), ("充电器", "个", 1)]),
        ("CAM-0002", "T-CAM-A7M4", "A 柜-第 2 层-02 号格", "八成新", "SN-CAM-0002", "外观完好",
         [("电池 NP-FZ100", "块", 1)]),
        ("CAM-0003", "T-CAM-FX3", "A 柜-第 2 层-03 号格", "七成新", "SN-CAM-0003", "外观完好", []),
        ("CAM-0004", "T-CAM-FX3", "A 柜-第 2 层-04 号格", "全新", "SN-CAM-0004", "新入库", []),
        ("CAM-0005", "T-CAM-A7M4", "A 柜-第 2 层-05 号格", "九成新", "SN-CAM-0005", "外观完好", []),
        ("CAM-0006", "T-CAM-FX3", "A 柜-第 2 层-06 号格", "九成新", "SN-CAM-0006", "外观完好", []),
        ("CAM-0007", "T-CAM-A7M4", "A 柜-第 3 层-01 号格", "九成新", "SN-CAM-0007", "外观完好", []),
        ("CAM-0008", "T-CAM-A7M4", "A 柜-第 3 层-02 号格", "九成新", "SN-CAM-0008", "外观完好", []),
        ("CAM-0009", "T-CAM-A7M4", "A 柜-第 3 层-03 号格", "九成新", "SN-CAM-0009", "外观完好", []),
        ("CAM-0010", "T-CAM-FX3", "A 柜-第 3 层-04 号格", "九成新", "SN-CAM-0010", "外观完好", []),
        ("CAM-0011", "T-CAM-A7M4", "A 柜-第 3 层-05 号格", "九成新", "SN-CAM-0011", "外观完好", []),
        ("CAM-0012", "T-CAM-A7M4", "A 柜-第 4 层-01 号格", "九成新", "SN-CAM-0012", "外观完好", []),
        ("CAM-0013", "T-CAM-A7M4", "A 柜-第 4 层-02 号格", "九成新", "SN-CAM-0013", "外观完好", []),
        ("CAM-0014", "T-CAM-A7M4", "A 柜-第 4 层-03 号格", "九成新", "SN-CAM-0014", "外观完好", []),
        ("CAM-0015", "T-CAM-R5", "A 柜-第 4 层-04 号格", "全新", "SN-CAM-0015", "外观完好", []),
        ("CAM-0016", "T-CAM-A7M4", "A 柜-第 4 层-05 号格", "八成新", "SN-CAM-0016", "外观完好",
         [("电池 NP-FZ100", "块", 2), ("充电器", "个", 1)]),
        ("CAM-0017", "T-CAM-A7M4", "A 柜-第 5 层-01 号格", "八成新", "SN-CAM-0017", "外观完好",
         [("电池 NP-FZ100", "块", 1), ("存储卡", "张", 1)]),
        ("CAM-0018", "T-CAM-A7M4", "A 柜-第 5 层-02 号格", "九成新", "SN-CAM-0018", "外观完好", []),
        ("CAM-0019", "T-CAM-R5", "A 柜-第 5 层-03 号格", "九成新", "SN-CAM-0019", "外观完好", []),
        ("CAM-0020", "T-CAM-A7M4", "A 柜-第 5 层-04 号格", "九成新", "SN-CAM-0020", "外观完好", []),
        ("LEN-0001", "T-LEN-2470", "B 柜-第 1 层-01 号格", "九成新", "SN-LEN-0001", "清晰无霉", []),
        ("LEN-0002", "T-LEN-2470", "B 柜-第 1 层-02 号格", "九成新", "SN-LEN-0002", "清晰无霉", []),
        ("LEN-0003", "T-LEN-70200", "B 柜-第 1 层-03 号格", "九成新", "SN-LEN-0003", "清晰无霉", []),
        ("LGT-0001", "T-LGT-300D", "C 柜-第 1 层-01 号格", "九成新", "SN-LGT-0001", "灯珠完好", []),
        ("LGT-0002", "T-LGT-300B", "C 柜-第 1 层-02 号格", "九成新", "SN-LGT-0002", "灯珠完好", []),
        ("AUD-0001", "T-AUD-LAV", "C 柜-第 2 层-01 号格", "九成新", "SN-AUD-0001", "收音正常", []),
        ("SUP-0001", "T-SUP-TRI", "D 柜-第 1 层-01 号格", "九成新", "SN-SUP-0001", "云台顺滑", []),
        ("SUP-0002", "T-SUP-TRI", "D 柜-第 1 层-02 号格", "九成新", "SN-SUP-0002", "云台顺滑", []),
        ("BAT-0001", "T-BAT-FZ100", "D 柜-第 2 层-01 号格", "全新", "SN-BAT-0001", "循环正常", []),
        ("BAT-0002", "T-BAT-FZ100", "D 柜-第 2 层-02 号格", "全新", "SN-BAT-0002", "循环正常", []),
        ("DAT-0001", "T-DAT-SD", "D 柜-第 3 层-01 号格", "全新", "SN-DAT-0001", "读写正常", []),
    ]
    for index, (code, type_id, storage, cond, serial, note, acc) in enumerate(assets):
        add_asset(code, type_id, storage, cond, serial, note, acc, index=index)
    assert len(ASSETS) == 31

    place = "库房前台 / B 柜-第 1 层"

    print("[5/5] 写入 12 个项目并推进到各测试状态 …")

    # PRJ-0001 毕业季宣传片：待审批，含未核查 / 已通过 / 两条待确认调配
    c1 = create_project(mem, "毕业季宣传片", day(0), day(3),
                        "毕业季主题宣传片，棚拍与外景结合", ["CAM-0005", "CAM-0006", "CAM-0007", "LEN-0001"])
    review_all(c1)
    clear_review(c1, "CAM-0005")
    propose(c1, "CAM-0007", "CAM-0008", "原实例临时送检，调配同型号备用机")
    propose(c1, "LEN-0001", "LEN-0002", "原镜头卡口松动，调配同型号镜头")

    # PRJ-0002 校庆晚会记录：待审批，全部已核查通过，可直接批准
    c2 = create_project(mem, "校庆晚会记录", day(0), day(2),
                        "校庆晚会多机位录制，需主机位与稳定支撑", ["CAM-0009", "SUP-0001"])
    review_all(c2)

    # PRJ-0003 快闪活动记录：待审批，全部已核查通过，用于驳回
    c3 = create_project(mem, "快闪活动记录", day(1), day(3),
                        "校园快闪活动记录，夜间补光需求", ["LGT-0001"])
    review_all(c3)

    # PRJ-0004 短片作业：已驳回
    c4 = create_project(mem, "短片作业", day(0), day(3),
                        "课程短片作业，需要双人无线收音", ["AUD-0001"])
    review_all(c4)
    reject(c4, "档期冲突，请调整设备清单后重提")

    # PRJ-0005 纪录片外拍：已批准待出库
    c5 = create_project(mem, "纪录片外拍", day(0), day(3),
                        "纪录片外拍，需主机位、补光与存储", ["CAM-0015", "LGT-0002", "DAT-0001"])
    review_all(c5)
    approve(c5)

    # PRJ-0006 品牌广告拍摄：活跃，CAM-0011 使用中，CAM-0013 已申请归还（待签收）
    c6 = create_project(mem, "品牌广告拍摄", day(0), day(2),
                        "品牌广告拍摄，双机位", ["CAM-0011", "CAM-0013"])
    review_all(c6)
    approve(c6)
    checkout(c6, ["CAM-0011", "CAM-0013"], place)
    declare_return(c6, ["CAM-0013"], place)
    shift_project_dates(c6, -1, 2)

    # PRJ-0007 延时摄影：活跃，已出库且超期未还
    c7 = create_project(mem, "延时摄影", day(0), day(0),
                        "城市延时摄影，单机位长时间拍摄", ["CAM-0014"])
    review_all(c7)
    approve(c7)
    checkout(c7, ["CAM-0014"], place)
    shift_project_dates(c7, -4, -1)

    # PRJ-0008 校园MV拍摄：活跃，4 件已归还签收、待验收
    c8 = create_project(mem, "校园MV拍摄", day(0), day(2),
                        "校园MV拍摄，多机位与备用机", ["CAM-0010", "CAM-0016", "CAM-0017", "CAM-0019"])
    review_all(c8)
    approve(c8)
    checkout(c8, ["CAM-0010", "CAM-0016", "CAM-0017", "CAM-0019"], place)
    declare_return(c8, ["CAM-0010", "CAM-0016", "CAM-0017", "CAM-0019"], place)
    receive(c8, ["CAM-0010", "CAM-0016", "CAM-0017", "CAM-0019"])
    clear_receive_proof(c8, "CAM-0019")   # 仅 CAM-0019 保留「已签收但未补录留证」

    # PRJ-0009 春季宣传片：已完成待归档；CAM-0001 完好验收，CAM-0002 损坏验收（定损记录）
    c9 = create_project(mem, "春季宣传片", day(0), day(2),
                        "春季校园宣传片，单机位加备用机", ["CAM-0001", "CAM-0002"])
    review_all(c9)
    approve(c9)
    checkout(c9, ["CAM-0001", "CAM-0002"], place)
    declare_return(c9, ["CAM-0001", "CAM-0002"], place)
    receive(c9, ["CAM-0001", "CAM-0002"])
    inspect_intact(c9, "CAM-0001")
    inspect_damage(c9, "CAM-0002", "minor", "机身顶部磕碰凹陷", MEMBER1_UID)
    complete(c9)

    # PRJ-0010 社团招新宣传片：已归档
    c10 = create_project(mem, "社团招新宣传片", day(0), day(2),
                         "社团招新宣传视频", ["LEN-0003"])
    review_all(c10)
    approve(c10)
    checkout(c10, ["LEN-0003"], place)
    declare_return(c10, ["LEN-0003"], place)
    receive(c10, ["LEN-0003"])
    inspect_intact(c10, "LEN-0003")
    complete(c10)
    archive(c10)

    # PRJ-0011 内部培训短片：manager 负责（BR-10），member1 为参与成员
    c11 = create_project(mgr, "内部培训短片", day(0), day(3),
                         "内部培训短片，设备库管理员兼任负责人", ["CAM-0018"],
                         member_ids=[MEMBER1_UID])

    # PRJ-0012 下月宣传片：活跃，CAM-0020 已批准待出库但登记库内损坏（受阻预约）
    c12 = create_project(mem, "下月宣传片", day(4), day(6),
                         "下月品牌宣传片，提前预约主机位", ["CAM-0020"])
    review_all(c12)
    approve(c12)
    internal_damage("CAM-0020", "盘库发现机内卡槽异常，登记待维修")

    # CAM-0003：非损坏性淘汰（已弃用）
    retire_obsolete("CAM-0003", "设备老化，快门组件磨损，不再满足拍摄需求")

    expected = [c1, c2, c3, c4, c5, c6, c7, c8, c9, c10, c11, c12]
    assert expected == ["PRJ-%04d" % i for i in range(1, 13)], expected
    verify_full(expected)
    print_summary()


def verify_full(codes):
    c1, c2, c3, c4, c5, c6, c7, c8, c9, c10, c11, c12 = codes
    # 项目状态
    status = {row.split("\t")[0]: row.split("\t")[1]
              for row in sql("SELECT project_code,project_status FROM project").splitlines() if row}
    assert status[c1] == "pending_approval" and status[c2] == "pending_approval"
    assert status[c3] == "pending_approval" and status[c4] == "rejected"
    assert status[c5] == "active" and status[c6] == "active" and status[c7] == "active"
    assert status[c8] == "active" and status[c9] == "completed"
    assert status[c10] == "archived" and status[c11] == "pending_approval" and status[c12] == "active"
    # 申请 / 明细编号与版本按创建顺序固定（与 README §3.1 一致）
    for index, code in enumerate(codes, start=1):
        assert batch(code)["request"]["request_id"] == "REQ-%04d" % index, code
    line_ids = [line["line_id"] for code in codes for line in batch(code)["lines"]]
    assert line_ids == ["LINE-%04d" % i for i in range(1, 24)], line_ids
    versions = {code: batch(code)["request"]["version"] for code in codes}
    assert versions[c1] == 4 and versions[c2] == 2 and versions[c3] == 2
    assert versions[c4] == 3 and versions[c11] == 2
    # PRJ-0001 明细状态
    lines1 = {line["asset"]["asset_code"]: line for line in batch(c1)["lines"]}
    assert lines1["CAM-0005"]["review_result"] == "unreviewed"
    assert lines1["CAM-0006"]["review_result"] == "passed"
    # 调配后明细当前实例已是新实例，原实例记录在 previous_instance_id
    assert lines1["CAM-0008"]["line_status"] == "awaiting_confirmation"
    assert lines1["CAM-0008"]["previous_instance_id"] == ASSETS["CAM-0007"]
    assert lines1["LEN-0002"]["line_status"] == "awaiting_confirmation"
    assert lines1["LEN-0002"]["previous_instance_id"] == ASSETS["LEN-0001"]
    # 设备状态
    asset_status = {row.split("\t")[0]: row.split("\t")[1]
                    for row in sql("SELECT asset_code,physical_status FROM equipment_instance").splitlines() if row}
    assert asset_status["CAM-0001"] == "available"
    assert asset_status["CAM-0002"] == "under_repair"
    assert asset_status["CAM-0003"] == "retired"
    assert asset_status["CAM-0011"] == "in_use" and asset_status["CAM-0013"] == "in_use"
    assert asset_status["CAM-0014"] == "in_use"
    for code in ("CAM-0010", "CAM-0016", "CAM-0017", "CAM-0019"):
        assert asset_status[code] == "awaiting_inspection", code
    assert asset_status["CAM-0020"] == "under_repair"
    # 受阻记录（open）
    open_rows = sql("SELECT COUNT(*) FROM reservation_disruption WHERE status='open'")
    assert open_rows == "1", "应存在 1 条待复核受阻记录，实际 " + open_rows
    # 超期未还
    overdue = sql("SELECT COUNT(*) FROM borrow_line WHERE line_status='checked_out' AND planned_end<CURDATE()")
    assert overdue == "1", "应存在 1 条超期未还明细，实际 " + overdue
    # 收件箱：member1 初始 3 条（2 条调配确认 + 1 条预约受阻）
    inbox = mem.call("/api/inbox")
    kinds = sorted(item["kind"] for item in inbox)
    assert kinds == ["change_confirmation", "change_confirmation", "reservation_disrupted"], inbox
    # 管理员总览初始计数（与 README §3.3 一致）
    overview = mgr.call("/api/admin/overview")
    expected_overview = {
        "pending_approval_projects": 4,
        "pending_approval_requests": 4,
        "checkout_today_projects": 1,
        "checkout_today_lines": 3,
        "awaiting_inspection_projects": 1,
        "awaiting_inspection_lines": 4,
        "overdue_return_projects": 1,
        "overdue_return_lines": 1,
        "open_disruptions": 1,
    }
    for key, value in expected_overview.items():
        assert int(overview[key]) == value, (key, overview[key])


def print_summary():
    print("\n================ 当前数据集摘要 ================")
    print("账号：")
    for row in sql("SELECT account,display_name,system_role,enabled FROM account ORDER BY account").splitlines():
        print("  ", row.replace("\t", " | "))
    print("型号目录条数：", sql("SELECT COUNT(*) FROM equipment_type;"))
    print("设备状态分布：")
    for row in sql("""SELECT physical_status,COUNT(*) FROM equipment_instance
                      GROUP BY physical_status ORDER BY physical_status""").splitlines():
        print("  ", row.replace("\t", " | "))
    print("项目：")
    for row in sql("""SELECT project_code,name,project_status,planned_start,planned_end
                      FROM project ORDER BY project_code""").splitlines():
        print("  ", row.replace("\t", " | "))
    print("===============================================\n")


def main():
    parser = argparse.ArgumentParser(description="GearFlow 本地测试数据生成器")
    parser.add_argument("dataset", choices=["empty", "full"])
    parser.add_argument("--yes", action="store_true",
                        help="确认清空数据库并重建（必须显式携带）")
    args = parser.parse_args()
    if not args.yes:
        print("本操作会执行 docker compose down -v，清空数据库与证据卷；确认请加 --yes")
        sys.exit(1)
    load_config()
    if args.dataset == "empty":
        seed_empty()
    else:
        seed_full()
    print("完成：%s 数据集已写入本机后端（密码均为 backend/.env 的 BOOTSTRAP_PASSWORD）。"
          % args.dataset)


if __name__ == "__main__":
    main()
