import { Cpu, Moon, TriangleAlert } from "lucide-react";
import { workerLabel } from "./logic";
import { formatTime } from "./format";
import type { Worker } from "./types";

export default function WorkerCard({ worker }: { worker: Worker }) {
  const Icon = worker.state === "crashed" ? TriangleAlert : worker.state === "idle" ? Moon : Cpu;
  return (
    <article className={`worker-card state-${worker.state}`} aria-label={`Worker ${worker.id}, ${workerLabel(worker.state)}`}>
      <div className="worker-head">
        <span className="worker-ring" aria-hidden="true"><Icon size={18} /></span>
        <div>
          <strong>{worker.id}</strong>
          <small>{worker.host}</small>
        </div>
        <span className={`status status-${worker.state}`}><span />{workerLabel(worker.state)}</span>
      </div>
      <dl className="worker-facts">
        <div><dt>Current task</dt><dd>{worker.current_task_visible && worker.current_task_id ? worker.current_task_id.slice(0, 8) : worker.current_task_id ? "other tenant" : "none"}</dd></div>
        <div><dt>Completed</dt><dd>{worker.completed_count}</dd></div>
        <div><dt>Abandoned</dt><dd>{worker.abandoned_count}</dd></div>
        <div><dt>Heartbeat</dt><dd>{formatTime(worker.heartbeat_at)}</dd></div>
      </dl>
    </article>
  );
}
