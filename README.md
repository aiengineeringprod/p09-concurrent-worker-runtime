# P09 | Concurrent Worker Runtime

Run isolated, bounded jobs through a tenant-fair queue. Worker processes claim tasks under leases, enforce deadlines, budgets and cancellation, retry only transient failures and record unknown remote outcomes instead of guessing.

## Run with Docker Compose (primary path)

```bash
cp .env.example .env                       # then fill each value with: openssl rand -hex 32
docker compose up --build -d
curl -s http://127.0.0.1:5209/health/ready # via the UI proxy; expect {"status":"ready"}
```

Open **http://127.0.0.1:5209**, choose *Connect* with `P09_OPERATOR_KEY` from `.env`, and use the Runtime Board, Task Console and Audit Trail. Swagger UI is at http://127.0.0.1:5209/docs.

Compose starts `db` (PostgreSQL 16), `api` (FastAPI), two worker processes `worker-a` and `worker-b` (two slots each) and `ui` (nginx serving the React build and proxying `/api`). The API and database are not published.

> The original build ran natively while Docker was unavailable. Current isolated fixture
> Compose/browser evidence is recorded in [the verification report](docs/verification.md).

### Screenshots

| View | Capture |
|---|---|
| Knowledge Base, About this Project | ![Knowledge Base](docs/screenshots/knowledge-base.png) |
| Code Explained (allowlisted source) | ![Code Explained](docs/screenshots/code-explained.png) |
| Runtime Board: queue, leases, workers | ![Runtime Board](docs/screenshots/runtime-board.png) |
| Task Console with trace timeline | ![Task Console](docs/screenshots/task-console.png) |
| Audit Trail and latency metrics | ![Audit Trail](docs/screenshots/audit-trail.png) |
| API Explorer (live OpenAPI) | ![API Explorer](docs/screenshots/api-explorer.png) |
| Check My Understanding | ![Check My Understanding](docs/screenshots/understanding.png) |
| Phone width | ![Mobile](docs/screenshots/mobile.png) |

## What it demonstrates

- **Leases:** a claim is one conditional `UPDATE`. A heartbeat renews the lease at one third of its window and reports cancellation or a lost lease to the running job.
- **Claim contention:** each poll examines up to 50 ready candidates in tenant-fair order.
  Losing earlier candidates to other workers does not prematurely stop the remaining claims.
- **Fairness:** candidates are ordered by the tenant's in-flight leases, then priority, then age.
- **Bounds:** every task has a deadline, a budget in units and a maximum attempt count. Each job step is checked before it charges.
- **Recovery:** an expired lease is requeued with backoff while attempts remain, or ends as `failed`, `deadline_exceeded` or `cancelled`. A lease that expires after a side effect started ends as `unknown_outcome` and is never retried automatically.
- **Tenancy and access:** tenant and caller come only from the `X-API-Key`. Viewers read; operators submit and cancel. Unknown job types, unknown fields and tenant identities in bodies are refused.
- **Evidence:** trace events per task, a tenant audit trail, latency percentiles and Prometheus gauges read from PostgreSQL.

See [docs/architecture.md](docs/architecture.md), [docs/ADR](docs/ADR), and [security/threat-model.md](security/threat-model.md).

## Local run without Docker

Requires Python 3.11+, Node 22+ and PostgreSQL 16 or 17 reachable on TCP.

```bash
createdb p09 && psql -d p09 -f deploy/init.sql
cd backend && python3 -m venv .venv && . .venv/bin/activate && pip install -e '.[test]'
set -a; . ../.env; set +a
export DATABASE_URL=postgresql+asyncpg://p09:$POSTGRES_PASSWORD@127.0.0.1:5432/p09
export AUTH_KEYS="{\"$P09_OPERATOR_KEY\":{\"tenant_id\":\"learning-lab\",\"caller_id\":\"local-engineer\",\"role\":\"operator\"},\"$P09_VIEWER_KEY\":{\"tenant_id\":\"learning-lab\",\"caller_id\":\"local-auditor\",\"role\":\"viewer\"},\"$P09_PARTNER_KEY\":{\"tenant_id\":\"partner-team\",\"caller_id\":\"partner-engineer\",\"role\":\"operator\"}}"
uvicorn app.main:app --host 127.0.0.1 --port 8209          # API
python -m app.runtime.supervisor                            # worker, run one or more
cd ../frontend && npm ci && P09_API_URL=http://127.0.0.1:8209 npm run build \
  && node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 5209
```

## Tests

