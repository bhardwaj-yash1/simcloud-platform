import React, { useEffect, useState } from "react";
import DispatchPanel from "./components/DispatchPanel.jsx";
import ClusterStatus from "./components/ClusterStatus.jsx";
import RunInspector from "./components/RunInspector.jsx";

export default function App() {
  const [health, setHealth] = useState(null);
  const [runs, setRuns] = useState([]);
  const [workers, setWorkers] = useState([]);
  const [queueDepth, setQueueDepth] = useState(0);
  const [selectedRunId, setSelectedRunId] = useState(null);
  const [selectedDetail, setSelectedDetail] = useState(null);

  async function refreshAll(targetRunId) {
    const [hRes, rRes, wRes] = await Promise.all([
      fetch("/api/health").then((r) => r.json()),
      fetch("/api/runs").then((r) => r.json()),
      fetch("/api/workers").then((r) => r.json()),
    ]);
    setHealth(hRes);
    const runList = rRes.runs || [];
    setRuns(runList);
    setWorkers(wRes.workers || []);
    setQueueDepth(wRes.queue_depth ?? 0);

    const activeId = targetRunId || selectedRunId || runList[0]?.run_id;
    if (activeId) {
      setSelectedRunId(activeId);
      const dRes = await fetch(`/api/runs/${encodeURIComponent(activeId)}`).then((r) => r.json());
      setSelectedDetail(dRes);
    }
  }

  useEffect(() => {
    refreshAll().catch(() => {});

    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/runs`);
    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        if (msg.type === "run_update") {
          if (msg.workers) setWorkers(msg.workers);
          refreshAll(msg.run_id).catch(() => {});
        }
      } catch {
        // ignore
      }
    };

    const timer = setInterval(() => {
      refreshAll().catch(() => {});
    }, 2500);

    return () => {
      ws.close();
      clearInterval(timer);
    };
  }, [selectedRunId]);

  return (
    <div className="page">
      <header className="header">
        <div>
          <h1>SimCloud — Cloud Simulation &amp; Regression Platform</h1>
          <div className="header-sub">
            Distributed Worker Pool · DynamoDB/SQLite State · S3 Artifacts · AWS Lambda Regression Gate
          </div>
        </div>
        <div className="meta-strip">
          <span className="meta-pill">Queue: {health?.queue_backend || "..."}</span>
          <span className="meta-pill">State: {health?.state_store || "..."}</span>
          <span className="meta-pill">S3: {health?.artifact_bucket || "..."}</span>
        </div>
      </header>

      <div className="top-grid">
        <DispatchPanel
          runs={runs}
          onSubmitted={(created) => {
            setSelectedRunId(created.run_id);
            refreshAll(created.run_id).catch(() => {});
          }}
        />
        <ClusterStatus workers={workers} queueDepth={queueDepth} />
      </div>

      <div className="split-grid">
        <div className="card">
          <div className="card-head">
            <span className="card-title">Simulation Runs ({runs.length})</span>
            <button type="button" onClick={() => refreshAll()}>Refresh</button>
          </div>
          <div style={{ maxHeight: 420, overflowY: "auto" }}>
            <table>
              <thead>
                <tr>
                  <th>Run ID</th>
                  <th>Firmware</th>
                  <th>Status</th>
                  <th>Progress</th>
                </tr>
              </thead>
              <tbody>
                {runs.length === 0 ? (
                  <tr>
                    <td colSpan={4} style={{ textAlign: "center", color: "#57606a", padding: 24 }}>
                      No simulation runs yet. Dispatch a batch above.
                    </td>
                  </tr>
                ) : (
                  runs.map((r) => (
                    <tr
                      key={r.run_id}
                      className={`clickable ${selectedRunId === r.run_id ? "selected" : ""}`}
                      onClick={() => setSelectedRunId(r.run_id)}
                    >
                      <td className="mono">{r.run_id}</td>
                      <td className="mono" style={{ fontSize: 11 }}>{r.firmware_tag}</td>
                      <td>
                        <span className={`badge badge-${r.status}`}>{r.status}</span>
                      </td>
                      <td className="mono">
                        {r.passed_scenarios}/{r.total_scenarios} pass
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        <RunInspector detail={selectedDetail} />
      </div>
    </div>
  );
}
