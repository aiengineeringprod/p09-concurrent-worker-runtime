import { useEffect, useState } from "react";
import { callApi } from "./api";
import { formatMs } from "./format";
import type { AuditEvent, RuntimeMetrics } from "./types";

export default function AuditTrail({ apiKey }: { apiKey: string }) {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [metrics, setMetrics] = useState<RuntimeMetrics | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const [audit, stats] = await Promise.all([
          callApi<AuditEvent[]>("/api/v1/audit?limit=50", apiKey),
          callApi<RuntimeMetrics>("/api/v1/runtime/metrics", apiKey),
        ]);
        if (active) { setEvents(audit); setMetrics(stats); setError(""); }
      } catch (caught) {
        if (active) setError(caught instanceof Error ? caught.message : "Audit unavailable");
      }
    };
    void load();
    const timer = window.setInterval(load, 3000);
    return () => { active = false; window.clearInterval(timer); };
  }, [apiKey]);

  return (
    <section className="fade-in">
      <div className="section-heading">
        <span className="eyebrow">WORKSPACE / GOVERNANCE</span>
        <h1>Audit Trail</h1>
        <p>Who submitted, cancelled or finished work, under which policy version. Payloads are not recorded here.</p>
      </div>
      {error && <div className="notice" role="alert">{error}</div>}
      {metrics && <div className="metric-grid">
        <div className="card metric"><small>p50 latency</small><strong>{formatMs(metrics.latency_ms.p50)}</strong></div>
        <div className="card metric"><small>p95 latency</small><strong>{formatMs(metrics.latency_ms.p95)}</strong></div>
        <div className="card metric"><small>p99 latency</small><strong>{formatMs(metrics.latency_ms.p99)}</strong></div>
        <div className="card metric"><small>completed last minute</small><strong>{metrics.completed_last_minute}</strong></div>
        <div className="card metric"><small>units spent</small><strong>{metrics.spent_units_total}</strong></div>
        <div className="card metric"><small>average attempts</small><strong>{metrics.average_attempts ?? "no data"}</strong></div>
      </div>}
      <div className="card task-table-wrap">
        <table aria-label="Audit events">
          <thead><tr><th>When</th><th>Actor</th><th>Action</th><th>Resource</th><th>Outcome</th><th>Policy</th></tr></thead>
          <tbody>
            {events.length === 0 && <tr><td colSpan={6}>No audit events yet.</td></tr>}
            {events.map((event) => (
              <tr key={event.id}>
                <td>{new Date(event.at).toLocaleTimeString([], { hour12: false })}</td>
                <td>{event.actor}</td>
                <td>{event.action}</td>
                <td>{event.resource}</td>
                <td>{event.outcome}</td>
                <td><small>{event.policy_version}</small></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
