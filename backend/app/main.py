"""FastAPI REST & WebSocket service for the SimCloud Distributed Simulation Platform."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .cloud_adapters import AsyncQueueBroker, LocalS3ArtifactStore, SqliteDynamoStore
from .models import SimulationSuiteRequest
from .worker_pool import SimulationOrchestrator

store = SqliteDynamoStore()
artifacts = LocalS3ArtifactStore()
broker = AsyncQueueBroker()
orchestrator = SimulationOrchestrator(
    store=store,
    artifacts=artifacts,
    broker=broker,
    worker_count=int(os.getenv("WORKER_CONCURRENCY", "3")),
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await orchestrator.start()
    yield
    await orchestrator.stop()


app = FastAPI(
    title="SimCloud — Distributed Simulation & Regression Platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "queue_backend": broker.backend_mode(),
        "queue_depth": broker.size(),
        "state_store": "sqlite-dynamodb-schema",
        "artifact_bucket": artifacts.bucket,
        "workers": len(orchestrator.get_workers()),
    }


@app.post("/api/runs")
async def create_run(req: SimulationSuiteRequest) -> dict[str, Any]:
    run = await orchestrator.submit_run(req)
    return run.model_dump()


@app.get("/api/runs")
def list_runs(limit: int = 25) -> dict[str, Any]:
    return {"runs": [r.model_dump() for r in store.list_runs(limit=limit)]}


@app.get("/api/runs/{run_id}")
def get_run_detail(run_id: str) -> dict[str, Any]:
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Simulation run not found")
    scenarios = store.list_scenarios(run_id)
    return {
        "run": run.model_dump(),
        "scenarios": [s.model_dump() for s in scenarios],
    }


@app.get("/api/runs/{run_id}/junit", response_class=PlainTextResponse)
def download_junit_report(run_id: str) -> PlainTextResponse:
    xml_data = artifacts.get_object(f"runs/{run_id}/junit-report.xml")
    if xml_data is None:
        raise HTTPException(status_code=404, detail="JUnit report not ready or run not found")
    return PlainTextResponse(content=xml_data, media_type="application/xml")


@app.get("/api/runs/{run_id}/artifacts/{scenario_id}")
def get_scenario_artifact(run_id: str, scenario_id: str) -> dict[str, Any]:
    raw = artifacts.get_object(f"runs/{run_id}/{scenario_id}.json")
    if raw is None:
        raise HTTPException(status_code=404, detail="Scenario artifact not found")
    import json

    return json.loads(raw)


@app.get("/api/workers")
def list_workers() -> dict[str, Any]:
    return {
        "workers": [w.model_dump() for w in orchestrator.get_workers()],
        "queue_depth": broker.size(),
    }


@app.websocket("/ws/runs")
async def runs_websocket(websocket: WebSocket) -> None:
    await websocket.accept()
    orchestrator.register_ws(websocket)
    try:
        while True:
            msg = await websocket.receive_text()
            if msg.strip() == "ping":
                await websocket.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        orchestrator.unregister_ws(websocket)
    except Exception:
        orchestrator.unregister_ws(websocket)


FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
