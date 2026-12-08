import React, { useState } from "react";

export default function DispatchPanel({ runs, onSubmitted }) {
  const [suiteName, setSuiteName] = useState("highway-cruise-regression");
  const [firmwareTag, setFirmwareTag] = useState("v2.4.1-rc3");
  const [scenarioCount, setScenarioCount] = useState(6);
  const [maxRetries, setMaxRetries] = useState(2);
  const [faultRate, setFaultRate] = useState(0.15);
  const [baselineRunId, setBaselineRunId] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const completedRuns = runs.filter((r) => ["PASSED", "PARTIAL", "FAILED"].includes(r.status));

  async function handleSubmit(e) {
    e.preventDefault();
    setSubmitting(true);
    try {
      const res = await fetch("/api/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          suite_name: suiteName,
          firmware_tag: firmwareTag,
          scenario_count: Number(scenarioCount),
          max_retries: Number(maxRetries),
          fault_rate: Number(faultRate),
          baseline_run_id: baselineRunId || null,
        }),
      });
      if (res.ok) {
        const created = await res.json();
        onSubmitted(created);
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="card">
      <div className="card-head">
        <span className="card-title">Dispatch Cloud Simulation Batch</span>
        <span className="mono" style={{ fontSize: 11, color: "#57606a" }}>
          POST /api/runs
        </span>
      </div>
      <div className="card-body">
        <form onSubmit={handleSubmit}>
          <div className="form-grid">
            <div className="field">
              <label>Simulation Suite</label>
              <input value={suiteName} onChange={(e) => setSuiteName(e.target.value)} required />
            </div>
            <div className="field">
              <label>Build / Firmware Tag</label>
              <input value={firmwareTag} onChange={(e) => setFirmwareTag(e.target.value)} required />
            </div>
            <div className="field">
              <label>Scenarios (1–30)</label>
              <input
                type="number"
                min="1"
                max="30"
                value={scenarioCount}
                onChange={(e) => setScenarioCount(e.target.value)}
              />
            </div>
            <div className="field">
              <label>Max Retries</label>
              <input
                type="number"
                min="0"
                max="4"
                value={maxRetries}
                onChange={(e) => setMaxRetries(e.target.value)}
              />
            </div>
            <div className="field">
              <label>Fault Injection Rate</label>
              <select value={faultRate} onChange={(e) => setFaultRate(e.target.value)}>
                <option value="0">0% (Clean)</option>
                <option value="0.15">15% (Nominal)</option>
                <option value="0.4">40% (Stress)</option>
              </select>
            </div>
            <div className="field">
              <label>Baseline Run (Regression Diff)</label>
              <select value={baselineRunId} onChange={(e) => setBaselineRunId(e.target.value)}>
                <option value="">None</option>
                {completedRuns.map((r) => (
                  <option key={r.run_id} value={r.run_id}>
                    {r.run_id} ({r.firmware_tag})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div style={{ marginTop: 12, display: "flex", justifyContent: "flex-end" }}>
            <button type="submit" className="btn-primary" disabled={submitting}>
              {submitting ? "Dispatching..." : "Dispatch Simulation Suite"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