```bash
# Backend: unit and database tests (database tests need a disposable database named p09_test*)
cd backend && TEST_DATABASE_URL=postgresql+asyncpg://p09@127.0.0.1:5432/p09_test python -m pytest -q
# Frontend
cd frontend && node node_modules/typescript/bin/tsc --noEmit && node node_modules/vitest/vitest.mjs run
# End-to-end and screenshots against the running UI
cd frontend && P09_OPERATOR_KEY=... node node_modules/@playwright/test/cli.js test
# Declared-workload benchmark against the running API
P09_API_KEY=... python eval/load_bench.py --tasks 300 --clients 10
# Scenario replay (deterministic fixtures) runs inside the backend test suite
```

Vitest is run from a copy of the frontend folder without `:` in its path, because the colon in the workspace path breaks jsdom suites. See [docs/verification.md](docs/verification.md).

## API

All operations under `/api/v1` except health and metrics need `X-API-Key`. `POST /api/v1/tasks` also needs `Idempotency-Key`.

| Method and path | Purpose |
|---|---|
| `POST /api/v1/tasks` | Submit a bounded job (201 new, 200 replay, 409 key reused with another body) |
| `GET /api/v1/tasks`, `GET /api/v1/tasks/{id}` | Read the tenant's tasks |
| `POST /api/v1/tasks/{id}/cancel` | Cancel queued immediately, or request cancellation of a running task |
| `GET /api/v1/tasks/{id}/events` | Ordered trace events for one task |
| `GET /api/v1/runtime/snapshot` | Queue, leases and workers (other tenants masked) |
| `GET /api/v1/runtime/metrics` | Tenant p50/p95/p99 latency, throughput and spend |
| `GET /api/v1/audit` | Tenant audit trail |
| `GET /api/v1/job-types`, `GET /api/v1/taxonomy`, `GET /api/v1/scenarios` | Contracts |
| `GET /health/live`, `GET /health/ready`, `GET /metrics` | Operations |

Swagger UI: `/docs`. Raw spec: `/openapi.json` (exported to [api/openapi.json](api/openapi.json)).

Job types: `echo`, `slow`, `flaky`, `side_effect`. The allowlist is deny by default.

## Troubleshooting

- **`AUTHENTICATION_REQUIRED`:** the key is missing, or it is not in `AUTH_KEYS`. Keys must be at least 32 characters and must not start with `replace-`.
- **`RATE_LIMITED` (429):** a tenant exceeded `SUBMIT_RATE_PER_MINUTE` in the last 60 seconds. Raise it for benchmarks only.
- **Tasks stay `queued`:** no worker is running, or every slot is busy. The Runtime Board shows live workers. A worker heartbeat older than 60 seconds disappears from the board.
- **`unknown_outcome`:** a side effect started and the lease then expired. This is deliberate. Reconcile the external system before any re-submission.
- **`database` readiness fails:** check `DATABASE_URL` and that `deploy/init.sql` has been applied.
- **Vitest fails with jsdom errors from a path containing `:`:** run from a copy without a colon in its path.

## Known limitations and deferred controls

- Fixture jobs only. Azure OpenAI is not called. Live Azure was not verified.
- Single PostgreSQL primary, no partitioning or archival. Retention and deletion jobs are described in the threat model but not implemented.
- No OTLP collector in Compose. Spans are created and exported only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
- No MCP server or A2A agent card. The runtime is a job queue, not an agent, so these standards do not apply to this slice.
- Crash simulation marks spend as unpersisted for the crashed attempt, so `spent_units` can under-count work done before a simulated crash.
- Production controls deferred: key rotation, mTLS between services, per-tenant quotas beyond submission rate, dead-letter queue, and reconciliation tooling for `unknown_outcome`.

## Repository layout

```text
backend/app/        contracts, lifecycle, policy, fairness, service, store, main
backend/app/runtime queue (claim), lease (heartbeat), executor, reaper, slot, supervisor
backend/app/jobs/   one file per job type plus the base contract and the allowlist
backend/tests/      unit tests, database tests, adversarial tests, scenario replay
frontend/src/       React console: Knowledge Base, Runtime Board, Task Console, Audit, quiz
fixtures/           replayable scenario script
deploy/             init.sql schema and Azure notes
docs/               architecture, verification, ADRs, screenshots
security/           threat model
observability/      how to query traces and metrics
eval/               declared-workload benchmark and its results
```

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
This project also runs Playwright scenarios; install frontend dependencies and Chromium before running locally.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p09 --browser
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
