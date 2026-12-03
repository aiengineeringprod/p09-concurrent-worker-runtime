export type Role = "operator" | "viewer";
export type TaskStatus =
  | "queued" | "running" | "cancel_requested" | "succeeded" | "failed" | "cancelled"
  | "deadline_exceeded" | "budget_exhausted" | "unknown_outcome";

export interface Session {
  tenant_id: string;
  caller_id: string;
  role: Role;
}

export interface Task {
  id: string;
  tenant_id: string;
  caller_id: string;
  job_type: string;
  purpose: string;
  status: TaskStatus;
  priority: number;
  attempt: number;
  max_attempts: number;
  budget_units: number;
  spent_units: number;
  deadline_at: string;
  available_at: string;
  lease_owner: string | null;
  lease_expires_at: string | null;
  effect_started: boolean;
  error_code: string | null;
  error_category: string | null;
  result: Record<string, unknown> | null;
  correlation_id: string;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
}

export interface QueueItem {
  id: string;
  tenant_id: string;
  job_type: string;
  priority: number;
  attempt: number;
  available_at: string;
  created_at: string;
}

export interface Lease {
  task_id: string;
  tenant_id: string;
  job_type: string;
  status: string;
  lease_owner: string;
  lease_expires_at: string;
  attempt: number;
  spent_units: number;
  budget_units: number;
  effect_started: boolean;
}

export type WorkerState = "idle" | "busy" | "crashed" | "stopped";

export interface Worker {
  id: string;
  host: string;
  state: WorkerState;
  current_task_id: string | null;
  current_task_visible: boolean;
  heartbeat_at: string;
  completed_count: number;
  abandoned_count: number;
}

export interface Snapshot {
  contract: string;
  server_time: string;
  lease_seconds: number;
  queue_depth: number;
  active_leases: number;
  counts_by_status: Record<string, number>;
  queued: QueueItem[];
  leases: Lease[];
  workers: Worker[];
}

export interface TaskEvent {
  id: number;
  span: string;
  worker_id: string | null;
  attempt: number;
  outcome: string;
  duration_ms: number;
  correlation_id: string;
  attributes: Record<string, unknown>;
  at: string;
}

export interface AuditEvent {
  id: number;
  actor: string;
  action: string;
  resource: string;
  policy_version: string;
  outcome: string;
  request_id: string;
  at: string;
}

export interface JobType {
  job_type: string;
  description: string;
  step_cost: number;
  min_budget_units: number;
  payload_fields: Record<string, string>;
}

export interface RuntimeMetrics {
  tenant_id: string;
  tasks_total: number;
  counts_by_status: Record<string, number>;
  completed_last_minute: number;
  latency_ms: { p50: number | null; p95: number | null; p99: number | null };
  spent_units_total: number;
  average_attempts: number | null;
}

export interface TaxonomyEntry {
  category: string;
  retryable: boolean;
  http_status: number;
  meaning: string;
}

export interface Scenario {
  name: string;
  description: string;
  operations: number;
}

export interface SourceView {
  module: string;
  path: string;
  source: string;
}
