"""Distributed simulation orchestrator with async worker pool, retries, and heartbeats."""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket

from .cloud_adapters import ArtifactStore, QueueBroker, StateStore
from .models import (
    RunStatus,
    ScenarioStatus,
    ScenarioTask,
    SimulationRun,
    SimulationSuiteRequest,
    WorkerStatus,
)
from .regression import build_junit_xml, invoke_post_run_lambda

SCENARIO_PROFILES = [
    ("highway_cut_in", {"speed_kph": 100, "weather": "clear", "traffic": "dense"}),
    ("urban_pedestrian_aeb", {"speed_kph": 45, "weather": "rain", "traffic": "urban"}),
    ("wet_curve_stability", {"speed_kph": 80, "weather": "heavy_rain", "traffic": "light"}),
    ("tunnel_sensor_handover", {"speed_kph": 75, "weather": "dark", "traffic": "medium"}),
    ("hill_regen_descent", {"speed_kph": 65, "weather": "clear", "traffic": "light"}),
    ("night_adaptive_cruise", {"speed_kph": 110, "weather": "night", "traffic": "medium"}),
]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SimulationOrchestrator:
    """Coordinates simulation batch submission, distributed worker execution, and artifacts."""

    def __init__(
        self,
        store: StateStore,
        artifacts: ArtifactStore,
        broker: QueueBroker,
        worker_count: int = 3,
    ) -> None:
        self.store = store
        self.artifacts = artifacts
        self.broker = broker
        self.worker_count = worker_count
        self._workers: dict[str, WorkerStatus] = {}
        self._worker_tasks: list[asyncio.Task[None]] = []
        self._running = False
        self._subscribers: set[WebSocket] = set()
        self._run_fault_rates: dict[str, float] = {}

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        for idx in range(1, self.worker_count + 1):
            wid = f"worker-{idx:02d}"
            self._workers[wid] = WorkerStatus(
                worker_id=wid, state="IDLE", last_heartbeat=_utc_now()
            )
            self._worker_tasks.append(asyncio.create_task(self._worker_loop(wid)))

    async def stop(self) -> None:
        self._running = False
        for task in self._worker_tasks:
            task.cancel()
        self._worker_tasks.clear()

    async def submit_run(self, req: SimulationSuiteRequest) -> SimulationRun:
        if req.idempotency_key:
            existing = self.store.find_by_idempotency_key(req.idempotency_key)
            if existing:
                return existing

        short_hash = hashlib.sha1(f"{req.suite_name}:{time.time_ns()}".encode()).hexdigest()[:8]
        run_id = f"sim-{short_hash}"
        run = SimulationRun(
            run_id=run_id,
            suite_name=req.suite_name,
            firmware_tag=req.firmware_tag,
            status=RunStatus.QUEUED,
            total_scenarios=req.scenario_count,
            created_at=_utc_now(),
            baseline_run_id=req.baseline_run_id,
            idempotency_key=req.idempotency_key,
        )
        self.store.save_run(run)
        self._run_fault_rates[run_id] = req.fault_rate

        for idx in range(req.scenario_count):
            name, params = SCENARIO_PROFILES[idx % len(SCENARIO_PROFILES)]
            sc_id = f"SC-{idx + 1:03d}"
            task = ScenarioTask(
                run_id=run_id,
                scenario_id=sc_id,
                scenario_name=f"{name}_{idx + 1}",
                parameters={**params, "firmware_tag": req.firmware_tag, "seed": idx + 101},
                max_retries=req.max_retries,
                logs=[f"[{_utc_now()}] Queued scenario {sc_id} ({name})"],
            )
            self.store.save_scenario(task)
            await self.broker.enqueue((run_id, sc_id))

        await self._broadcast_update(run_id)
        return run

    async def _worker_loop(self, worker_id: str) -> None:
        while self._running:
            self._workers[worker_id].last_heartbeat = _utc_now()
            item = await self.broker.dequeue(timeout_s=0.2)
            if item is None:
                self._workers[worker_id].state = "IDLE"
                self._workers[worker_id].current_task = None
                continue

            run_id, scenario_id = item
            await self._execute_task(worker_id, run_id, scenario_id)

    async def _execute_task(self, worker_id: str, run_id: str, scenario_id: str) -> None:
        scenarios = {s.scenario_id: s for s in self.store.list_scenarios(run_id)}
        task = scenarios.get(scenario_id)
        run = self.store.get_run(run_id)
        if not task or not run:
            return

        if run.status == RunStatus.QUEUED:
            run.status = RunStatus.RUNNING
            self.store.save_run(run)

        task.attempt += 1
        task.worker_id = worker_id
        task.status = ScenarioStatus.RUNNING
        task.logs.append(f"[{_utc_now()}] {worker_id} acquired lease (attempt {task.attempt})")
        self.store.save_scenario(task)

        self._workers[worker_id].state = "BUSY"
        self._workers[worker_id].current_task = f"{run_id}/{scenario_id}"
        self._workers[worker_id].last_heartbeat = _utc_now()
        await self._broadcast_update(run_id)

        # Deterministic cloud simulation workload
        t0 = time.perf_counter()
        rng = random.Random(f"{run_id}:{scenario_id}:{task.attempt}")
        sim_delay_s = rng.uniform(0.18, 0.42)
        await asyncio.sleep(sim_delay_s)

        fault_prob = self._run_fault_rates.get(run_id, 0.15)
        # Transient container error vs deterministic assertion failure
        transient_fail = rng.random() < (fault_prob * 0.65)
        hard_fail = rng.random() < (fault_prob * 0.35)

        duration_ms = round((time.perf_counter() - t0) * 1000, 1)
        task.duration_ms = duration_ms

        if (transient_fail or hard_fail) and task.attempt <= task.max_retries and transient_fail:
            backoff_s = round(0.15 * (2 ** (task.attempt - 1)), 2)
            task.status = ScenarioStatus.RETRYING
            task.error_message = "Transient worker container timeout; scheduling retry"
            task.logs.append(
                f"[{_utc_now()}] WARN: Transient failure on {worker_id}; backing off {backoff_s}s"
            )
            self.store.save_scenario(task)
            await self._broadcast_update(run_id)
            await asyncio.sleep(backoff_s)
            await self.broker.enqueue((run_id, scenario_id))
        else:
            if hard_fail or transient_fail:
                task.status = ScenarioStatus.FAILED
                task.error_message = "Lateral tracking error exceeded 0.45m threshold"
                task.kpis = {
                    "tracking_error_m": round(rng.uniform(0.48, 0.72), 4),
                    "cpu_util_pct": round(rng.uniform(72.0, 94.0), 1),
                    "min_ttc_s": round(rng.uniform(0.9, 1.4), 2),
                }
                task.logs.append(f"[{_utc_now()}] FAIL: {task.error_message}")
            else:
                task.status = ScenarioStatus.PASSED
                task.error_message = None
                task.kpis = {
                    "tracking_error_m": round(rng.uniform(0.06, 0.24), 4),
                    "cpu_util_pct": round(rng.uniform(38.0, 68.0), 1),
                    "min_ttc_s": round(rng.uniform(2.4, 4.2), 2),
                }
                task.logs.append(f"[{_utc_now()}] PASS: All KPI assertions satisfied in {duration_ms} ms")

            artifact_key = f"runs/{run_id}/{scenario_id}.json"
            task.artifact_uri = self.artifacts.put_object(artifact_key, task.model_dump_json(indent=2))
            self.store.save_scenario(task)
            self._finalize_run_if_complete(run_id)
            await self._broadcast_update(run_id)

        self._workers[worker_id].tasks_processed += 1
        self._workers[worker_id].state = "IDLE"
        self._workers[worker_id].current_task = None
        self._workers[worker_id].last_heartbeat = _utc_now()

    def _finalize_run_if_complete(self, run_id: str) -> None:
        run = self.store.get_run(run_id)
        if not run:
            return
        scenarios = self.store.list_scenarios(run_id)
        terminal = [s for s in scenarios if s.status in (ScenarioStatus.PASSED, ScenarioStatus.FAILED)]
        run.completed_scenarios = len(terminal)
        run.passed_scenarios = sum(1 for s in scenarios if s.status == ScenarioStatus.PASSED)
        run.failed_scenarios = sum(1 for s in scenarios if s.status == ScenarioStatus.FAILED)

        if len(terminal) == run.total_scenarios:
            run.finished_at = _utc_now()
            if run.failed_scenarios == 0:
                run.status = RunStatus.PASSED
            elif run.passed_scenarios == 0:
                run.status = RunStatus.FAILED
            else:
                run.status = RunStatus.PARTIAL

            baseline = self.store.get_run(run.baseline_run_id) if run.baseline_run_id else None
            analysis = invoke_post_run_lambda(run, scenarios, baseline)
            run.lambda_analysis = analysis
            run.summary_metrics = analysis["metrics"]

            junit_xml = build_junit_xml(run, scenarios)
            self.artifacts.put_object(f"runs/{run_id}/junit-report.xml", junit_xml, "application/xml")

        self.store.save_run(run)

    async def _broadcast_update(self, run_id: str) -> None:
        if not self._subscribers:
            return
        payload = json.dumps({
            "type": "run_update",
            "run_id": run_id,
            "run": self.store.get_run(run_id).model_dump() if self.store.get_run(run_id) else None,
            "workers": [w.model_dump() for w in self._workers.values()],
        })
        dead: list[WebSocket] = []
        for ws in list(self._subscribers):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._subscribers.discard(ws)

    def get_workers(self) -> list[WorkerStatus]:
        return list(self._workers.values())

    def register_ws(self, ws: WebSocket) -> None:
        self._subscribers.add(ws)

    def unregister_ws(self, ws: WebSocket) -> None:
        self._subscribers.discard(ws)
