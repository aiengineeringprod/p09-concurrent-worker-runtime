import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Ban, Send } from "lucide-react";
import { ApiError, callApi, newIdempotencyKey } from "./api";
import { buildSubmission, canCancel, defaultForm, statusTone } from "./logic";
import type { JobForm } from "./logic";
import { formatMs, formatTime, statusLabel } from "./format";
import type { JobType, Task, TaskEvent } from "./types";

export const JOB_CHOICES: JobForm["job_type"][] = ["echo", "slow", "flaky", "side_effect"];

export default function TaskConsole({ apiKey, canWrite }: { apiKey: string; canWrite: boolean }) {
  const [form, setForm] = useState<JobForm>(defaultForm);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [events, setEvents] = useState<TaskEvent[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [jobTypes, setJobTypes] = useState<JobType[]>([]);

  useEffect(() => {
    void callApi<JobType[]>("/api/v1/job-types", apiKey).then(setJobTypes).catch(() => setJobTypes([]));
  }, [apiKey]);

  useEffect(() => {
    let active = true;
    const load = () => callApi<Task[]>("/api/v1/tasks?limit=20", apiKey)
      .then((rows) => { if (active) setTasks(rows); })
      .catch(() => undefined);
    void load();
    const timer = window.setInterval(load, 2000);
    return () => { active = false; window.clearInterval(timer); };
  }, [apiKey]);

  useEffect(() => {
    if (!selected) { setEvents([]); return; }
    let active = true;
    const load = () => callApi<TaskEvent[]>(`/api/v1/tasks/${selected}/events`, apiKey)
      .then((rows) => { if (active) setEvents(rows); })
      .catch(() => undefined);
    void load();
    const timer = window.setInterval(load, 1500);
    return () => { active = false; window.clearInterval(timer); };
  }, [apiKey, selected]);

  const update = <K extends keyof JobForm>(key: K, value: JobForm[K]) => setForm({ ...form, [key]: value });

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setMessage("");
    try {
      const body = buildSubmission(form, `Console submission for ${form.job_type}`);
      const task = await callApi<Task>("/api/v1/tasks", apiKey, {
        method: "POST", body, idempotencyKey: newIdempotencyKey("console"),
      });
      setMessage(`Queued ${task.job_type} as ${task.id.slice(0, 8)}.`);
      setSelected(task.id);
    } catch (caught) {
      setError(caught instanceof ApiError ? `${caught.code}: ${caught.message}` : "Submission failed");
    }
  };

  const cancel = async (task: Task) => {
    try {
      await callApi<Task>(`/api/v1/tasks/${task.id}/cancel`, apiKey, { method: "POST" });
      setMessage(`Cancellation requested for ${task.id.slice(0, 8)}.`);
    } catch (caught) {
      setError(caught instanceof ApiError ? `${caught.code}: ${caught.message}` : "Cancel failed");
    }
  };

  const choices = jobTypes.length ? jobTypes.map((j) => j.job_type) : JOB_CHOICES;
  return (
    <section className="fade-in">
      <div className="section-heading">
        <span className="eyebrow">WORKSPACE / TASKS</span>
        <h1>Task Console</h1>
        <p>Submit bounded jobs with explicit deadlines and budgets. Each submission carries its own idempotency key.</p>
      </div>
      <div className="console-grid">
        <form className="card console-form" onSubmit={submit} aria-label="Submit a task">
          <label>Job type
            <select value={form.job_type} onChange={(e) => update("job_type", e.target.value as JobForm["job_type"])}>
              {choices.map((name) => <option key={name} value={name}>{name}</option>)}
            </select>
          </label>
          {form.job_type === "echo" && <label>Message
            <input value={form.message} maxLength={200} onChange={(e) => update("message", e.target.value)} />
          </label>}
          {form.job_type === "slow" && <div className="pair">
            <label>Steps<input type="number" min={1} max={5} value={form.steps} onChange={(e) => update("steps", Number(e.target.value))} /></label>
            <label>Step ms<input type="number" min={10} max={2000} value={form.step_ms} onChange={(e) => update("step_ms", Number(e.target.value))} /></label>
          </div>}
          {form.job_type === "flaky" && <label>Fail times
            <input type="number" min={0} max={2} value={form.fail_times} onChange={(e) => update("fail_times", Number(e.target.value))} />
          </label>}
          {form.job_type === "side_effect" && <label className="check">
            <input type="checkbox" checked={form.drop_ack} onChange={(e) => update("drop_ack", e.target.checked)} /> Drop the acknowledgement after the effect starts
          </label>}
          <div className="pair">
            <label>Deadline ms<input type="number" min={100} max={60000} value={form.deadline_ms} onChange={(e) => update("deadline_ms", Number(e.target.value))} /></label>
            <label>Budget units<input type="number" min={1} max={100} value={form.budget_units} onChange={(e) => update("budget_units", Number(e.target.value))} /></label>
          </div>
          <div className="pair">
            <label>Max attempts<input type="number" min={1} max={5} value={form.max_attempts} onChange={(e) => update("max_attempts", Number(e.target.value))} /></label>
            <label>Priority<input type="number" min={0} max={9} value={form.priority} onChange={(e) => update("priority", Number(e.target.value))} /></label>
          </div>
          <button className="primary" type="submit" disabled={!canWrite}><Send size={15} /> Submit task</button>
          {!canWrite && <p className="muted-note">This credential is a viewer. Viewers can read tasks but cannot submit.</p>}
          {message && <p className="ok-note" role="status">{message}</p>}
          {error && <p className="error-note" role="alert">{error}</p>}
        </form>
        <div className="card task-table-wrap">
          <table aria-label="Recent tasks">
            <thead><tr><th>Task</th><th>Job</th><th>Status</th><th>Attempt</th><th>Spent</th><th>Finished</th><th /></tr></thead>
            <tbody>
              {tasks.length === 0 && <tr><td colSpan={7}>No tasks yet.</td></tr>}
              {tasks.map((task) => (
                <tr key={task.id} className={selected === task.id ? "selected-row" : ""} onClick={() => setSelected(task.id)}>
                  <td><button className="link-button" onClick={() => setSelected(task.id)}>{task.id.slice(0, 8)}</button></td>
                  <td>{task.job_type}</td>
                  <td><span className={`status status-${statusTone(task.status)}`}><span />{statusLabel(task.status)}</span></td>
                  <td>{task.attempt} / {task.max_attempts}</td>
                  <td>{task.spent_units} / {task.budget_units}</td>
                  <td>{formatTime(task.finished_at)}</td>
                  <td>{canWrite && canCancel(task) && <button className="icon-button" aria-label={`Cancel ${task.id.slice(0, 8)}`} onClick={(e) => { e.stopPropagation(); void cancel(task); }}><Ban size={14} /></button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {selected && <div className="timeline" aria-label="Trace events">
            <h2>Trace for {selected.slice(0, 8)}</h2>
            {events.length === 0 && <p className="empty">No events yet. Events appear when a worker claims the task.</p>}
            <ol>{events.map((event) => (
              <li key={event.id}>
                <strong>{event.span}</strong> <span>{event.outcome}</span>
                <small>{event.worker_id ?? "system"} / attempt {event.attempt} / {formatMs(event.duration_ms)} / {formatTime(event.at)}</small>
              </li>
            ))}</ol>
          </div>}
        </div>
      </div>
    </section>
  );
}
