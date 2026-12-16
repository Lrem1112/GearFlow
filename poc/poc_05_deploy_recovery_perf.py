"""PoC 5: deployment isolation, restart recovery and SRS §7.3 performance baselines.

Python 3 standard library only. The script exercises the real gfpoc stack through
the same-origin Caddy entry and never reads or writes secrets other than the
bootstrap password supplied through the process environment.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import random
import re
import statistics
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    ApiClient,
    BASE_URL,
    BOOTSTRAP_PASSWORD,
    COMPOSE_PROJECT,
    PocRecorder,
    approve,
    batch_of,
    checkout,
    count,
    create_project,
    day,
    declare_return,
    evidence_file_count,
    init_catalog,
    inspect_line,
    login_as,
    new_asset,
    new_user,
    png_bytes,
    receive,
    require_environment,
    review_all,
    scalar,
    sha256_hex,
    sql,
)

TARGET_READ_MS = 500.0
TARGET_SUBMIT_MS = 3000.0
TARGET_STATE_MS = 2000.0
TARGET_UPLOAD_MS = 5000.0
UPLOAD_LIMIT_BYTES = 5 * 1024 * 1024
READ_N = 30
FLOW_N = 15
UPLOAD_N = 5
CONCURRENT_READ_THREADS = 10
HOTSPOT_THREADS = 10

TABLES = [
    "account",
    "equipment_type",
    "equipment_instance",
    "accessory",
    "asset_evidence",
    "asset_command",
    "asset_audit",
    "project",
    "project_member",
    "borrow_request",
    "borrow_line",
    "lead_confirmation",
    "handover_record",
    "handover_evidence",
    "accessory_snapshot",
    "return_declaration",
    "return_declaration_line",
    "inspection_record",
    "loss_closure",
    "emergency_swap",
    "reservation",
    "reservation_disruption",
    "id_sequence",
    "ai_call_log",
]


# ------------------------------------------------------------------ utilities


def run_command(args: list[str], timeout: int = 300) -> dict[str, Any]:
    started = time.perf_counter()
    completed = subprocess.run(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )
    return {
        "command": " ".join(args),
        "exit_code": completed.returncode,
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        "stdout": completed.stdout.decode("utf-8", "replace").strip(),
        "stderr": completed.stderr.decode("utf-8", "replace").strip(),
    }


def compose(*args: str, timeout: int = 300) -> dict[str, Any]:
    return run_command(
        ["docker", "compose", "-p", COMPOSE_PROJECT, *args],
        timeout=timeout,
    )


def compose_exec_capture(service: str, command: str) -> dict[str, Any]:
    result = compose("exec", "-T", service, "sh", "-c", command)
    return {
        "command": command,
        "exit_code": result["exit_code"],
        "stdout": result["stdout"],
        "stderr": result["stderr"],
    }


def wait_until(
    probe: Callable[[], bool],
    timeout_s: float,
    label: str,
    interval_s: float = 1.0,
) -> float:
    started = time.perf_counter()
    last_error = ""
    while time.perf_counter() - started < timeout_s:
        try:
            if probe():
                return round((time.perf_counter() - started) * 1000, 2)
        except Exception as error:  # noqa: BLE001 - readiness probes are intentionally broad
            last_error = f"{type(error).__name__}: {error}"
        time.sleep(interval_s)
    raise AssertionError(f"timeout waiting for {label}; last_error={last_error}")


def raw_http(
    path: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
) -> dict[str, Any]:
    request_headers = {"Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(
        BASE_URL + path,
        data=body,
        headers=request_headers,
        method=method,
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    started = time.perf_counter()
    try:
        response = opener.open(request, timeout=30)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        raw = response.read()
        status = int(response.status)
        response_headers = {key.lower(): value for key, value in response.headers.items()}
    elapsed = round((time.perf_counter() - started) * 1000, 2)
    return {
        "status": status,
        "headers": response_headers,
        "content_type": response_headers.get("content-type", ""),
        "bytes": len(raw),
        "sha256": sha256_hex(raw),
        "duration_ms": elapsed,
        "raw": raw,
    }


def json_or_none(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def stats(samples: list[float]) -> dict[str, Any]:
    if not samples:
        raise ValueError("samples must not be empty")
    ordered = sorted(float(item) for item in samples)

    def percentile(p: float) -> float:
        if len(ordered) == 1:
            return ordered[0]
        rank = (len(ordered) - 1) * p / 100.0
        low = math.floor(rank)
        high = math.ceil(rank)
        if low == high:
            return ordered[low]
        return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)

    return {
        "n": len(ordered),
        "min_ms": round(ordered[0], 2),
        "p50_ms": round(percentile(50), 2),
        "p95_ms": round(percentile(95), 2),
        "max_ms": round(ordered[-1], 2),
        "avg_ms": round(statistics.fmean(ordered), 2),
    }


def measured(
    samples: list[float],
    target_ms: float,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out = {
        "samples_ms": [round(float(item), 2) for item in samples],
        "stats": stats(samples),
        "target_ms": target_ms,
        "meets_target": stats(samples)["p95_ms"] <= target_ms,
    }
    if extra:
        out.update(extra)
    return out


def png_noise(width: int, height: int, seed: int) -> bytes:
    """A real RGB PNG whose IDAT payload is noise, not a text-padding trick."""

    if width * height > 24_000_000:
        raise ValueError("pixel budget exceeded")
    rng = random.Random(seed)
    raw = bytearray()
    row_bytes = width * 3
    for _ in range(height):
        raw.append(0)  # PNG filter type 0
        raw.extend(rng.randbytes(row_bytes))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


def table_counts() -> dict[str, int]:
    existing = set(
        sql(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema=DATABASE();"
        ).splitlines()
    )
    out: dict[str, int] = {}
    for table in TABLES:
        if table in existing:
            out[table] = count(f"SELECT COUNT(*) FROM `{table}`;")
    return out


def distribution(table: str, column: str) -> dict[str, int]:
    rows = sql(
        f"SELECT `{column}`,COUNT(*) FROM `{table}` GROUP BY `{column}` "
        f"ORDER BY `{column}`;"
    )
    out: dict[str, int] = {}
    for line in rows.splitlines():
        if not line.strip():
            continue
        key, value = line.split("\t", 1)
        out[key] = int(value)
    return out


def bound_evidence_hashes(client: ApiClient) -> list[dict[str, Any]]:
    rows = sql(
        "SELECT evidence_id,purpose,COALESCE(target_type,''),COALESCE(target_id,'') "
        "FROM asset_evidence WHERE target_id IS NOT NULL ORDER BY evidence_id;"
    )
    out: list[dict[str, Any]] = []
    for line in rows.splitlines():
        if not line.strip():
            continue
        evidence_id, purpose, target_type, target_id = line.split("\t")
        raw = client.download(f"/api/files/{evidence_id}", status=200)
        out.append(
            {
                "evidence_id": evidence_id,
                "purpose": purpose,
                "target_type": target_type,
                "target_id": target_id,
                "bytes": len(raw),
                "sha256": sha256_hex(raw),
            }
        )
    return out


def compose_ps() -> dict[str, Any]:
    text = compose("ps")
    formatted = compose("ps", "--format", "{{json .}}")
    services: list[dict[str, Any]] = []
    for line in formatted["stdout"].splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            services.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return {
        "text": text["stdout"],
        "exit_code": text["exit_code"],
        "services": services,
    }


def container_id(service: str) -> str:
    result = compose("ps", "-q", service)
    if result["exit_code"] != 0 or not result["stdout"].strip():
        raise AssertionError(f"container for {service} not found: {result}")
    return result["stdout"].splitlines()[0].strip()


def container_networks(service: str) -> dict[str, Any]:
    result = run_command(
        [
            "docker",
            "inspect",
            "--format",
            "{{json .NetworkSettings.Networks}}",
            container_id(service),
        ]
    )
    if result["exit_code"] != 0:
        raise AssertionError(f"docker inspect {service}: {result}")
    return json.loads(result["stdout"])


def network_internal(name: str) -> bool:
    result = run_command(
        ["docker", "network", "inspect", name, "--format", "{{json .Internal}}"]
    )
    if result["exit_code"] != 0:
        raise AssertionError(f"docker network inspect {name}: {result}")
    return json.loads(result["stdout"]) is True


def wait_backend_ready(timeout_s: float = 240.0) -> float:
    def probe() -> bool:
        result = raw_http("/api/auth/csrf")
        return result["status"] == 204

    return wait_until(probe, timeout_s, "backend /api/auth/csrf")


def wait_db_ready(timeout_s: float = 180.0) -> float:
    def probe() -> bool:
        try:
            return scalar("SELECT 1;") == "1"
        except Exception:  # noqa: BLE001 - MySQL is still starting
            return False

    return wait_until(probe, timeout_s, "MySQL SELECT 1")


# -------------------------------------------------------------- data factories


class AssetFactory:
    def __init__(self, manager: ApiClient, type_id: str) -> None:
        self.manager = manager
        self.type_id = type_id
        existing = {item["asset_code"] for item in manager.call("/api/assets")}
        self.used = existing
        self.next_number = 1

    def make(
        self,
        prefix: str = "CAM",
        baseline_bytes: bytes | None = None,
        note: str = "PoC 5 scale asset",
    ) -> dict[str, Any]:
        while True:
            code = f"{prefix}-{self.next_number:04d}"
            self.next_number += 1
            if code not in self.used:
                break
        self.used.add(code)
        baseline = baseline_bytes or png_bytes(8, 8)
        uploaded = self.manager.upload(
            "baseline",
            baseline,
            f"baseline-{code}.png",
            "image/png",
            201,
        )
        created = self.manager.call(
            "/api/assets",
            "POST",
            {
                "asset_code": code,
                "type_id": self.type_id,
                "storage_location": "POC-PERF-A1",
                "condition": "good",
                "serial_number": str(uuid.uuid4()),
                "note": note,
                "evidence_id": uploaded["evidence_id"],
            },
            status=201,
            key=str(uuid.uuid4()),
        )
        return {
            "instance_id": created["instance_id"],
            "asset_code": created["asset_code"],
            "baseline_id": uploaded["evidence_id"],
            "baseline_sha256": sha256_hex(baseline),
        }


def draft_project(
    lead: ApiClient,
    name: str,
    instance_ids: list[str],
    start: str,
    end: str,
) -> dict[str, Any]:
    project = lead.call(
        "/api/projects",
        "POST",
        {
            "name": name[:40],
            "planned_start": start,
            "planned_end": end,
            "description": "PoC 5 performance dataset",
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
        raise AssertionError("draft project has no draft request")
    return {
        "project": project,
        "detail": detail,
        "request_id": drafts[0]["request"]["request_id"],
        "instance_ids": instance_ids,
        "start": start,
        "end": end,
        "name": name[:40],
    }


def submit_initial(lead: ApiClient, draft: dict[str, Any]) -> dict[str, Any]:
    body = {
        "project_id": draft["project"]["project_code"],
        "request_id": draft["request_id"],
        "name": draft["name"],
        "planned_start": draft["start"],
        "planned_end": draft["end"],
        "description": "PoC 5 performance dataset",
        "instance_ids": draft["instance_ids"],
        "application_note": "PoC 5 measured initial submission",
    }
    response = lead.call(
        f"/api/projects/{draft['project']['project_code']}/requests/initial",
        "POST",
        body,
        status=200,
        key=str(uuid.uuid4()),
    )
    return response


def return_and_receive(lead: ApiClient, manager: ApiClient, code: str, line_id: str) -> None:
    lead.call(
        f"/api/projects/{code}/return-declarations",
        "POST",
        {
            "line_ids": [line_id],
            "input": {"location_description": "POC return dock"},
        },
        status=201,
        key=str(uuid.uuid4()),
    )
    receive(manager, [line_id])


def complete_project_safely(lead: ApiClient, code: str) -> None:
    lead.call(
        f"/api/projects/{code}/complete",
        "POST",
        None,
        status=204,
        key=str(uuid.uuid4()),
    )


def ensure_assets(factory: AssetFactory, manager: ApiClient, target: int) -> int:
    current = len(manager.call("/api/assets"))
    while current < target:
        factory.make()
        current += 1
    return current


def ensure_projects(
    lead: ApiClient,
    target: int,
    start: str,
    end: str,
    suffix: str,
) -> int:
    projects = lead.call("/api/projects?role=all&include_archived=true")
    current = len(projects)
    while current < target:
        draft_project(
            lead,
            f"P5FILL-{suffix}-{current + 1:03d}",
            [],
            start,
            end,
        )
        current += 1
    return current


def read_scale(manager: ApiClient, representative_code: str) -> dict[str, Any]:
    return {
        "assets": count("SELECT COUNT(*) FROM equipment_instance;"),
        "projects": count("SELECT COUNT(*) FROM project;"),
        "reservations": count("SELECT COUNT(*) FROM reservation;"),
        "asset_status": distribution("equipment_instance", "physical_status"),
        "project_status": distribution("project", "project_status"),
        "reservation_status": distribution("reservation", "status"),
        "representative_project_code": representative_code,
    }


# ------------------------------------------------------------------- measure


def measure_read_endpoint(
    client: ApiClient, path: str, n: int = READ_N
) -> dict[str, Any]:
    for _ in range(3):
        client.call(path)
    samples: list[float] = []
    for _ in range(n):
        client.call(path)
        samples.append(float(client.last["duration_ms"]))
    return measured(samples, TARGET_READ_MS)


def measure_reads(manager: ApiClient, representative_code: str) -> dict[str, Any]:
    endpoints = {
        "assets": "/api/assets",
        "projects": "/api/projects",
        "overview": "/api/admin/overview",
        "todos_pending_approval": "/api/admin/todos?kind=pending_approval&limit=20",
        "project_detail": f"/api/projects/{representative_code}",
    }
    return {
        path: measure_read_endpoint(manager, path)
        for path in endpoints.values()
    }


def concurrent_read_endpoint(
    clients: list[ApiClient], path: str, requests_per_thread: int = 3
) -> dict[str, Any]:
    barrier = threading.Barrier(len(clients))

    def worker(client: ApiClient) -> list[float]:
        barrier.wait(timeout=30)
        values: list[float] = []
        for _ in range(requests_per_thread):
            client.call(path)
            values.append(float(client.last["duration_ms"]))
        return values

    with ThreadPoolExecutor(max_workers=len(clients)) as pool:
        futures = [pool.submit(worker, client) for client in clients]
        samples: list[float] = []
        for future in futures:
            samples.extend(future.result())
    return measured(samples, TARGET_READ_MS, {"threads": len(clients)})


def measure_concurrent_reads(
    clients: list[ApiClient], representative_code: str
) -> dict[str, Any]:
    endpoints = {
        "assets": "/api/assets",
        "projects": "/api/projects",
        "overview": "/api/admin/overview",
        "todos_pending_approval": "/api/admin/todos?kind=pending_approval&limit=20",
        "project_detail": f"/api/projects/{representative_code}",
    }
    return {
        path: concurrent_read_endpoint(clients, path)
        for path in endpoints.values()
    }


def measure_flow(
    manager: ApiClient,
    lead: ApiClient,
    assets: list[dict[str, Any]],
    label: str,
    suffix: str,
) -> dict[str, Any]:
    drafts: list[dict[str, Any]] = []
    for index, asset in enumerate(assets, start=1):
        drafts.append(
            draft_project(
                lead,
                f"P5{label}-{suffix}-F{index:02d}",
                [asset["instance_id"]],
                day(0),
                day(3),
            )
        )

    submission_samples: list[float] = []
    for draft in drafts:
        submit_initial(lead, draft)
        submission_samples.append(float(lead.last["duration_ms"]))

    batches: list[dict[str, Any]] = []
    for draft in drafts:
        code = draft["project"]["project_code"]
        batch = batch_of(lead, code)
        review_all(manager, batch)
        batch = batch_of(lead, code)
        batches.append(batch)

    approve_samples: list[float] = []
    for batch in batches:
        approve(
            manager,
            batch["request"]["request_id"],
            int(batch["request"]["version"]),
        )
        approve_samples.append(float(manager.last["duration_ms"]))

    checkout_samples: list[float] = []
    for index, batch in enumerate(batches, start=1):
        proof = manager.upload(
            "handover_general",
            png_bytes(12, 12),
            f"checkout-{label}-{index}.png",
            "image/png",
            201,
        )["evidence_id"]
        line_id = batch["lines"][0]["line_id"]
        _, meta = checkout(manager, [line_id], evidence_id=proof)
        checkout_samples.append(float(meta["duration_ms"]))

    for draft, batch in zip(drafts, batches):
        return_and_receive(
            lead,
            manager,
            draft["project"]["project_code"],
            batch["lines"][0]["line_id"],
        )

    inspect_samples: list[float] = []
    for batch in batches:
        line_id = batch["lines"][0]["line_id"]
        inspect_line(
            manager,
            line_id,
            {
                "result": "intact",
                "damage": None,
                "missing_items": [],
                "evidence_ids": [],
                "location_description": "POC inspection bench",
            },
            status=204,
            key=str(uuid.uuid4()),
        )
        inspect_samples.append(float(manager.last["duration_ms"]))

    for draft in drafts:
        complete_project_safely(lead, draft["project"]["project_code"])

    return {
        "submission": measured(
            submission_samples,
            TARGET_SUBMIT_MS,
            {"n": len(submission_samples), "endpoint": "/api/projects/{code}/requests/initial"},
        ),
        "approve": measured(
            approve_samples,
            TARGET_STATE_MS,
            {"n": len(approve_samples), "endpoint": "/api/requests/{id}/approve"},
        ),
        "checkout": measured(
            checkout_samples,
            TARGET_STATE_MS,
            {"n": len(checkout_samples), "endpoint": "/api/handovers/checkout"},
        ),
        "inspect": measured(
            inspect_samples,
            TARGET_STATE_MS,
            {"n": len(inspect_samples), "endpoint": "/api/lines/{id}/inspect"},
        ),
    }


def conflict_probe(
    lead: ApiClient,
    asset: dict[str, Any],
    label: str,
    suffix: str,
) -> dict[str, Any]:
    draft = draft_project(
        lead,
        f"P5{label}-{suffix}-CONFLICT",
        [asset["instance_id"]],
        day(0),
        day(3),
    )
    body = {
        "project_id": draft["project"]["project_code"],
        "request_id": draft["request_id"],
        "name": draft["name"],
        "planned_start": draft["start"],
        "planned_end": draft["end"],
        "description": "PoC 5 conflict validation probe",
        "instance_ids": draft["instance_ids"],
        "application_note": "PoC 5 conflict validation probe",
    }
    response = lead.call(
        f"/api/projects/{draft['project']['project_code']}/requests/initial",
        "POST",
        body,
        status=409,
        key=str(uuid.uuid4()),
    )
    return {
        "http_status": lead.last["status"],
        "error_code": response.get("code"),
        "duration_ms": lead.last["duration_ms"],
        "project_code": draft["project"]["project_code"],
        "asset_code": asset["asset_code"],
        "expected": "GATE_CONFLICT",
    }


def prepare_hotspot(
    factory: AssetFactory,
    manager: ApiClient,
    lead: ApiClient,
    label: str,
    suffix: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    asset = factory.make()
    projects: list[dict[str, Any]] = []
    for index in range(1, HOTSPOT_THREADS + 1):
        project, _, _ = create_project(
            lead,
            f"P5{label}-{suffix}-H{index:02d}",
            [asset["instance_id"]],
            day(0),
            day(3),
        )
        batch = batch_of(lead, project["project_code"])
        review_all(manager, batch)
        batch = batch_of(lead, project["project_code"])
        projects.append(
            {
                "project_code": project["project_code"],
                "request_id": batch["request"]["request_id"],
                "version": int(batch["request"]["version"]),
            }
        )
    return asset, projects


def race_hotspot(
    asset: dict[str, Any],
    projects: list[dict[str, Any]],
    managers: list[ApiClient],
) -> dict[str, Any]:
    if len(projects) != HOTSPOT_THREADS or len(managers) != HOTSPOT_THREADS:
        raise AssertionError("hotspot requires exactly 10 projects and 10 manager sessions")
    barrier = threading.Barrier(HOTSPOT_THREADS)

    def worker(index: int, project: dict[str, Any], client: ApiClient) -> dict[str, Any]:
        barrier.wait(timeout=30)
        started = time.perf_counter()
        try:
            body = client.call(
                f"/api/requests/{project['request_id']}/approve",
                "POST",
                {"expected_version": project["version"]},
                status=(200, 409),
                key=str(uuid.uuid4()),
            )
            return {
                "index": index,
                "project_code": project["project_code"],
                "status": client.last["status"],
                "code": (body or {}).get("code"),
                "duration_ms": client.last["duration_ms"],
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
            }
        except Exception as error:  # noqa: BLE001 - record all thread outcomes
            return {
                "index": index,
                "project_code": project["project_code"],
                "exception": f"{type(error).__name__}: {error}",
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
            }

    with ThreadPoolExecutor(max_workers=HOTSPOT_THREADS) as pool:
        futures = [
            pool.submit(worker, index, project, managers[index - 1])
            for index, project in enumerate(projects, start=1)
        ]
        outcomes = [future.result() for future in futures]

    for outcome in outcomes:
        if "exception" in outcome:
            raise AssertionError(f"hotspot worker failed: {outcome}")
    statuses = [outcome["status"] for outcome in outcomes]
    if statuses.count(200) != 1 or statuses.count(409) != 9:
        raise AssertionError(f"hotspot expected 1x200 + 9x409, got {statuses}")
    winners = [item for item in outcomes if item["status"] == 200]
    losers = [item for item in outcomes if item["status"] == 409]
    loser_codes = {item["code"] for item in losers}
    if not loser_codes.issubset({"GATE_CONFLICT", "GATE_AVAILABILITY"}):
        raise AssertionError(f"unexpected hotspot loser codes: {loser_codes}")
    valid_reservations = count(
        f"""SELECT COUNT(*) FROM reservation
            WHERE instance_id='{asset['instance_id']}'
              AND status IN ('valid','checked_out');"""
    )
    if valid_reservations != 1:
        raise AssertionError(f"hotspot expected 1 valid reservation, got {valid_reservations}")

    loser_samples = [float(item["duration_ms"]) for item in losers]
    return {
        "threads": HOTSPOT_THREADS,
        "asset_code": asset["asset_code"],
        "status_counts": {"200": statuses.count(200), "409": statuses.count(409)},
        "loser_code_distribution": {
            code: sum(1 for item in losers if item["code"] == code)
            for code in sorted(loser_codes)
        },
        "winner": {
            "project_code": winners[0]["project_code"],
            "duration_ms": winners[0]["duration_ms"],
            "elapsed_ms": winners[0]["elapsed_ms"],
        },
        "losers": {
            "n": len(losers),
            "stats": stats(loser_samples),
            "samples_ms": [round(item, 2) for item in loser_samples],
        },
        "valid_reservations": valid_reservations,
    }


def measure_uploads(manager: ApiClient) -> dict[str, Any]:
    tiers = [
        ("~100KB", 220, 160, 501),
        ("~1MB", 700, 500, 502),
        ("~4.5MB", 1500, 1000, 503),
    ]
    results = []
    for label, width, height, seed in tiers:
        payload = png_noise(width, height, seed)
        samples: list[float] = []
        uploaded: list[dict[str, Any]] = []
        for index in range(1, UPLOAD_N + 1):
            response = manager.upload(
                "handover_general",
                payload,
                f"perf-{width}x{height}-{index}.png",
                "image/png",
                201,
            )
            samples.append(float(manager.last["duration_ms"]))
            uploaded.append(
                {
                    "evidence_id": response["evidence_id"],
                    "bytes": len(payload),
                    "mb": round(len(payload) / (1024 * 1024), 3),
                }
            )
        result = measured(samples, TARGET_UPLOAD_MS)
        result.update(
            {
                "label": label,
                "width": width,
                "height": height,
                "pixels": width * height,
                "bytes": len(payload),
                "mb": round(len(payload) / (1024 * 1024), 3),
                "within_5mb": len(payload) <= UPLOAD_LIMIT_BYTES,
                "uploads": uploaded,
            }
        )
        result["meets_target"] = (
            result["stats"]["p95_ms"] <= TARGET_UPLOAD_MS
            and result["within_5mb"]
        )
        results.append(result)
    return {
        "n_per_tier": UPLOAD_N,
        "limit_bytes": UPLOAD_LIMIT_BYTES,
        "tiers": results,
        "all_within_5mb": all(item["within_5mb"] for item in results),
        "all_meet_target": all(item["meets_target"] for item in results),
    }


# --------------------------------------------------------------------- main


def main() -> int:
    require_environment()
    recorder = PocRecorder(
        "poc_05_deploy_recovery_perf",
        "PoC 5：部署隔离、持久化恢复与性能基线",
    )
    recorder.add_secret(os.environ.get("DB_PASSWORD"))
    suffix = uuid.uuid4().hex[:6]
    try:
        init_catalog()
        manager = ApiClient(label="manager")
        manager_me = manager.login("manager")
        manager_user_id = manager_me["user_id"]
        type_id = scalar("SELECT type_id FROM equipment_type WHERE type_id='T-CAM-A7M4'")

        # ------------------------------------------------------------- C5-1
        with recorder.case(
            "C5-1",
            "整栈网络隔离与同源入口分流（ADR-SDD-02）",
        ) as case:
            ready_ms = wait_backend_ready()
            ps = compose_ps()
            services = ps["services"]
            by_service = {item.get("Service"): item for item in services}
            expected_services = {"ingress", "backend", "db"}
            if set(by_service) != expected_services:
                raise AssertionError(f"unexpected compose services: {sorted(by_service)}")
            if ps["exit_code"] != 0:
                raise AssertionError(f"docker compose ps failed: {ps}")

            raw_publishers: dict[str, list[dict[str, Any]]] = {}
            publishers: dict[str, list[dict[str, Any]]] = {}
            for name, item in by_service.items():
                pubs = item.get("Publishers") or []
                raw_publishers[name] = [
                    {
                        "host_ip": pub.get("URL"),
                        "published_port": pub.get("PublishedPort"),
                        "target_port": pub.get("TargetPort"),
                        "protocol": pub.get("Protocol"),
                    }
                    for pub in pubs
                ]
                # Compose may list an exposed-but-not-published port with
                # PublishedPort=0.  Only a positive published port is a host mapping.
                publishers[name] = [
                    pub
                    for pub in raw_publishers[name]
                    if int(pub.get("published_port") or 0) > 0
                ]
            if publishers["backend"] or publishers["db"]:
                raise AssertionError(f"backend/db must not publish ports: {publishers}")
            ingress_pubs = publishers["ingress"]
            if len(ingress_pubs) != 1:
                raise AssertionError(f"ingress must publish exactly one port: {ingress_pubs}")
            ingress_pub = ingress_pubs[0]
            parsed_base = urllib.parse.urlparse(BASE_URL)
            expected_port = int(
                os.environ.get("APP_PORT") or parsed_base.port or 8080
            )
            expected_pub = {
                "host_ip": "127.0.0.1",
                "published_port": expected_port,
                "target_port": 80,
                "protocol": "tcp",
            }
            if ingress_pub != expected_pub:
                raise AssertionError(
                    f"ingress publisher mismatch: {ingress_pub}, expected {expected_pub}"
                )

            networks = {
                name: container_networks(name)
                for name in ("ingress", "backend", "db")
            }
            ingress_nets = set(networks["ingress"])
            backend_nets = set(networks["backend"])
            db_nets = set(networks["db"])
            if len(ingress_nets) != 1 or not next(iter(ingress_nets)).endswith("_ingress_net"):
                raise AssertionError(f"ingress networks: {ingress_nets}")
            if len(db_nets) != 1 or not next(iter(db_nets)).endswith("_data_net"):
                raise AssertionError(f"db networks: {db_nets}")
            data_net = next(iter(db_nets))
            ingress_net = next(iter(ingress_nets))
            if backend_nets != {ingress_net, data_net}:
                raise AssertionError(f"backend networks: {backend_nets}")
            data_internal = network_internal(data_net)
            if not data_internal:
                raise AssertionError(f"{data_net} is not internal")

            dns_cmd = (
                "if command -v getent >/dev/null 2>&1; then getent hosts db; "
                "else nslookup db; fi"
            )
            tcp_cmd = (
                "if command -v nc >/dev/null 2>&1; then nc -z -w 2 db 3306; "
                "else wget -T 2 -qO- http://db:3306 >/dev/null 2>&1; fi"
            )
            control_cmd = (
                "if command -v getent >/dev/null 2>&1; then getent hosts backend; "
                "else nslookup backend; fi"
            )
            db_dns = compose_exec_capture("ingress", dns_cmd)
            db_tcp = compose_exec_capture("ingress", tcp_cmd)
            backend_dns = compose_exec_capture("ingress", control_cmd)
            if db_dns["exit_code"] == 0:
                raise AssertionError(f"ingress unexpectedly resolved db: {db_dns}")
            if db_tcp["exit_code"] == 0:
                raise AssertionError(f"ingress unexpectedly connected to db:3306: {db_tcp}")

            spa_checks = []
            for path in ("/", "/projects/PRJ-0001"):
                response = raw_http(path, headers={"Accept": "text/html"})
                html = b'id="app"' in response["raw"] or b"<div id=app" in response["raw"]
                if response["status"] != 200:
                    raise AssertionError(f"SPA {path} status {response['status']}")
                if "text/html" not in response["content_type"]:
                    raise AssertionError(f"SPA {path} content-type {response['content_type']}")
                if not html:
                    raise AssertionError(f"SPA {path} did not return the app shell")
                spa_checks.append(
                    {
                        "path": path,
                        "status": response["status"],
                        "content_type": response["content_type"],
                        "bytes": response["bytes"],
                        "app_shell": html,
                    }
                )

            anon = ApiClient(label="anonymous")
            unauth_checks = []
            for path in ("/api", "/api/nonexistent"):
                body = anon.call(path, status=401)
                if (body or {}).get("code") != "AUTH_REQUIRED":
                    raise AssertionError(f"unauthenticated {path}: {body}")
                if "application/json" not in anon.last["headers"].get("Content-Type", "").lower():
                    raise AssertionError(f"unauthenticated {path} did not return JSON")
                unauth_checks.append(
                    {
                        "path": path,
                        "status": anon.last["status"],
                        "content_type": anon.last["headers"].get("Content-Type"),
                        "code": body.get("code"),
                        "html_fallback": False,
                    }
                )

            auth_checks = []
            for path in ("/api", "/api/nonexistent"):
                body = manager.call(path, status=404)
                if (body or {}).get("code") != "NOT_FOUND":
                    raise AssertionError(f"authenticated {path}: {body}")
                if "application/json" not in manager.last["headers"].get("Content-Type", "").lower():
                    raise AssertionError(f"authenticated {path} did not return JSON")
                auth_checks.append(
                    {
                        "path": path,
                        "status": manager.last["status"],
                        "content_type": manager.last["headers"].get("Content-Type"),
                        "code": body.get("code"),
                        "html_fallback": False,
                    }
                )

            case.add("ready_ms", ready_ms)
            case.add("compose_ps", ps["text"].splitlines())
            case.add("publishers", publishers)
            case.add("raw_publishers", raw_publishers)
            case.add("networks", {key: sorted(value) for key, value in networks.items()})
            case.add("data_net", {"name": data_net, "internal": data_internal})
            case.add(
                "ingress_to_db",
                {
                    "dns": db_dns,
                    "tcp": db_tcp,
                    "backend_dns_control": backend_dns,
                },
            )
            case.add("spa_deep_links", spa_checks)
            case.add("api_unauthenticated", unauth_checks)
            case.add("api_authenticated", auth_checks)

        # ------------------------------------------------------------- C5-2
        with recorder.case(
            "C5-2",
            "后端重建与整栈重启恢复（Spring Session + MySQL + 私有卷）",
        ) as case:
            lead_user = new_user("member", "ld5")
            lead = login_as(lead_user, label="lead")
            asset_factory = AssetFactory(manager, type_id)
            chain_asset = asset_factory.make(
                baseline_bytes=png_bytes(10, 10),
                note="PoC 5 restart-recovery asset",
            )
            project, _, _ = create_project(
                lead,
                f"P5-{suffix}-RESTART",
                [chain_asset["instance_id"]],
                day(0),
                day(3),
            )
            code = project["project_code"]
            batch = batch_of(lead, code)
            review_all(manager, batch)
            batch = batch_of(lead, code)
            request_id = batch["request"]["request_id"]
            line_id = batch["lines"][0]["line_id"]
            approve(manager, request_id, int(batch["request"]["version"]))

            handover_bytes = png_bytes(12, 12)
            handover_evidence = manager.upload(
                "handover_general",
                handover_bytes,
                "restart-checkout.png",
                "image/png",
                201,
            )["evidence_id"]
            checkout(manager, [line_id], evidence_id=handover_evidence)

            return_bytes = png_bytes(12, 12)
            return_evidence = lead.upload(
                "handover_general",
                return_bytes,
                "restart-return.png",
                "image/png",
                201,
            )["evidence_id"]
            declare_return(lead, code, [line_id], evidence_id=return_evidence)
            receive(manager, [line_id])

            damage_bytes = png_bytes(14, 14)
            damage_evidence = manager.upload(
                "damage_closeup",
                damage_bytes,
                "restart-damage.png",
                "image/png",
                201,
            )["evidence_id"]
            inspect_line(
                manager,
                line_id,
                {
                    "result": "abnormal",
                    "damage": {
                        "severity": "minor",
                        "description": "PoC restart recovery lens scratch",
                        "responsibility_kind": "no_fault",
                    },
                    "missing_items": [],
                    "evidence_ids": [damage_evidence],
                    "location_description": "POC restart bench",
                },
                status=204,
                key=str(uuid.uuid4()),
            )
            detail = manager.call("/api/assets/" + chain_asset["asset_code"])
            inspections = [
                item for item in detail["inspections"] if item["line_id"] == line_id
            ]
            if len(inspections) != 1 or inspections[0]["version"] != 1:
                raise AssertionError(f"unexpected INS v1: {inspections}")
            ins_v1 = inspections[0]

            supplement_bytes = png_bytes(16, 16)
            supplement_evidence = manager.upload(
                "damage_closeup",
                supplement_bytes,
                "restart-supplement.png",
                "image/png",
                201,
            )["evidence_id"]
            amended = manager.call(
                f"/api/inspections/{ins_v1['inspection_id']}/amend",
                "POST",
                {
                    "expected_version": 1,
                    "reason": "PoC restart recovery: add a second close-up",
                    "supplement_evidence_ids": [supplement_evidence],
                    "note": "PoC restart recovery amended conclusion",
                },
                status=200,
                key=str(uuid.uuid4()),
            )
            ins_v1_before_amend = ins_v1
            detail_after_amend = manager.call(
                "/api/assets/" + chain_asset["asset_code"]
            )
            inspections_after_amend = [
                item
                for item in detail_after_amend["inspections"]
                if item["line_id"] == line_id
            ]
            ins_v1 = next(
                (item for item in inspections_after_amend if item["version"] == 1),
                None,
            )
            ins_v2 = next(
                (item for item in inspections_after_amend if item["version"] == 2),
                None,
            )
            if ins_v1 is None or ins_v2 is None:
                raise AssertionError(
                    f"inspection chain incomplete after amend: {inspections_after_amend}"
                )
            if ins_v1["is_current"]:
                raise AssertionError("INS v1 remained current after amend")
            if (
                ins_v2["version"] != 2
                or not ins_v2["is_current"]
                or ins_v2["previous_inspection_id"] != ins_v1["inspection_id"]
            ):
                raise AssertionError(f"unexpected INS v2: {ins_v2}")
            for evidence_id in ins_v1_before_amend["evidence_ids"]:
                if evidence_id not in ins_v2["evidence_ids"]:
                    raise AssertionError(
                        f"INS v2 lost the original evidence {evidence_id}"
                    )
            if supplement_evidence not in ins_v2["evidence_ids"]:
                raise AssertionError("INS v2 lost the supplement evidence")

            def capture_state() -> dict[str, Any]:
                return {
                    "table_counts": table_counts(),
                    "bound_evidence": bound_evidence_hashes(manager),
                    "db_evidence_rows": count("SELECT COUNT(*) FROM asset_evidence;"),
                    "private_evidence_files": evidence_file_count(),
                    "asset_status": scalar(
                        f"SELECT physical_status FROM equipment_instance "
                        f"WHERE instance_id='{chain_asset['instance_id']}';"
                    ),
                    "line_status": scalar(
                        f"SELECT line_status FROM borrow_line WHERE line_id='{line_id}';"
                    ),
                    "inspection_versions": sql(
                        f"""SELECT inspection_id,version,is_current,
                        COALESCE(previous_inspection_id,''),result
                        FROM inspection_record WHERE line_id='{line_id}'
                        ORDER BY version;"""
                    ).splitlines(),
                }

            before = capture_state()
            if before["private_evidence_files"] != before["db_evidence_rows"]:
                raise AssertionError(
                    "private-evidence file count differs from DB before restart: "
                    f"{before['private_evidence_files']} vs {before['db_evidence_rows']}"
                )
            if not before["bound_evidence"]:
                raise AssertionError("no bound evidence was captured")

            recreate = compose("up", "-d", "--force-recreate", "backend")
            if recreate["exit_code"] != 0:
                raise AssertionError(f"backend recreate failed: {recreate}")
            recreate_ready_ms = wait_backend_ready()
            me_after_recreate = manager.call("/api/auth/me", status=200)
            me_status_after_recreate = manager.last["status"]
            overview_after_recreate = manager.call("/api/admin/overview", status=200)
            overview_status_after_recreate = manager.last["status"]
            if me_after_recreate["user_id"] != manager_user_id:
                raise AssertionError(
                    f"recreated backend returned a different user: {me_after_recreate}"
                )
            after_recreate = capture_state()
            if after_recreate["table_counts"] != before["table_counts"]:
                raise AssertionError("table counts changed across backend recreate")
            if after_recreate["bound_evidence"] != before["bound_evidence"]:
                raise AssertionError("bound evidence hashes changed across backend recreate")

            down = compose("down")
            if down["exit_code"] != 0:
                raise AssertionError(f"compose down failed: {down}")
            up = compose("up", "-d")
            if up["exit_code"] != 0:
                raise AssertionError(f"compose up failed: {up}")
            restart_ready_ms = wait_backend_ready()
            db_ready_ms = wait_db_ready()
            me_after_restart = manager.call("/api/auth/me", status=200)
            me_status_after_restart = manager.last["status"]
            if me_after_restart["user_id"] != manager_user_id:
                raise AssertionError(
                    f"restarted backend returned a different user: {me_after_restart}"
                )
            after = capture_state()

            if after["table_counts"] != before["table_counts"]:
                raise AssertionError(
                    f"table counts changed across full restart: "
                    f"{before['table_counts']} -> {after['table_counts']}"
                )
            if after["bound_evidence"] != before["bound_evidence"]:
                mismatches = [
                    {
                        "before": item_before,
                        "after": item_after,
                    }
                    for item_before, item_after in zip(
                        before["bound_evidence"], after["bound_evidence"]
                    )
                    if item_before != item_after
                ]
                raise AssertionError(f"bound evidence hash mismatch: {mismatches}")
            if after["private_evidence_files"] != after["db_evidence_rows"]:
                raise AssertionError(
                    "private-evidence file count differs from DB after restart: "
                    f"{after['private_evidence_files']} vs {after['db_evidence_rows']}"
                )

            chain_after = manager.call("/api/assets/" + chain_asset["asset_code"])
            chain_inspections = [
                item
                for item in chain_after["inspections"]
                if item["line_id"] == line_id
            ]
            v1_after = next(
                (item for item in chain_inspections if item["version"] == 1), None
            )
            v2_after = next(
                (item for item in chain_inspections if item["version"] == 2), None
            )
            if v1_after is None or v2_after is None:
                raise AssertionError(f"inspection chain missing after restart: {chain_inspections}")
            if v1_after["is_current"]:
                raise AssertionError("INS v1 became current after restart")
            if not v2_after["is_current"]:
                raise AssertionError("INS v2 is not current after restart")
            if v2_after["previous_inspection_id"] != v1_after["inspection_id"]:
                raise AssertionError("inspection revision chain broken after restart")

            case.add(
                "business_chain",
                {
                    "project_code": code,
                    "request_id": request_id,
                    "asset_code": chain_asset["asset_code"],
                    "line_id": line_id,
                    "ins_v1": {
                        "inspection_id": ins_v1["inspection_id"],
                        "version": ins_v1["version"],
                        "is_current": ins_v1["is_current"],
                        "result": ins_v1["result"],
                        "evidence_ids": ins_v1["evidence_ids"],
                    },
                    "ins_v2": {
                        "inspection_id": ins_v2["inspection_id"],
                        "version": ins_v2["version"],
                        "is_current": ins_v2["is_current"],
                        "previous_inspection_id": ins_v2["previous_inspection_id"],
                        "result": ins_v2["result"],
                        "evidence_ids": ins_v2["evidence_ids"],
                        "supplement_evidence_ids": ins_v2.get("supplement_evidence_ids"),
                    },
                    "evidence_upload_sha256": {
                        "baseline": chain_asset["baseline_sha256"],
                        "handover": sha256_hex(handover_bytes),
                        "return": sha256_hex(return_bytes),
                        "damage_closeup": sha256_hex(damage_bytes),
                        "supplement": sha256_hex(supplement_bytes),
                    },
                },
            )
            case.add(
                "backend_recreate",
                {
                    "command": recreate["command"],
                    "exit_code": recreate["exit_code"],
                    "ready_ms": recreate_ready_ms,
                    "reused_cookie": True,
                    "me_status": me_status_after_recreate,
                    "me_user_id": me_after_recreate["user_id"],
                    "overview_status": overview_status_after_recreate,
                    "overview_keys": sorted(overview_after_recreate.keys()),
                    "table_counts_identical": (
                        after_recreate["table_counts"] == before["table_counts"]
                    ),
                    "evidence_hashes_identical": (
                        after_recreate["bound_evidence"] == before["bound_evidence"]
                    ),
                },
            )
            case.add(
                "full_restart",
                {
                    "down_command": down["command"],
                    "down_exit_code": down["exit_code"],
                    "up_command": up["command"],
                    "up_exit_code": up["exit_code"],
                    "backend_ready_ms": restart_ready_ms,
                    "db_ready_ms": db_ready_ms,
                    "reused_cookie": True,
                    "me_status": me_status_after_restart,
                    "me_user_id": me_after_restart["user_id"],
                    "table_counts_before": before["table_counts"],
                    "table_counts_after": after["table_counts"],
                    "table_counts_identical": (
                        after["table_counts"] == before["table_counts"]
                    ),
                    "inspection_chain_before": before["inspection_versions"],
                    "inspection_chain_after": after["inspection_versions"],
                    "inspection_chain_ok": True,
                    "evidence_before": before["bound_evidence"],
                    "evidence_after": after["bound_evidence"],
                    "evidence_hashes_identical": (
                        after["bound_evidence"] == before["bound_evidence"]
                    ),
                    "bound_evidence_count": len(after["bound_evidence"]),
                    "private_evidence_files_before": before["private_evidence_files"],
                    "private_evidence_files_after": after["private_evidence_files"],
                    "db_evidence_rows_before": before["db_evidence_rows"],
                    "db_evidence_rows_after": after["db_evidence_rows"],
                    "file_count_matches_db": (
                        after["private_evidence_files"] == after["db_evidence_rows"]
                    ),
                },
            )

        # ------------------------------------------------------------- C5-3
        with recorder.case(
            "C5-3",
            "SRS §7.3 响应基线与热点锁等待（31 台 vs 80 台）",
        ) as case:
            perf_managers = [
                login_as(
                    new_user("equipment_manager", f"m5{index:02d}"),
                    label=f"perf-manager-{index:02d}",
                )
                for index in range(1, CONCURRENT_READ_THREADS + 1)
            ]

            flow_assets = [asset_factory.make() for _ in range(FLOW_N)]
            valid_asset = asset_factory.make()
            in_use_asset = asset_factory.make()
            awaiting_asset = asset_factory.make()
            retired_asset = asset_factory.make()

            manager.call(
                f"/api/assets/{retired_asset['instance_id']}/retire",
                "POST",
                {"kind": "obsolete", "reason": "PoC scale status coverage"},
                status=204,
                key=str(uuid.uuid4()),
            )

            valid_project, _, _ = create_project(
                lead,
                f"P5-{suffix}-VALID",
                [valid_asset["instance_id"]],
                day(0),
                day(3),
            )
            valid_batch = batch_of(lead, valid_project["project_code"])
            review_all(manager, valid_batch)
            valid_batch = batch_of(lead, valid_project["project_code"])
            approve(
                manager,
                valid_batch["request"]["request_id"],
                int(valid_batch["request"]["version"]),
            )

            in_use_project, _, _ = create_project(
                lead,
                f"P5-{suffix}-INUSE",
                [in_use_asset["instance_id"]],
                day(0),
                day(3),
            )
            in_use_batch = batch_of(lead, in_use_project["project_code"])
            review_all(manager, in_use_batch)
            in_use_batch = batch_of(lead, in_use_project["project_code"])
            approve(
                manager,
                in_use_batch["request"]["request_id"],
                int(in_use_batch["request"]["version"]),
            )
            in_use_proof = manager.upload(
                "handover_general",
                png_bytes(12, 12),
                "scale-in-use.png",
                "image/png",
                201,
            )["evidence_id"]
            checkout(
                manager,
                [in_use_batch["lines"][0]["line_id"]],
                evidence_id=in_use_proof,
            )

            awaiting_project, _, _ = create_project(
                lead,
                f"P5-{suffix}-AWAIT",
                [awaiting_asset["instance_id"]],
                day(0),
                day(3),
            )
            awaiting_batch = batch_of(lead, awaiting_project["project_code"])
            review_all(manager, awaiting_batch)
            awaiting_batch = batch_of(lead, awaiting_project["project_code"])
            approve(
                manager,
                awaiting_batch["request"]["request_id"],
                int(awaiting_batch["request"]["version"]),
            )
            awaiting_proof = manager.upload(
                "handover_general",
                png_bytes(12, 12),
                "scale-await.png",
                "image/png",
                201,
            )["evidence_id"]
            awaiting_line = awaiting_batch["lines"][0]["line_id"]
            checkout(manager, [awaiting_line], evidence_id=awaiting_proof)
            return_and_receive(lead, manager, awaiting_project["project_code"], awaiting_line)

            representative_code = valid_project["project_code"]
            # P6 lists only "my lead / my participation / archived" projects.  Seed a
            # small manager-led list so the Playwright P6 baseline renders real rows
            # while the manager remains the authenticated viewer.
            for manager_project_index in range(1, 4):
                draft_project(
                    manager,
                    f"P5MGR-{suffix}-{manager_project_index:02d}",
                    [],
                    day(0),
                    day(3),
                )
            scale_a_hotspot_asset, scale_a_hotspot_projects = prepare_hotspot(
                asset_factory, manager, lead, "A", suffix
            )

            ensure_assets(asset_factory, manager, 31)
            ensure_projects(lead, 12, day(0), day(3), "A")
            data_a = read_scale(manager, representative_code)
            if data_a["assets"] < 31 or data_a["projects"] < 12:
                raise AssertionError(f"scale A minimum not reached: {data_a}")

            reads_a = measure_reads(manager, representative_code)
            concurrent_a = measure_concurrent_reads(perf_managers, representative_code)
            flow_a = measure_flow(manager, lead, flow_assets, "A", suffix)
            conflict_a = conflict_probe(lead, valid_asset, "A", suffix)
            if conflict_a["error_code"] != "GATE_CONFLICT":
                raise AssertionError(f"conflict probe A: {conflict_a}")
            hotspot_a = race_hotspot(
                scale_a_hotspot_asset, scale_a_hotspot_projects, perf_managers
            )
            data_a_after = read_scale(manager, representative_code)

            scale_b_hotspot_asset, scale_b_hotspot_projects = prepare_hotspot(
                asset_factory, manager, lead, "B", suffix
            )
            ensure_assets(asset_factory, manager, 80)
            ensure_projects(lead, 20, day(0), day(3), "B")
            data_b = read_scale(manager, representative_code)
            if data_b["assets"] < 80 or data_b["projects"] < 20:
                raise AssertionError(f"scale B minimum not reached: {data_b}")

            reads_b = measure_reads(manager, representative_code)
            concurrent_b = measure_concurrent_reads(perf_managers, representative_code)
            flow_b = measure_flow(manager, lead, flow_assets, "B", suffix)
            conflict_b = conflict_probe(lead, valid_asset, "B", suffix)
            if conflict_b["error_code"] != "GATE_CONFLICT":
                raise AssertionError(f"conflict probe B: {conflict_b}")
            hotspot_b = race_hotspot(
                scale_b_hotspot_asset, scale_b_hotspot_projects, perf_managers
            )
            uploads_b = measure_uploads(manager)
            data_b_after = read_scale(manager, representative_code)

            # P1/P6 deliberately aggregate project details.  The bootstrap manager
            # is not a member of projects created by the earlier PoCs, so those
            # listBatches/getProject calls legitimately return 403 and the browser
            # logs a failed-resource console message.  Seed the manager as a
            # participant for the first-screen run so the measured pages render the
            # full scale-B project set without expected authorization noise.
            members_before = count(
                f"SELECT COUNT(*) FROM project_member WHERE user_id='{manager_user_id}';"
            )
            sql(
                f"""INSERT IGNORE INTO project_member(project_id,user_id,member_role)
                    SELECT p.project_id,'{manager_user_id}','participant'
                    FROM project p
                    WHERE p.equipment_lead_id<>'{manager_user_id}';"""
            )
            members_after = count(
                f"SELECT COUNT(*) FROM project_member WHERE user_id='{manager_user_id}';"
            )
            membership_seed = {
                "manager_user_id": manager_user_id,
                "rows_before": members_before,
                "rows_after": members_after,
                "participant_rows_added": members_after - members_before,
                "purpose": "P1/P6 full scale-B project aggregation without expected 403 console noise",
            }

            case.add(
                "environment",
                {
                    "host_cpu_cores": os.cpu_count(),
                    "host_platform": platform.platform(),
                    "host_processor": platform.processor(),
                    "python": sys.version.split()[0],
                    "docker": run_command(["docker", "version", "--format", "{{.Server.Version}}"])[
                        "stdout"
                    ],
                    "docker_compose": run_command(["docker", "compose", "version"])[
                        "stdout"
                    ],
                    "sampling": {
                        "read_n": READ_N,
                        "flow_n": FLOW_N,
                        "upload_n_per_tier": UPLOAD_N,
                        "concurrent_read_threads": CONCURRENT_READ_THREADS,
                        "hotspot_threads": HOTSPOT_THREADS,
                    },
                    "targets_ms": {
                        "read_p95": TARGET_READ_MS,
                        "submit_p95": TARGET_SUBMIT_MS,
                        "state_p95": TARGET_STATE_MS,
                        "upload_single": TARGET_UPLOAD_MS,
                        "frontend_p95": 2000,
                    },
                },
            )
            case.add(
                "scale_a",
                {
                    "data_before": data_a,
                    "data_after": data_a_after,
                    "reads": reads_a,
                    "concurrent_reads_10t": concurrent_a,
                    "flow": flow_a,
                    "conflict_probe": conflict_a,
                    "hotspot": hotspot_a,
                },
            )
            case.add(
                "scale_b",
                {
                    "data_before": data_b,
                    "data_after": data_b_after,
                    "reads": reads_b,
                    "concurrent_reads_10t": concurrent_b,
                    "flow": flow_b,
                    "conflict_probe": conflict_b,
                    "hotspot": hotspot_b,
                    "uploads": uploads_b,
                },
            )
            case.add("frontend_membership_seed", membership_seed)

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
        print(f"PoC 5 failed: {type(error).__name__}: {error}", file=sys.stderr)
        raise
