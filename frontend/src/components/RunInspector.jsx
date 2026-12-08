import React, { useState } from "react";

export default function RunInspector({ detail }) {
  const [selectedScenario, setSelectedScenario] = useState(null);

  if (!detail || !detail.run) {
    return (
      <div className="card">
        <div className="card-head">
          <span className="card-title">Run &amp; Scenario Inspector</span>
        </div>
        <div className="card-body" style={{ color: "#57606a" }}>
          Select a simulation run from the left table or dispatch a new batch above.
        </div>
      </div>
    );
  }

  const { run, scenarios } = detail;
  const lambda = run.lambda_analysis;
  const metrics = lambda?.metrics || run.summary_metrics || {};
  const deltas = lambda?.baseline_deltas || {};
  const activeScenario =
    scenarios.find((s) => s.scenario_id === selectedScenario) || scenarios[0] || null;

  return (
    <div className="card">
      <div className="card-head">
        <div>
          <span className="card-title">Run Inspector: </span>
          <span className="mono" style={{ fontWeight: 600 }}>{run.run_id}</span>
          <span style={{ marginLeft: 8, color: "#57606a", fontSize: 12 }}>
            ({run.firmware_tag})
          </span>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          {lambda?.gate_decision && (
            <span className={`badge badge-${lambda.gate_decision}`}>
              LAMBDA GATE: {lambda.gate_decision}
            </span>
          )}
          {run.finished_at && (
            <a href={`/api/runs/${encodeURIComponent(run.run_id)}/junit`} download={`${run.run_id}-junit.xml`}>
              <button type="button">Download JUnit XML</button>
            </a>
          )}
        </div>
      </div>

      <div className="card-body">
        <div className="summary-bar">
          <div className="summary-box">
            <div className="lbl">Progress</div>
            <div className="val">
              {run.completed_scenarios}/{run.total_scenarios}
            </div>
          </div>
          <div className="summary-box">
            <div className="lbl">Pass Rate</div>
            <div className="val">
              {metrics.pass_rate_pct !== undefined ? `${metrics.pass_rate_pct}%` : "—"}
            </div>
          </div>
          <div className="summary-box">
            <div className="lbl">p95 Duration</div>
            <div className="val">
              {metrics.p95_duration_ms !== undefined ? `${metrics.p95_duration_ms} ms` : "—"}
            </div>
          </div>
          <div className="summary-box">
            <div className="lbl">Avg Tracking Err</div>
            <div className="val">
              {metrics.avg_tracking_error_m !== undefined ? `${metrics.avg_tracking_error_m} m` : "—"}
              {deltas.tracking_error_delta_m !== undefined && (
                <span style={{ fontSize: 11, color: deltas.tracking_error_delta_m > 0 ? "#cf222e" : "#1a7f37", marginLeft: 5 }}>
                  ({deltas.tracking_error_delta_m >= 0 ? "+" : ""}{deltas.tracking_error_delta_m}m)
                </span>
              )}
            </div>
          </div>
        </div>

        <div style={{ maxHeight: 230, overflowY: "auto", border: "1px solid #eaeef2", borderRadius: 4 }}>
          <table>
            <thead>
              <tr>
                <th>Scenario</th>
                <th>Status</th>
                <th>Attempt</th>
                <th>Worker</th>
                <th>Tracking Err</th>
                <th>Duration</th>
              </tr>
            </thead>
            <tbody>
              {scenarios.map((s) => (
                <tr
                  key={s.scenario_id}
                  className={`clickable ${activeScenario?.scenario_id === s.scenario_id ? "selected" : ""}`}
                  onClick={() => setSelectedScenario(s.scenario_id)}
                >
                  <td className="mono" style={{ fontSize: 11 }}>
                    {s.scenario_id} · {s.scenario_name}
                  </td>
                  <td>
                    <span className={`badge badge-${s.status}`}>{s.status}</span>
                  </td>
                  <td className="mono">{s.attempt}/{s.max_retries + 1}</td>
                  <td className="mono" style={{ fontSize: 11 }}>{s.worker_id || "—"}</td>
                  <td className="mono">
                    {s.kpis?.tracking_error_m !== undefined ? `${s.kpis.tracking_error_m} m` : "—"}
                  </td>
                  <td className="mono">{s.duration_ms ? `${s.duration_ms} ms` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {activeScenario && (
          <div className="log-box">
            <div style={{ fontWeight: 600, marginBottom: 4 }}>
              Logs &amp; S3 Artifact ({activeScenario.artifact_uri || "pending"})
            </div>
            {activeScenario.logs.map((line, i) => (
              <div key={i}>{line}</div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
