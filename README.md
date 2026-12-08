# SimCloud — Distributed Cloud Simulation & Regression Platform

A cloud-native orchestration platform for dispatching parallel simulation batches across a distributed worker pool, persisting run state with DynamoDB key schemas, archiving artifacts to S3, gating builds via an AWS Lambda regression analyzer, and publishing JUnit XML reports for CI/CD pipelines.

---

## Architecture

```
┌─────────────────────────────┐      REST + WebSocket      ┌──────────────────────────────────┐
│ ReactJS Operator Console    │◄──────────────────────────►│ FastAPI Control Plane (AsyncIO)  │
│ (Dispatch, Pool, Inspector) │                            │ Idempotency + Run Orchestration  │
└─────────────────────────────┘                            └────────┬──────────────┬──────────┘
                                                                    │              │
                              ┌─────────────────────────────────────┘              │
                              ▼                                                    ▼
                 ┌──────────────────────────┐                         ┌─────────────────────────┐
                 │ QueueBroker (ABC)        │                         │ StateStore (ABC)        │
                 │ Redis List / Async Queue │                         │ DynamoDB PK/SK Schema   │
                 └────────────┬─────────────┘                         └────────────▲────────────┘
                              │                                                    │
                              ▼                                                    │
                 ┌──────────────────────────┐                                      │
                 │ Distributed Worker Pool  │──────────────────────────────────────┘
                 │ (Retries + Exponential   │
                 │  Backoff + Heartbeats)   │──────► S3 ArtifactStore (Scenario JSON + JUnit XML)
                 └────────────┬─────────────┘
                              │ On Run Completion
                              ▼
                 ┌──────────────────────────┐
                 │ AWS Lambda Analyzer      │
                 │ p95, Pass Rate, Baseline │
                 │ Delta -> PROMOTE / BLOCK │
                 └──────────────────────────┘
```

---

## Core Engineering Components

- **Object-Oriented Cloud Adapters (`backend/app/cloud_adapters.py`)**
  - `StateStore` ABC implemented by `SqliteDynamoStore` using `(PK = RUN#<id>, SK = SCENARIO#<id>)` single-table keys and an idempotency index.
  - `ArtifactStore` ABC implemented by `LocalS3ArtifactStore` (automatically uses `boto3` S3 when `AWS_ENDPOINT_URL` and `S3_BUCKET` are configured).
  - `QueueBroker` ABC implemented by `AsyncQueueBroker` (uses Redis `RPUSH`/`LPOP` when `REDIS_URL` is configured, with seamless asyncio queue fallback).
- **Distributed Worker Pool (`backend/app/worker_pool.py`)**
  - Concurrent async workers (`worker-01..N`) maintaining heartbeats, acquiring task leases, retrying transient container failures with exponential backoff, and persisting per-scenario logs and KPIs.
- **AWS Lambda Post-Run Gate & JUnit Export (`lambda/post_run_analyzer.py`, `backend/app/regression.py`)**
  - Computes pass rate, p95 duration, average tracking error, and delta vs baseline run to output a `PROMOTE` or `BLOCK` release gate decision, plus standard JUnit XML (`GET /api/runs/{run_id}/junit`).
- **Cloud & DevOps Tooling**
  - Multi-stage `Dockerfile` and `docker-compose.yml` (FastAPI + React + Redis).
  - Kubernetes manifests (`k8s/configmap.yaml`, `deployment.yaml`, `service.yaml`, `hpa.yaml`).
  - CI/CD pipelines for **Jenkins** (`Jenkinsfile`), **GitLab CI** (`.gitlab-ci.yml`), and **GitHub Actions** (`.github/workflows/ci.yml`).
  - AWS ECS Fargate task definition & least-privilege IAM policy (`infra/`).
  - Automation scripts in **Bash** (`scripts/deploy.sh`), **Windows Batch** (`scripts/run_local.bat`), and **PowerShell** (`scripts/run_local.ps1`).

---

## Quick Start

### Windows (Batch or PowerShell)
```cmd
scripts\run_local.bat
```
or:
```powershell
.\scripts\run_local.ps1
```
Open **http://127.0.0.1:8000**.

### Docker Compose (with Redis)
```bash
docker compose up --build
```

### Run Test Suite
```bash
cd backend && pytest -v
```
