# Architecture

## Components

```text
            X-API-Key                        claim / heartbeat / finish
 caller ──► UI (nginx) ──► API (FastAPI) ──► PostgreSQL ◄── worker-a (2 slots)
                             │  │                         ◄── worker-b (2 slots)
                             │  └─ audit, task events, workers, side effects
                             └─ /metrics gauges read from PostgreSQL
```

- **API** (`app/main.py`, `service.py`, `policy.py`): authenticates, authorises, validates, enforces submission rate limits, inserts idempotently, and serves read models. It never executes a job.
- **Queue** (`runtime/queue.py`): candidates are read in priority and age order, reordered by `fairness.py`, and claimed with a conditional `UPDATE`. Finish and requeue are fenced on the lease owner.
- **Lease** (`runtime/lease.py`): renews the lease every third of the window. A missing row sets `lease_lost`; a `cancel_requested` status sets `cancel_requested`.
- **Executor** (`runtime/executor.py`): runs one job with `asyncio.wait_for` bounded by the deadline. The job checks cancellation, lease loss, deadline and budget at each step.
- **Reaper** (`runtime/reaper.py`): reclaims expired leases. Pure `decide()` orders the outcomes: cancelled, unknown outcome, deadline exceeded, requeue, failed.
- **Slot and supervisor** (`runtime/slot.py`, `runtime/supervisor.py`): one slot runs reclaim, claim, execute and registry update in a loop. A simulated crash puts the slot in `crashed` for `CRASH_RECOVERY_SECONDS`.

## Task lifecycle

```text
queued ──claim──► running ──finish──► succeeded | failed | budget_exhausted | deadline_exceeded
  │                 │  │                                    
  │                 │  └─transient, attempts+deadline left──► queued (after backoff)
  │                 └─cancel──► cancel_requested ──step boundary──► cancelled
  └─cancel──► cancelled                                  
running ──lease expired──► reaper: unknown_outcome (effect started) | queued | failed | deadline_exceeded
```

Edges are enforced in `lifecycle.py`. Terminal states are immutable.

## Concurrency and correctness

| Concern | Mechanism |
|---|---|
| Two workers claim one task | `UPDATE ... WHERE status = 'queued' AND available_at <= now()` returns one row |
| Stale worker writes after reclaim | `WHERE lease_owner = :owner AND status IN ('running','cancel_requested')` matches zero rows |
| Double side effect | `side_effects.effect_key` primary key, `ON CONFLICT DO NOTHING` |
| Duplicate submission | `UNIQUE (tenant_id, idempotency_key)` plus stored request fingerprint |
| Runaway spend | Budget checked before each step charges |
| Runaway time | Deadline checked at each step and by `wait_for` |

## Data

Tables: `tasks`, `workers`, `task_events`, `side_effects`, `audit_events` (see `deploy/init.sql`). Payloads and results are stored for the task owner and never copied into events or audit rows.

## Observability

- Trace events: `queue.claim`, `job.finish`, `job.retry_scheduled`, `lease.reclaim`, returned by `GET /api/v1/tasks/{id}/events`.
- Audit: `task.submit`, `task.cancel`, `task.finish`, `lease.reclaim` (actor `system:reaper`).
- Metrics: `/api/v1/runtime/metrics` (tenant percentiles), `/metrics` (fleet gauges and process counters).
- OpenTelemetry spans around `job.execute`, exported when `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
