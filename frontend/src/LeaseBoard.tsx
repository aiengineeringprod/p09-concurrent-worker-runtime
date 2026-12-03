import { leaseFraction, leaseRisk, sortLeases } from "./logic";
import { formatSeconds } from "./format";
import type { Lease } from "./types";

export default function LeaseBoard({ leases, serverNow, leaseSeconds }: {
  leases: Lease[]; serverNow: string; leaseSeconds: number;
}) {
  return (
    <section className="lane card" aria-label="Active leases">
      <header className="lane-head">
        <h2>Leases</h2>
        <span className="count-pill">{leases.length} held / {formatSeconds(leaseSeconds)} window</span>
      </header>
      {leases.length === 0 && <p className="empty">No task is leased. Workers are idle or waiting for work.</p>}
      <ul className="lease-list">
        {sortLeases(leases).map((lease) => {
          const fraction = leaseFraction(lease.lease_expires_at, serverNow, leaseSeconds);
          const risk = leaseRisk(fraction);
          return (
            <li key={`${lease.task_id}-${lease.attempt}`} className={`lease-row ${lease.status === "cancel_requested" ? "cancelling" : ""}`}>
              <div className="lease-meta">
                <strong>{lease.task_id === "masked" ? "masked task" : lease.task_id.slice(0, 8)}</strong>
                <span className="job-chip">{lease.job_type}</span>
                <span className="tenant-chip">{lease.tenant_id}</span>
                <small>owner {lease.lease_owner} / attempt {lease.attempt}{lease.effect_started ? " / effect started" : ""}</small>
              </div>
              <div className="lease-track" role="meter" aria-label={`Lease remaining for ${lease.lease_owner}`}
                aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(fraction * 100)}>
                <span className={`lease-fill tone-${risk}`} style={{ width: `${Math.round(fraction * 100)}%` }} />
              </div>
              <small className="lease-remaining">{Math.round(fraction * 100)}% left{lease.status === "cancel_requested" ? " / cancel requested" : ""}</small>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
