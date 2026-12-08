"""AWS Lambda Post-Run Regression Analyzer (triggered when a simulation suite completes)."""

from __future__ import annotations

import math
from typing import Any


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


def lambda_handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    """
    AWS Lambda entrypoint.
    Input event:
      {
        "run_id": "...",
        "firmware_tag": "...",
        "scenarios": [{"status": "PASSED"|"FAILED", "duration_ms": ..., "kpis": {...}}, ...],
        "baseline_summary": {...} | None
      }
    """
    run_id = event.get("run_id", "unknown")
    scenarios = event.get("scenarios", [])
    baseline = event.get("baseline_summary") or {}

    total = len(scenarios)
    passed = sum(1 for s in scenarios if s.get("status") == "PASSED")
    pass_rate = round((passed / total) * 100.0, 2) if total else 0.0

    durations = [float(s.get("duration_ms", 0.0)) for s in scenarios]
    p95_duration_ms = _percentile(durations, 95)

    avg_err = (
        round(sum(float(s.get("kpis", {}).get("tracking_error_m", 0.0)) for s in scenarios) / total, 4)
        if total
        else 0.0
    )
    avg_cpu = (
        round(sum(float(s.get("kpis", {}).get("cpu_util_pct", 0.0)) for s in scenarios) / total, 2)
        if total
        else 0.0
    )

    deltas: dict[str, float] = {}
    if baseline:
        if "avg_tracking_error_m" in baseline:
            deltas["tracking_error_delta_m"] = round(avg_err - float(baseline["avg_tracking_error_m"]), 4)
        if "p95_duration_ms" in baseline:
            deltas["p95_duration_delta_ms"] = round(p95_duration_ms - float(baseline["p95_duration_ms"]), 2)
        if "pass_rate_pct" in baseline:
            deltas["pass_rate_delta_pct"] = round(pass_rate - float(baseline["pass_rate_pct"]), 2)

    gate_decision = "PROMOTE" if pass_rate >= 85.0 and deltas.get("tracking_error_delta_m", 0.0) <= 0.15 else "BLOCK"

    return {
        "run_id": run_id,
        "gate_decision": gate_decision,
        "metrics": {
            "total_scenarios": total,
            "passed_scenarios": passed,
            "pass_rate_pct": pass_rate,
            "p95_duration_ms": p95_duration_ms,
            "avg_tracking_error_m": avg_err,
            "avg_cpu_util_pct": avg_cpu,
        },
        "baseline_deltas": deltas,
    }
