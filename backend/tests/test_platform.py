"""Unit and integration tests for SimCloud cloud adapters, Lambda analyzer, and FastAPI."""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from pathlib import Path

from fastapi.testclient import TestClient

from app.cloud_adapters import LocalS3ArtifactStore, SqliteDynamoStore
from app.main import app
from app.models import SimulationRun
from app.regression import _local_lambda_handler


def test_dynamodb_schema_and_s3_adapters(tmp_path: Path) -> None:
    store = SqliteDynamoStore(db_path=tmp_path / "dynamo.db")
    artifacts = LocalS3ArtifactStore(root_dir=tmp_path / "s3", bucket="unit-bucket")

    run = SimulationRun(
        run_id="sim-test01",
        suite_name="smoke-suite",
        firmware_tag="v1.0.0",
        total_scenarios=2,
        created_at="2026-12-08T10:00:00+00:00",
        idempotency_key="ci-build-42",
    )
    store.save_run(run)

    fetched = store.get_run("sim-test01")
    assert fetched is not None
    assert fetched.firmware_tag == "v1.0.0"

    dedup = store.find_by_idempotency_key("ci-build-42")
    assert dedup is not None and dedup.run_id == "sim-test01"

    uri = artifacts.put_object("runs/sim-test01/SC-001.json", '{"status":"PASSED"}')
    assert uri == "s3://unit-bucket/runs/sim-test01/SC-001.json"
    assert artifacts.get_object("runs/sim-test01/SC-001.json") == '{"status":"PASSED"}'


def test_lambda_post_run_analyzer_promote_and_block() -> None:
    event_pass = {
        "run_id": "sim-a",
        "firmware_tag": "v2.0",
        "scenarios": [
            {"status": "PASSED", "duration_ms": 210, "kpis": {"tracking_error_m": 0.12, "cpu_util_pct": 45}},
            {"status": "PASSED", "duration_ms": 260, "kpis": {"tracking_error_m": 0.14, "cpu_util_pct": 52}},
        ],
        "baseline_summary": {"avg_tracking_error_m": 0.11, "p95_duration_ms": 240, "pass_rate_pct": 100.0},
    }
    res_pass = _local_lambda_handler(event_pass, None)
    assert res_pass["gate_decision"] == "PROMOTE"
    assert res_pass["metrics"]["pass_rate_pct"] == 100.0

    event_regress = {
        "run_id": "sim-b",
        "firmware_tag": "v2.1-bad",
        "scenarios": [
            {"status": "PASSED", "duration_ms": 220, "kpis": {"tracking_error_m": 0.45, "cpu_util_pct": 81}},
            {"status": "FAILED", "duration_ms": 340, "kpis": {"tracking_error_m": 0.62, "cpu_util_pct": 90}},
        ],
        "baseline_summary": {"avg_tracking_error_m": 0.11, "p95_duration_ms": 240, "pass_rate_pct": 100.0},
    }
    res_block = _local_lambda_handler(event_regress, None)
    assert res_block["gate_decision"] == "BLOCK"
    assert res_block["baseline_deltas"]["tracking_error_delta_m"] > 0.15


def test_end_to_end_batch_execution_and_junit_report() -> None:
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["workers"] >= 1

        payload = {
            "suite_name": "pytest-regression",
            "firmware_tag": "v2.4.1",
            "scenario_count": 4,
            "max_retries": 1,
            "fault_rate": 0.0,
            "idempotency_key": f"pytest-{time.time_ns()}",
        }
        r1 = client.post("/api/runs", json=payload)
        assert r1.status_code == 200
        run_id = r1.json()["run_id"]

        # Duplicate idempotency key must return the exact same run_id
        r2 = client.post("/api/runs", json=payload)
        assert r2.status_code == 200
        assert r2.json()["run_id"] == run_id

        # Poll until workers complete all 4 scenarios
        detail = None
        for _ in range(30):
            res = client.get(f"/api/runs/{run_id}")
            assert res.status_code == 200
            detail = res.json()
            if detail["run"]["status"] in ("PASSED", "FAILED", "PARTIAL"):
                break
            time.sleep(0.15)

        assert detail is not None
        assert detail["run"]["status"] == "PASSED"
        assert detail["run"]["passed_scenarios"] == 4
        assert detail["run"]["lambda_analysis"]["gate_decision"] == "PROMOTE"

        junit = client.get(f"/api/runs/{run_id}/junit")
        assert junit.status_code == 200
        root = ET.fromstring(junit.text)
        assert root.attrib["tests"] == "4"
        assert root.attrib["failures"] == "0"

        art = client.get(f"/api/runs/{run_id}/artifacts/SC-001")
        assert art.status_code == 200
        assert art.json()["scenario_id"] == "SC-001"

        ui = client.get("/")
        assert ui.status_code == 200
        assert "SimCloud" in ui.text

        with client.websocket_connect("/ws/runs") as ws:
            ws.send_text("ping")
            assert ws.receive_json()["type"] == "pong"
