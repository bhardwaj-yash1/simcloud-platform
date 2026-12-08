"""Deterministic regression analysis & JUnit XML report generator."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import Element, SubElement, tostring

from .models import ScenarioStatus, ScenarioTask, SimulationRun

LAMBDA_PATH = Path(__file__).resolve().parent.parent.parent / "lambda" / "post_run_analyzer.py"


def _load_local_lambda():
    spec = importlib.util.spec_from_file_location("post_run_analyzer", LAMBDA_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.lambda_handler


_local_lambda_handler = _load_local_lambda()


def invoke_post_run_lambda(
    run: SimulationRun,
    scenarios: list[ScenarioTask],
    baseline_run: SimulationRun | None = None,
) -> dict[str, Any]:
    """Invokes AWS Lambda (via boto3 if POST_RUN_LAMBDA_ARN is set, otherwise local handler)."""
    event = {
        "run_id": run.run_id,
        "firmware_tag": run.firmware_tag,
        "scenarios": [
            {
                "scenario_id": s.scenario_id,
                "status": s.status.value,
                "duration_ms": s.duration_ms,
                "kpis": s.kpis,
            }
            for s in scenarios
        ],
        "baseline_summary": baseline_run.summary_metrics if baseline_run else None,
    }

    arn = os.getenv("POST_RUN_LAMBDA_ARN")
    if arn:
        try:
            import boto3

            client = boto3.client("lambda", endpoint_url=os.getenv("AWS_ENDPOINT_URL"))
            resp = client.invoke(FunctionName=arn, Payload=json.dumps(event).encode("utf-8"))
            return json.loads(resp["Payload"].read().decode("utf-8"))
        except Exception:
            pass

    return _local_lambda_handler(event, None)


def build_junit_xml(run: SimulationRun, scenarios: list[ScenarioTask]) -> str:
    """Produces standard JUnit XML consumed by Jenkins, GitLab CI, and GitHub Actions."""
    suite = Element(
        "testsuite",
        attrib={
            "name": f"{run.suite_name}:{run.firmware_tag}",
            "tests": str(len(scenarios)),
            "failures": str(sum(1 for s in scenarios if s.status == ScenarioStatus.FAILED)),
            "time": str(round(sum(s.duration_ms for s in scenarios) / 1000.0, 3)),
        },
    )
    for sc in scenarios:
        tc = SubElement(
            suite,
            "testcase",
            attrib={
                "classname": run.suite_name,
                "name": f"{sc.scenario_id}_{sc.scenario_name}",
                "time": str(round(sc.duration_ms / 1000.0, 3)),
            },
        )
        if sc.status == ScenarioStatus.FAILED:
            fail = SubElement(tc, "failure", attrib={"message": sc.error_message or "Assertion failed"})
            fail.text = "\n".join(sc.logs)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + tostring(suite, encoding="unicode")
