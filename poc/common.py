"""GearFlow PoC 1-4 shared harness.

Python 3 standard library only.  The module intentionally keeps every HTTP
session independent so that concurrency PoCs can race real server-side locks
instead of accidentally serialising on a shared cookie jar.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import platform
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import zlib
from datetime import date, datetime, timedelta, timezone
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any, Iterable


BASE_URL = os.environ.get("GF_POC_BASE_URL", "http://127.0.0.1:8080").rstrip("/")
COMPOSE_PROJECT = os.environ.get("COMPOSE_PROJECT_NAME", "gfpoc")
BOOTSTRAP_PASSWORD = os.environ.get("BOOTSTRAP_PASSWORD", "")
REPO_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = Path(__file__).resolve().parent / "results"
SHANGHAI = timezone(timedelta(hours=8))

def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _redact_for_error(value: Any) -> Any:
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if (
                any(word in lowered for word in ("password", "secret", "cookie", "session"))
                and isinstance(item, str)
            ):
                out[key] = "[REDACTED]"
            else:
                out[key] = _redact_for_error(item)
        return out
    if isinstance(value, list):
        return [_redact_for_error(item) for item in value]
    return value


class ApiClient:
    """One independent browser session (cookie jar + CSRF token)."""

    def __init__(self, base_url: str = BASE_URL, label: str = "") -> None:
        self.base_url = base_url.rstrip("/")
        self.label = label
        self.cookies = CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(self.cookies),
        )
        self._lock = threading.RLock()
        self.history: list[dict[str, Any]] = []
        self.last: dict[str, Any] = {}

    # ------------------------------------------------------------- transport

    def _csrf_token(self) -> str | None:
        with self._lock:
            for cookie in self.cookies:
                if cookie.name == "XSRF-TOKEN":
                    return cookie.value
        return None

    def _safe_headers(self, headers: Any) -> dict[str, str]:
        out: dict[str, str] = {}
        for key, value in headers.items():
            lowered = key.lower()
            if lowered in {"set-cookie", "cookie", "authorization"}:
                continue
            out[key] = value
        return out

    def _perform(
        self,
        path: str,
        method: str,
        body: bytes | None,
        headers: dict[str, str],
        status: int | Iterable[int] | None,
        parse_json: bool,
    ) -> Any:
        if not path.startswith("/"):
            path = "/" + path
        url = self.base_url + path
        request = urllib.request.Request(url, body, headers, method=method)
        started = time.perf_counter()
        try:
            response = self.opener.open(request, timeout=60)
        except urllib.error.HTTPError as error:
            response = error
        except urllib.error.URLError as error:
            raise AssertionError(f"{method} {path} transport error: {error}") from error
        with response:
            raw = response.read()
            actual = int(response.status)
            safe_headers = self._safe_headers(response.headers)
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        digest = sha256_hex(raw)
        replayed = safe_headers.get("X-Idempotency-Replayed", "").lower() == "true"
        meta = {
            "method": method,
            "path": path,
            "status": actual,
            "duration_ms": elapsed_ms,
            "bytes": len(raw),
            "sha256": digest,
            "headers": safe_headers,
            "replayed": replayed,
        }
        with self._lock:
            self.last = meta
            self.history.append(dict(meta))

        expected: set[int] | None
        if status is None:
            expected = None
        elif isinstance(status, int):
            expected = {status}
        else:
            expected = {int(item) for item in status}
        if expected is not None and actual not in expected:
            parsed: Any = None
            if raw:
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    parsed = raw.decode("utf-8", "replace")[:1000]
            raise AssertionError(
                f"{method} {path}: expected {sorted(expected)}, got {actual}; "
                f"body={json.dumps(_redact_for_error(parsed), ensure_ascii=False)[:2000]}"
            )

        if not parse_json:
            return raw
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise AssertionError(
                f"{method} {path}: response is not JSON (status {actual})"
            ) from error

    def call(
        self,
        path: str,
        method: str = "GET",
        data: Any = None,
        status: int | Iterable[int] | None = 200,
        csrf: bool = True,
        key: str | None = None,
    ) -> Any:
        headers = {"Accept": "application/json"}
        body = None
        if data is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if csrf:
            token = self._csrf_token()
            if token:
                headers["X-XSRF-TOKEN"] = token
        if key:
            headers["Idempotency-Key"] = key
        with self._lock:
            return self._perform(path, method, body, headers, status, True)

    def upload(
        self,
        purpose: str,
        raw_bytes: bytes,
        filename: str = "poc.png",
        content_type: str = "image/png",
        status: int | Iterable[int] | None = 201,
    ) -> Any:
        boundary = "----GearFlowPoc" + uuid.uuid4().hex
        body = bytearray()
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(b'Content-Disposition: form-data; name="purpose"\r\n\r\n')
        body.extend(purpose.encode("utf-8"))
        body.extend(b"\r\n")
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode()
        )
        body.extend(f"Content-Type: {content_type}\r\n\r\n".encode())
        body.extend(raw_bytes)
        body.extend(b"\r\n")
        body.extend(f"--{boundary}--\r\n".encode())
        headers = {
            "Accept": "application/json",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        }
        token = self._csrf_token()
        if token:
            headers["X-XSRF-TOKEN"] = token
        with self._lock:
            return self._perform("/api/files", "POST", bytes(body), headers, status, True)

    def download(self, path: str, status: int | Iterable[int] | None = 200) -> bytes:
        headers = {"Accept": "*/*"}
        with self._lock:
            return self._perform(path, "GET", None, headers, status, False)

    def login(self, account: str, password: str | None = None) -> dict[str, Any]:
        if password is None:
            password = BOOTSTRAP_PASSWORD
        if not password:
            raise RuntimeError("BOOTSTRAP_PASSWORD is not set")
        return self.call(
            "/api/auth/login",
            "POST",
            {"account": account, "password": password},
            status=200,
            csrf=False,
        )


# --------------------------------------------------------------------- shell


def _compose_args(compose_project: str | None = None) -> list[str]:
    return ["docker", "compose", "-p", compose_project or COMPOSE_PROJECT]


def sql(script: str, compose_project: str | None = None, check: bool = True) -> str:
    """Run SQL inside the Compose db service using the container's own password."""

    command = _compose_args(compose_project) + [
        "exec",
        "-T",
        "db",
        "sh",
        "-c",
        'MYSQL_PWD="$MYSQL_PASSWORD" mysql -N -B -ugearflow gearflow',
    ]
    completed = subprocess.run(
        command,
        input=script.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    stdout = completed.stdout.decode("utf-8", "replace").strip()
    stderr = completed.stderr.decode("utf-8", "replace").strip()
    if check and completed.returncode != 0:
        raise RuntimeError(
            f"SQL failed (exit {completed.returncode}): {stderr or stdout}"
        )
    return stdout


def sql_capture(script: str, compose_project: str | None = None) -> dict[str, Any]:
    """Run SQL and return the real exit code/stdout/stderr without raising."""

    command = _compose_args(compose_project) + [
        "exec",
        "-T",
        "db",
        "sh",
        "-c",
        'MYSQL_PWD="$MYSQL_PASSWORD" mysql -N -B -ugearflow gearflow',
    ]
    completed = subprocess.run(
        command,
        input=script.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return {
        "returncode": completed.returncode,
        "stdout": completed.stdout.decode("utf-8", "replace").strip(),
        "stderr": completed.stderr.decode("utf-8", "replace").strip(),
    }


def compose_exec(
    service: str, command: str, compose_project: str | None = None
) -> str:
    args = _compose_args(compose_project) + [
        "exec",
        "-T",
        service,
        "sh",
        "-c",
        command,
    ]
    completed = subprocess.run(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    stdout = completed.stdout.decode("utf-8", "replace").strip()
    stderr = completed.stderr.decode("utf-8", "replace").strip()
    if completed.returncode != 0:
        raise RuntimeError(
            f"compose exec {service} failed (exit {completed.returncode}): "
            f"{stderr or stdout}"
        )
    return stdout


def evidence_file_count(compose_project: str | None = None) -> int:
    output = compose_exec(
        "backend",
        "ls -1A /app/private-evidence 2>/dev/null | wc -l",
        compose_project,
    )
    return int(output.strip() or "0")


def scalar(script: str, compose_project: str | None = None) -> str:
    output = sql(script, compose_project)
    if "\n" in output:
        raise AssertionError(f"expected one row, got: {output[:500]}")
    return output


def count(script: str, compose_project: str | None = None) -> int:
    return int(scalar(script, compose_project))


def db_today(compose_project: str | None = None) -> date:
    return date.fromisoformat(scalar("SELECT CURRENT_DATE", compose_project))


def day(offset: int, compose_project: str | None = None) -> str:
    return (db_today(compose_project) + timedelta(days=offset)).isoformat()


# ---------------------------------------------------------------------- PNG


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def png_bytes(width: int = 1, height: int = 1, target_size: int | None = None) -> bytes:
    """Create a real, ImageIO-readable grayscale PNG, optionally padded to size."""

    if width < 1 or height < 1:
        raise ValueError("width and height must be positive")
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # filter type 0
        for x in range(width):
            raw.append((x * 17 + y * 31 + 7) % 256)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    base = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + _png_chunk(b"IEND", b"")
    )
    if target_size is not None and target_size > len(base):
        prefix = b"Comment\x00"
        padding = target_size - len(base) - 12 - len(prefix)
        if padding > 0:
            text_chunk = _png_chunk(b"tEXt", prefix + b"A" * padding)
            base = base[:-12] + text_chunk + base[-12:]
    return base


def text_png_bytes() -> bytes:
    return ("this is not a PNG image, only text pretending to be one.\n" * 8).encode()


def truncated_png_bytes() -> bytes:
    return png_bytes()[:40]


def oversize_png_bytes() -> bytes:
    return png_bytes(2, 2, 5 * 1024 * 1024 + 200 * 1024)


# ------------------------------------------------------------------ workflow


def init_catalog(compose_project: str | None = None) -> None:
    script = (REPO_ROOT / "backend" / "tests" / "catalog.sql").read_text(encoding="utf-8")
    sql(script, compose_project)


def new_user(
    role: str,
    prefix: str,
    compose_project: str | None = None,
) -> dict[str, Any]:
    """Create an account with the bootstrap manager's password hash (never logged)."""

    if role not in {"member", "equipment_manager", "system_admin"}:
        raise ValueError(role)
    suffix = uuid.uuid4().hex[:8]
    account = (prefix + suffix).lower()
    if not (2 <= len(account) <= 20 and account.isalnum()):
        raise ValueError(f"bad account {account!r}")
    user_id = str(uuid.uuid4())
    display = f"PoC {role} {suffix}"
    sql(
        f"""INSERT INTO account(user_id,account,display_name,system_role,password_hash)
            SELECT '{user_id}','{account}','{display}','{role}',password_hash
            FROM account WHERE account='manager';""",
        compose_project,
    )
    return {
        "user_id": user_id,
        "account": account,
        "display_name": display,
        "system_role": role,
    }


def login_as(
    user: dict[str, Any],
    password: str | None = None,
    label: str | None = None,
) -> ApiClient:
    client = ApiClient(label=label or user["account"])
    me = client.login(user["account"], password)
    if me["user_id"] != user["user_id"]:
        raise AssertionError("login returned a different user")
    return client


def new_asset(
    manager: ApiClient,
    type_id: str,
    prefix: str = "CAM",
    compose_project: str | None = None,
) -> dict[str, Any]:
    used = {item["asset_code"] for item in manager.call("/api/assets")}
    code = next(
        f"{prefix}-{number:04d}"
        for number in range(10000)
        if f"{prefix}-{number:04d}" not in used
    )
    baseline = manager.upload("baseline", png_bytes(8, 8), "baseline.png", "image/png", 201)
    created = manager.call(
        "/api/assets",
        "POST",
        {
            "asset_code": code,
            "type_id": type_id,
            "storage_location": "POC-A1",
            "condition": "good",
            "serial_number": str(uuid.uuid4()),
            "note": "PoC asset",
            "evidence_id": baseline["evidence_id"],
        },
        status=201,
        key=str(uuid.uuid4()),
    )
    return {
        "instance_id": created["instance_id"],
        "asset_code": created["asset_code"],
        "baseline_id": baseline["evidence_id"],
        "asset": created,
    }


def create_project(
    lead: ApiClient,
    name: str,
    instance_ids: list[str],
    start: str,
    end: str,
    member_ids: list[str] | None = None,
    equipment_lead_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    body: dict[str, Any] = {
        "name": name[:40],
        "planned_start": start,
        "planned_end": end,
        "description": "PoC verification project",
    }
    if member_ids:
        body["member_ids"] = member_ids
    if equipment_lead_id:
        body["equipment_lead_id"] = equipment_lead_id
    project = lead.call(
        "/api/projects", "POST", body, status=201, key=str(uuid.uuid4())
    )
    code = project["project_code"]
    detail = lead.call("/api/projects/" + code)
    drafts = [
        batch
        for batch in detail["batches"]
        if batch["request"]["request_status"] == "draft"
    ]
    if not drafts:
        raise AssertionError("project has no draft request")
    request_id = drafts[0]["request"]["request_id"]
    submitted = lead.call(
        f"/api/projects/{code}/requests/initial",
        "POST",
        {
            "project_id": code,
            "request_id": request_id,
            "name": body["name"],
            "planned_start": start,
            "planned_end": end,
            "description": body["description"],
            "instance_ids": instance_ids,
            "application_note": "PoC verification",
        },
        status=200,
        key=str(uuid.uuid4()),
    )
    detail = lead.call("/api/projects/" + code)
    return project, submitted, detail


def batch_of(
    client: ApiClient,
    project_code: str,
    request_id: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    detail = client.call("/api/projects/" + project_code)
    for batch in detail["batches"]:
        request = batch["request"]
        if request_id is not None and request["request_id"] != request_id:
            continue
        if status is not None and request["request_status"] != status:
            continue
        return batch
    raise AssertionError(
        f"batch not found in {project_code} (request_id={request_id}, status={status})"
    )


def review_line(manager: ApiClient, line: dict[str, Any]) -> None:
    manager.call(
        f"/api/lines/{line['line_id']}/review",
        "POST",
        {"expected_revision": line["revision"]},
        status=204,
        key=str(uuid.uuid4()),
    )


def review_all(manager: ApiClient, batch: dict[str, Any]) -> None:
    for line in batch["lines"]:
        if line["line_status"] == "cancelled":
            continue
        if line.get("review_result") == "passed":
            continue
        if line["line_status"] == "awaiting_confirmation":
            continue
        review_line(manager, line)


def approve(
    manager: ApiClient,
    request_id: str,
    version: int,
    key: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {"expected_version": version}
    if extra:
        body.update(extra)
    return manager.call(
        f"/api/requests/{request_id}/approve",
        "POST",
        body,
        status=200,
        key=key or str(uuid.uuid4()),
    )


def reject(
    manager: ApiClient,
    request_id: str,
    version: int,
    reason: str,
    key: str | None = None,
) -> dict[str, Any]:
    return manager.call(
        f"/api/requests/{request_id}/reject",
        "POST",
        {"expected_version": version, "reason": reason},
        status=200,
        key=key or str(uuid.uuid4()),
    )


def checkout(
    manager: ApiClient,
    line_ids: list[str],
    evidence_id: str | None = None,
    location: str = "POC Studio",
    key: str | None = None,
) -> tuple[str, dict[str, Any]]:
    if evidence_id is None:
        uploaded = manager.upload(
            "handover_general", png_bytes(16, 16), "checkout.png", "image/png", 201
        )
        evidence_id = uploaded["evidence_id"]
    manager.call(
        "/api/handovers/checkout",
        "POST",
        {
            "line_ids": line_ids,
            "proof": {
                "evidence_ids": [evidence_id],
                "location_description": location,
            },
        },
        status=204,
        key=key or str(uuid.uuid4()),
    )
    return evidence_id, dict(manager.last)


def declare_return(
    lead: ApiClient,
    project_code: str,
    line_ids: list[str],
    evidence_id: str | None = None,
    location: str = "POC Return Shelf",
) -> tuple[str, dict[str, Any]]:
    if evidence_id is None:
        uploaded = lead.upload(
            "handover_general", png_bytes(16, 16), "return.png", "image/png", 201
        )
        evidence_id = uploaded["evidence_id"]
    result = lead.call(
        f"/api/projects/{project_code}/return-declarations",
        "POST",
        {
            "line_ids": line_ids,
            "input": {
                "evidence_ids": [evidence_id],
                "location_description": location,
            },
        },
        status=201,
        key=str(uuid.uuid4()),
    )
    return evidence_id, result


def receive(
    manager: ApiClient,
    line_ids: list[str],
    key: str | None = None,
) -> dict[str, Any]:
    manager.call(
        "/api/handovers/receive",
        "POST",
        {"line_ids": line_ids},
        status=204,
        key=key or str(uuid.uuid4()),
    )
    return dict(manager.last)


def inspect_line(
    manager: ApiClient,
    line_id: str,
    result: dict[str, Any],
    status: int | Iterable[int] = 204,
    key: str | None = None,
) -> Any:
    return manager.call(
        f"/api/lines/{line_id}/inspect",
        "POST",
        result,
        status=status,
        key=key or str(uuid.uuid4()),
    )


def inspect_intact(
    manager: ApiClient,
    line_ids: list[str],
    evidence_ids: list[str] | None = None,
    location: str = "POC inspection bench",
) -> dict[str, Any]:
    return manager.call(
        "/api/lines/inspect-batch",
        "POST",
        {
            "line_ids": line_ids,
            "result": {
                "result": "intact",
                "damage": None,
                "missing_items": [],
                "evidence_ids": evidence_ids or [],
                "location_description": location,
            },
        },
        status=200,
        key=str(uuid.uuid4()),
    )


def complete_project(lead: ApiClient, project_code: str) -> dict[str, Any]:
    lead.call(
        f"/api/projects/{project_code}/complete",
        "POST",
        None,
        status=204,
        key=str(uuid.uuid4()),
    )
    return dict(lead.last)


def complete_repair(manager: ApiClient, instance_id: str, note: str = "PoC repair") -> dict[str, Any]:
    manager.call(
        f"/api/assets/{instance_id}/complete-repair",
        "POST",
        {"note": note},
        status=204,
        key=str(uuid.uuid4()),
    )
    return dict(manager.last)


def db_asset(instance_id: str, compose_project: str | None = None) -> dict[str, str]:
    row = sql(
        f"""SELECT physical_status,version FROM equipment_instance
            WHERE instance_id='{instance_id}';""",
        compose_project,
    )
    status, version = row.split("\t")
    return {"physical_status": status, "version": version}


def db_line(line_id: str, compose_project: str | None = None) -> dict[str, str]:
    row = sql(
        f"""SELECT line_status,review_result,lead_confirmation,revision
            FROM borrow_line WHERE line_id='{line_id}';""",
        compose_project,
    )
    values = row.split("\t")
    return dict(
        zip(
            ("line_status", "review_result", "lead_confirmation", "revision"),
            values,
        )
    )


def db_request(request_id: str, compose_project: str | None = None) -> dict[str, str]:
    row = sql(
        f"""SELECT request_status,version,approved_by,reject_reason
            FROM borrow_request WHERE request_id='{request_id}';""",
        compose_project,
    )
    values = row.split("\t")
    return dict(
        zip(("request_status", "version", "approved_by", "reject_reason"), values)
    )


def db_reservation(line_id: str, compose_project: str | None = None) -> dict[str, str] | None:
    rows = sql(
        f"""SELECT reservation_id,status,planned_start,planned_end
            FROM reservation WHERE line_id='{line_id}';""",
        compose_project,
    )
    if not rows:
        return None
    values = rows.split("\t")
    return dict(
        zip(("reservation_id", "status", "planned_start", "planned_end"), values)
    )


# ------------------------------------------------------------------ recorder


class PocCase:
    def __init__(self, case_id: str, name: str) -> None:
        self.case_id = case_id
        self.name = name
        self.observations: dict[str, Any] = {}
        self._started = time.perf_counter()

    def add(self, key: str, value: Any) -> None:
        self.observations[key] = value

    def update(self, values: dict[str, Any]) -> None:
        self.observations.update(values)

    def duration_ms(self) -> float:
        return round((time.perf_counter() - self._started) * 1000, 2)


class PocRecorder:
    """Writes a real, UTF-8 JSON evidence file after every case."""

    def __init__(
        self,
        poc_id: str,
        title: str,
        base_url: str = BASE_URL,
        compose_project: str = COMPOSE_PROJECT,
    ) -> None:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        self.poc_id = poc_id
        self.title = title
        self.path = RESULTS_DIR / f"{poc_id}.json"
        self.secrets: list[str] = []
        self.add_secret(BOOTSTRAP_PASSWORD)
        self.cases: list[dict[str, Any]] = []
        self.started_at = datetime.now(SHANGHAI).isoformat(timespec="seconds")
        self.finished_at: str | None = None
        self.data: dict[str, Any] = {
            "poc_id": poc_id,
            "title": title,
            "started_at": self.started_at,
            "finished_at": None,
            "environment": {
                "base_url": base_url,
                "compose_project": compose_project,
                "python": sys.version.split()[0],
                "platform": platform.platform(),
                "cwd": os.getcwd(),
            },
            "summary": {"total": 0, "passed": 0, "failed": 0, "all_passed": False},
            "cases": self.cases,
        }
        self._write()

    def add_secret(self, secret: str | None) -> None:
        if secret and secret not in self.secrets:
            self.secrets.append(secret)

    def _sanitize(self, value: Any) -> Any:
        if isinstance(value, dict):
            out = {}
            for key, item in value.items():
                lowered = str(key).lower()
                if (
                    any(
                        word in lowered
                        for word in ("password", "secret", "cookie", "session")
                    )
                    and isinstance(item, str)
                ):
                    out[key] = "[REDACTED]"
                else:
                    out[key] = self._sanitize(item)
            return out
        if isinstance(value, (list, tuple)):
            return [self._sanitize(item) for item in value]
        if isinstance(value, str):
            for secret in self.secrets:
                if secret and secret in value:
                    value = value.replace(secret, "[REDACTED]")
            return value
        return value

    @contextlib.contextmanager
    def case(self, case_id: str, name: str):
        case = PocCase(case_id, name)
        try:
            yield case
        except Exception as error:
            record = {
                "case_id": case_id,
                "name": name,
                "passed": False,
                "duration_ms": case.duration_ms(),
                "observations": self._sanitize(case.observations),
                "error": self._sanitize(f"{type(error).__name__}: {error}"),
            }
            self.cases.append(record)
            self._write()
            raise
        else:
            record = {
                "case_id": case_id,
                "name": name,
                "passed": True,
                "duration_ms": case.duration_ms(),
                "observations": self._sanitize(case.observations),
            }
            self.cases.append(record)
            self._write()

    def _write(self) -> None:
        passed = sum(1 for item in self.cases if item["passed"])
        failed = len(self.cases) - passed
        self.data["summary"] = {
            "total": len(self.cases),
            "passed": passed,
            "failed": failed,
            "all_passed": failed == 0 and len(self.cases) > 0,
        }
        self.data["finished_at"] = self.finished_at
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(self.path)

    def finish(self) -> None:
        self.finished_at = datetime.now(SHANGHAI).isoformat(timespec="seconds")
        self._write()

    def print_summary(self) -> None:
        for item in self.cases:
            mark = "PASS" if item["passed"] else "FAIL"
            print(
                f"[{mark}] {item['case_id']} {item['name']} "
                f"({item['duration_ms']:.0f} ms)"
            )
        summary = self.data["summary"]
        print(
            f"{self.poc_id}: {summary['passed']}/{summary['total']} cases passed; "
            f"evidence -> {self.path}"
        )


def require_environment() -> None:
    if not BOOTSTRAP_PASSWORD:
        raise SystemExit("BOOTSTRAP_PASSWORD must be set in the environment")
    if not BASE_URL:
        raise SystemExit("GF_POC_BASE_URL must not be empty")
    if COMPOSE_PROJECT != "gfpoc":
        raise SystemExit(
            f"PoC scripts only run against the isolated gfpoc project, got {COMPOSE_PROJECT!r}"
        )
