import type { QueueItem } from "./types";
import { formatTime } from "./format";

export default function QueueLane({ items, depth }: { items: QueueItem[]; depth: number }) {
  return (
    <section className="lane card" aria-label="Queued tasks">
      <header className="lane-head">
        <h2>Queue</h2>
        <span className="count-pill">{depth} waiting</span>
      </header>
      {items.length === 0 && <p className="empty">The queue is empty. Submit a task to watch it move.</p>}
      <ol className="queue-cards">
        {items.map((item) => (
          <li key={item.id} className={`queue-card ${item.tenant_id === "other-tenant" ? "masked" : ""}`}>
            <span className="job-chip">{item.job_type}</span>
            <span className="tenant-chip">{item.tenant_id}</span>
            <small>priority {item.priority} / attempt {item.attempt + 1} / ready {formatTime(item.available_at)}</small>
          </li>
        ))}
      </ol>
    </section>
  );
}
