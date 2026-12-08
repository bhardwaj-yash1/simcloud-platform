import React from "react";

export default function ClusterStatus({ workers, queueDepth }) {
  return (
    <div className="card">
      <div className="card-head">
        <span className="card-title">Distributed Worker Pool</span>
        <span className="mono" style={{ fontSize: 11, color: "#57606a" }}>
          Queue Depth: {queueDepth}
        </span>
      </div>
      <div>
        <table>
          <thead>
            <tr>
              <th>Worker ID</th>
              <th>State</th>
              <th>Current Lease</th>
              <th>Processed</th>
            </tr>
          </thead>
          <tbody>
            {workers.length === 0 ? (
              <tr>
                <td colSpan={4} style={{ textAlign: "center", color: "#57606a", padding: 20 }}>
                  Loading worker pool...
                </td>
              </tr>
            ) : (
              workers.map((w) => (
                <tr key={w.worker_id}>
                  <td className="mono">{w.worker_id}</td>
                  <td>
                    <span className={`badge badge-${w.state}`}>{w.state}</span>
                  </td>
                  <td className="mono" style={{ fontSize: 11, color: "#57606a" }}>
                    {w.current_task || "—"}
                  </td>
                  <td className="mono">{w.tasks_processed}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
