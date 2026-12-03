import { useEffect, useState } from "react";
import { Activity, Layers, Radio, Users } from "lucide-react";
import { callApi } from "./api";
import LeaseBoard from "./LeaseBoard";
import QueueLane from "./QueueLane";
import WorkerCard from "./WorkerCard";
import type { Snapshot } from "./types";

export const POLL_INTERVAL_MS = 1500;

export default function RuntimeBoard({ apiKey }: { apiKey: string }) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const next = await callApi<Snapshot>("/api/v1/runtime/snapshot", apiKey);
        if (active) { setSnapshot(next); setError(""); }
      } catch (caught) {
        if (active) setError(caught instanceof Error ? caught.message : "Snapshot unavailable");
      }
    };
    void load();
    const timer = window.setInterval(load, POLL_INTERVAL_MS);
    return () => { active = false; window.clearInterval(timer); };
  }, [apiKey]);

  if (!snapshot) {
    return <section className="fade-in"><div className="section-heading"><span className="eyebrow">RUNTIME</span><h1>Runtime Board</h1><p>{error || "Loading the live runtime state."}</p></div></section>;
  }
  const busy = snapshot.workers.filter((w) => w.state === "busy").length;
  return (
    <section className="fade-in runtime-board">
      <div className="section-heading">
        <span className="eyebrow">RUNTIME / LIVE</span>
        <h1>Runtime Board</h1>
        <p>Queued work, held leases and worker slots, refreshed every {POLL_INTERVAL_MS / 1000} seconds. Other tenants are masked.</p>
      </div>
      {error && <div className="notice" role="alert">{error}</div>}
      <div className="stat-row">
        <div className="stat card"><Layers size={18} /><strong>{snapshot.queue_depth}</strong><small>queued</small></div>
        <div className="stat card"><Activity size={18} /><strong>{snapshot.active_leases}</strong><small>leases held</small></div>
        <div className="stat card"><Users size={18} /><strong>{busy} / {snapshot.workers.length}</strong><small>slots busy</small></div>
        <div className="stat card"><Radio size={18} /><strong>{snapshot.lease_seconds}s</strong><small>lease window</small></div>
      </div>
      <div className="flow-strip" aria-hidden="true">
        <span className="flow-dot" /><span className="flow-dot delay-1" /><span className="flow-dot delay-2" />
      </div>
      <div className="board-grid">
        <QueueLane items={snapshot.queued} depth={snapshot.queue_depth} />
        <LeaseBoard leases={snapshot.leases} serverNow={snapshot.server_time} leaseSeconds={snapshot.lease_seconds} />
      </div>
      <h2 className="section-subheading">Workers</h2>
      <div className="worker-grid">
        {snapshot.workers.length === 0 && <p className="empty">No worker has reported in the last minute. Start the worker service.</p>}
        {snapshot.workers.map((worker) => <WorkerCard key={worker.id} worker={worker} />)}
      </div>
    </section>
  );
}
