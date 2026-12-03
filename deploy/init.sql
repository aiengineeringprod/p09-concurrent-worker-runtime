-- P09 schema. Idempotent: safe to run on every start. No semicolons inside comments or strings.
CREATE TABLE IF NOT EXISTS tasks (
  id uuid PRIMARY KEY,
  tenant_id text NOT NULL,
  caller_id text NOT NULL,
  job_type text NOT NULL,
  purpose text NOT NULL,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  status text NOT NULL CHECK (status IN ('queued','running','cancel_requested','succeeded','failed','cancelled','deadline_exceeded','budget_exhausted','unknown_outcome')),
  priority integer NOT NULL DEFAULT 0 CHECK (priority BETWEEN 0 AND 9),
  attempt integer NOT NULL DEFAULT 0,
  max_attempts integer NOT NULL CHECK (max_attempts BETWEEN 1 AND 5),
  budget_units integer NOT NULL CHECK (budget_units BETWEEN 1 AND 100),
  spent_units integer NOT NULL DEFAULT 0,
  deadline_at timestamptz NOT NULL,
  available_at timestamptz NOT NULL DEFAULT now(),
  lease_owner text,
  lease_expires_at timestamptz,
  effect_started boolean NOT NULL DEFAULT false,
  error_code text,
  error_category text,
  result jsonb,
  idempotency_key text NOT NULL,
  request_fingerprint text NOT NULL,
  correlation_id text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  CONSTRAINT tasks_idempotency_unique UNIQUE (tenant_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS tasks_queue_idx ON tasks (status, available_at, priority DESC, created_at);
CREATE INDEX IF NOT EXISTS tasks_lease_idx ON tasks (status, lease_expires_at);
CREATE INDEX IF NOT EXISTS tasks_tenant_created_idx ON tasks (tenant_id, created_at DESC);
CREATE TABLE IF NOT EXISTS workers (
  id text PRIMARY KEY,
  host text NOT NULL,
  state text NOT NULL CHECK (state IN ('idle','busy','crashed','stopped')),
  current_task_id uuid,
  started_at timestamptz NOT NULL DEFAULT now(),
  heartbeat_at timestamptz NOT NULL DEFAULT now(),
  completed_count integer NOT NULL DEFAULT 0,
  abandoned_count integer NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS task_events (
  id bigserial PRIMARY KEY,
  task_id uuid NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  tenant_id text NOT NULL,
  span text NOT NULL,
  worker_id text,
  attempt integer NOT NULL DEFAULT 0,
  outcome text NOT NULL,
  duration_ms integer NOT NULL DEFAULT 0,
  correlation_id text NOT NULL,
  attributes jsonb NOT NULL DEFAULT '{}'::jsonb,
  at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS task_events_task_idx ON task_events (task_id, id);
CREATE TABLE IF NOT EXISTS side_effects (
  effect_key text PRIMARY KEY,
  tenant_id text NOT NULL,
  task_id uuid NOT NULL,
  attempt integer NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS audit_events (
  id bigserial PRIMARY KEY,
  tenant_id text NOT NULL,
  actor text NOT NULL,
  action text NOT NULL,
  resource text NOT NULL,
  policy_version text NOT NULL,
  outcome text NOT NULL,
  request_id text NOT NULL,
  at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS audit_tenant_idx ON audit_events (tenant_id, id DESC);
