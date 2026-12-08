"""Object-oriented cloud adapters (DynamoDB state, S3 artifacts, Redis queue)."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from .models import ScenarioTask, SimulationRun

DATA_ROOT = Path(__file__).resolve().parent.parent / "data"


class StateStore(ABC):
    """Abstract state repository modeled on DynamoDB PK/SK access patterns."""

    @abstractmethod
    def save_run(self, run: SimulationRun) -> None: ...

    @abstractmethod
    def get_run(self, run_id: str) -> SimulationRun | None: ...

    @abstractmethod
    def list_runs(self, limit: int = 30) -> list[SimulationRun]: ...

    @abstractmethod
    def find_by_idempotency_key(self, key: str) -> SimulationRun | None: ...

    @abstractmethod
    def save_scenario(self, task: ScenarioTask) -> None: ...

    @abstractmethod
    def list_scenarios(self, run_id: str) -> list[ScenarioTask]: ...


class ArtifactStore(ABC):
    """Abstract object storage modeled on S3 bucket/key layout."""

    @abstractmethod
    def put_object(self, key: str, content: str, content_type: str = "application/json") -> str: ...

    @abstractmethod
    def get_object(self, key: str) -> str | None: ...


class QueueBroker(ABC):
    """Abstract distributed task queue modeled on Redis lists."""

    @abstractmethod
    async def enqueue(self, item: tuple[str, str]) -> None: ...

    @abstractmethod
    async def dequeue(self, timeout_s: float = 0.2) -> tuple[str, str] | None: ...

    @abstractmethod
    def size(self) -> int: ...


class SqliteDynamoStore(StateStore):
    """
    Local DynamoDB-compatible table backed by SQLite using (pk, sk) key schema.
    Mirrors AWS DynamoDB single-table access without requiring cloud credentials.
    """

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (DATA_ROOT / "simcloud_dynamo.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _init_schema(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sim_table (
                    pk TEXT NOT NULL,
                    sk TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    idempotency_key TEXT,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (pk, sk)
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_idemp ON sim_table(idempotency_key)"
            )
            conn.commit()

    def save_run(self, run: SimulationRun) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO sim_table (pk, sk, entity_type, idempotency_key, created_at, payload_json)
                VALUES (?, 'META', 'RUN', ?, ?, ?)
                ON CONFLICT(pk, sk) DO UPDATE SET payload_json = excluded.payload_json
                """,
                (f"RUN#{run.run_id}", run.idempotency_key, run.created_at, run.model_dump_json()),
            )
            conn.commit()

    def get_run(self, run_id: str) -> SimulationRun | None:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT payload_json FROM sim_table WHERE pk = ? AND sk = 'META'",
                (f"RUN#{run_id}",),
            ).fetchone()
        return SimulationRun.model_validate_json(row[0]) if row else None

    def list_runs(self, limit: int = 30) -> list[SimulationRun]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT payload_json FROM sim_table WHERE entity_type = 'RUN' ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [SimulationRun.model_validate_json(r[0]) for r in rows]

    def find_by_idempotency_key(self, key: str) -> SimulationRun | None:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT payload_json FROM sim_table WHERE entity_type = 'RUN' AND idempotency_key = ?",
                (key,),
            ).fetchone()
        return SimulationRun.model_validate_json(row[0]) if row else None

    def save_scenario(self, task: ScenarioTask) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO sim_table (pk, sk, entity_type, idempotency_key, created_at, payload_json)
                VALUES (?, ?, 'SCENARIO', NULL, ?, ?)
                ON CONFLICT(pk, sk) DO UPDATE SET payload_json = excluded.payload_json
                """,
                (
                    f"RUN#{task.run_id}",
                    f"SCENARIO#{task.scenario_id}",
                    task.scenario_id,
                    task.model_dump_json(),
                ),
            )
            conn.commit()

    def list_scenarios(self, run_id: str) -> list[ScenarioTask]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT payload_json FROM sim_table WHERE pk = ? AND entity_type = 'SCENARIO' ORDER BY sk ASC",
                (f"RUN#{run_id}",),
            ).fetchall()
        return [ScenarioTask.model_validate_json(r[0]) for r in rows]


class LocalS3ArtifactStore(ArtifactStore):
    """Local S3-compatible object store (uses boto3 S3 when S3_BUCKET + AWS_ENDPOINT_URL are set)."""

    def __init__(self, root_dir: Path | None = None, bucket: str | None = None) -> None:
        self.root_dir = root_dir or (DATA_ROOT / "s3_bucket")
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.bucket = bucket or os.getenv("S3_BUCKET", "simcloud-artifacts-local")
        self._s3_client = self._try_init_s3()

    def _try_init_s3(self) -> Any | None:
        endpoint = os.getenv("AWS_ENDPOINT_URL")
        if not endpoint:
            return None
        try:
            import boto3

            client = boto3.client("s3", endpoint_url=endpoint)
            client.head_bucket(Bucket=self.bucket)
            return client
        except Exception:
            return None

    def put_object(self, key: str, content: str, content_type: str = "application/json") -> str:
        clean_key = key.lstrip("/")
        if self._s3_client is not None:
            try:
                self._s3_client.put_object(
                    Bucket=self.bucket, Key=clean_key, Body=content.encode("utf-8"), ContentType=content_type
                )
            except Exception:
                pass
        dest = self.root_dir / clean_key
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
        return f"s3://{self.bucket}/{clean_key}"

    def get_object(self, key: str) -> str | None:
        clean_key = key.lstrip("/")
        target = self.root_dir / clean_key
        if not target.exists():
            return None
        return target.read_text(encoding="utf-8")


class AsyncQueueBroker(QueueBroker):
    """Redis-backed or in-memory asyncio queue broker."""

    def __init__(self) -> None:
        self._local: asyncio.Queue[tuple[str, str]] = asyncio.Queue()
        self._redis = self._connect_redis()

    def _connect_redis(self) -> Any | None:
        redis_url = os.getenv("REDIS_URL")
        if not redis_url:
            return None
        try:
            import redis

            client = redis.Redis.from_url(redis_url, decode_responses=True, socket_timeout=1.0)
            client.ping()
            return client
        except Exception:
            return None

    async def enqueue(self, item: tuple[str, str]) -> None:
        if self._redis is not None:
            try:
                self._redis.rpush("simcloud:task_queue", json.dumps(list(item)))
                return
            except Exception:
                pass
        await self._local.put(item)

    async def dequeue(self, timeout_s: float = 0.2) -> tuple[str, str] | None:
        if self._redis is not None:
            try:
                raw = self._redis.lpop("simcloud:task_queue")
                if raw:
                    pair = json.loads(raw)
                    return (pair[0], pair[1])
                await asyncio.sleep(timeout_s)
                return None
            except Exception:
                pass
        try:
            return await asyncio.wait_for(self._local.get(), timeout=timeout_s)
        except asyncio.TimeoutError:
            return None

    def size(self) -> int:
        if self._redis is not None:
            try:
                return int(self._redis.llen("simcloud:task_queue"))
            except Exception:
                pass
        return self._local.qsize()

    def backend_mode(self) -> str:
        return "redis" if self._redis is not None else "asyncio-memory"
