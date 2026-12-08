"""Pydantic v2 domain models for simulation runs, scenarios, workers, and regressions."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class RunStatus(str, Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    PASSED = "PASSED"
    FAILED = "FAILED"
    PARTIAL = "PARTIAL"


class ScenarioStatus(str, Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    RETRYING = "RETRYING"
    PASSED = "PASSED"
    FAILED = "FAILED"


class SimulationSuiteRequest(BaseModel):
    suite_name: str = Field(default="highway-cruise-regression", min_length=2, max_length=64)
    firmware_tag: str = Field(default="v2.4.1-rc3", min_length=1, max_length=32)
    scenario_count: int = Field(default=6, ge=1, le=30)
    max_retries: int = Field(default=2, ge=0, le=4)
    fault_rate: float = Field(default=0.15, ge=0.0, le=0.8)
    baseline_run_id: str | None = None
    idempotency_key: str | None = None


class ScenarioTask(BaseModel):
    run_id: str
    scenario_id: str
    scenario_name: str
    parameters: dict[str, Any]
    status: ScenarioStatus = ScenarioStatus.QUEUED
    attempt: int = 0
    max_retries: int = 2
    worker_id: str | None = None
    duration_ms: float = 0.0
    kpis: dict[str, float] = Field(default_factory=dict)
    error_message: str | None = None
    artifact_uri: str | None = None
    logs: list[str] = Field(default_factory=list)


class SimulationRun(BaseModel):
    run_id: str
    suite_name: str
    firmware_tag: str
    status: RunStatus = RunStatus.QUEUED
    total_scenarios: int
    completed_scenarios: int = 0
    passed_scenarios: int = 0
    failed_scenarios: int = 0
    created_at: str
    finished_at: str | None = None
    baseline_run_id: str | None = None
    idempotency_key: str | None = None
    summary_metrics: dict[str, Any] = Field(default_factory=dict)
    lambda_analysis: dict[str, Any] | None = None


class WorkerStatus(BaseModel):
    worker_id: str
    state: str
    current_task: str | None = None
    tasks_processed: int = 0
    last_heartbeat: str
