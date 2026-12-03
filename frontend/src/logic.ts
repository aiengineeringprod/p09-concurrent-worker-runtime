import type { Lease, Task, TaskStatus, WorkerState } from "./types";

export const ACTIVE_STATUSES: ReadonlySet<string> = new Set(["queued", "running", "cancel_requested"]);
export const TERMINAL_STATUSES: ReadonlySet<string> = new Set([
  "succeeded", "failed", "cancelled", "deadline_exceeded", "budget_exhausted", "unknown_outcome",
]);

export type Tone = "ok" | "warn" | "bad" | "info" | "muted";

export function statusTone(status: TaskStatus): Tone {
  if (status === "succeeded") return "ok";
  if (status === "running" || status === "queued") return "info";
  if (status === "cancel_requested") return "warn";
  if (status === "cancelled") return "muted";
  return "bad";
}

export function canCancel(task: Pick<Task, "status">): boolean {
  return task.status === "queued" || task.status === "running";
}

export function isTerminal(status: string): boolean {
  return TERMINAL_STATUSES.has(status);
}

/** Fraction of the lease window still remaining, clamped to 0..1. */
export function leaseFraction(expiresAt: string, serverNow: string, leaseSeconds: number): number {
  const remainingMs = Date.parse(expiresAt) - Date.parse(serverNow);
  if (!Number.isFinite(remainingMs) || leaseSeconds <= 0) return 0;
  return Math.min(1, Math.max(0, remainingMs / (leaseSeconds * 1000)));
}

export function leaseRisk(fraction: number): Tone {
  if (fraction > 0.5) return "ok";
  if (fraction > 0.2) return "warn";
  return "bad";
}

export function workerLabel(state: WorkerState): string {
  switch (state) {
    case "busy": return "Running a task";
    case "idle": return "Waiting for work";
    case "crashed": return "Crashed, recovering";
    case "stopped": return "Stopped";
  }
}

export function sortLeases(leases: Lease[]): Lease[] {
  return [...leases].sort((a, b) => Date.parse(a.lease_expires_at) - Date.parse(b.lease_expires_at));
}

export interface JobForm {
  job_type: "echo" | "slow" | "flaky" | "side_effect";
  message: string;
  steps: number;
  step_ms: number;
  fail_times: number;
  drop_ack: boolean;
  deadline_ms: number;
  budget_units: number;
  max_attempts: number;
  priority: number;
}

export const defaultForm: JobForm = {
  job_type: "echo", message: "hello from the console", steps: 3, step_ms: 200, fail_times: 0,
  drop_ack: false, deadline_ms: 5000, budget_units: 10, max_attempts: 3, priority: 0,
};

/** Builds the submission body. Bounds mirror the API; the server still validates everything. */
export function buildSubmission(form: JobForm, purpose: string) {
  const range = (value: number, low: number, high: number, name: string) => {
    if (!Number.isInteger(value) || value < low || value > high) {
      throw new RangeError(`${name} must be between ${low} and ${high}`);
    }
    return value;
  };
  const payloadFor = (): Record<string, unknown> => {
    switch (form.job_type) {
      case "echo":
        return { message: form.message.slice(0, 200) };
      case "slow":
        return { steps: range(form.steps, 1, 5, "steps"), step_ms: range(form.step_ms, 10, 2000, "step_ms") };
      case "flaky":
        return { fail_times: range(form.fail_times, 0, 2, "fail_times") };
      case "side_effect":
        return { drop_ack: form.drop_ack };
    }
  };
  return {
    job_type: form.job_type,
    purpose,
    payload: payloadFor(),
    deadline_ms: range(form.deadline_ms, 100, 60000, "deadline_ms"),
    budget_units: range(form.budget_units, 1, 100, "budget_units"),
    max_attempts: range(form.max_attempts, 1, 5, "max_attempts"),
    priority: range(form.priority, 0, 9, "priority"),
  };
}

/** Quiz scoring. An unanswered question earns nothing. */
export function scoreAnswers(correct: number[], answers: Record<number, number>): number {
  return correct.filter((value, index) => answers[index] === value).length;
}
