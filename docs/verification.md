# Verification

## Current isolated fixture Compose release

The 2026-12-06 working-tree campaign passed **117 backend, 21 frontend and 2
browser tests**, with zero skipped tests. Images, readiness, 15-path OpenAPI,
Swagger and owned-stack cleanup passed. The browser observed four worker slots,
verified the submitted flaky job itself succeeded on attempt 2 of 3, inspected
audit/learning/API pages, graded seven quiz answers and checked phone overflow.
Eight current README-linked captures are persisted.

The standalone CI runner now starts both worker services. Queue claims try every
candidate in the bounded 50-item page rather than stopping after five competing
claims. PostgreSQL regression cases cover six and twelve distinct simultaneous
claims. Targeted backend Ruff passed. PRD test links and concurrency criteria
were refreshed; acceptance boxes remain unchecked.

[Final report and sibling redacted logs](../../../quality/ci-checks/p09-browser-release/results.json).
Source SHA-256: `8c43e9eeba6de80c01698f3f18f7ae785809ac5992fd33a9dbb2d3f0ce877533`.
Owned namespace: `ci-p09-e3ca7accc280`. Earlier failed-attempt evidence is retained
in that campaign directory.
Repeat using the README's portable Compose CI command.
Credentials are temporary and example-based; the real `.env` and existing
databases/volumes were not changed. Live Azure, hosted CI, clean-checkout
reproduction, collector query, soak/multi-host load and independent acceptance remain open.

## Historical native verification

The remaining sections describe the original native run, not this campaign.

Status date: 2026-12-03. Environment: macOS, Python 3.14 virtualenv for the backend, Node 26 for the frontend, native PostgreSQL 17 on TCP port 55434. Docker was not used (see below).

## Results

| Suite | Count | Result | How it ran |
|---|---|---|---|
| Backend pytest (unit, database, adversarial, scenario replay) | 116 | 116 passed | `pytest -q` against `p09_test` on native PostgreSQL 17 |
| Frontend TypeScript | `tsc --noEmit` | clean | in the project folder |
| Frontend Vitest (logic, API client, quiz, knowledge data) | 21 | 21 passed | from a colon-free copy of the frontend folder (see Notes) |
| Frontend production build | `npm run build` | succeeded | in the project folder |
| Playwright end-to-end and screenshots | 2 tests | 2 passed | against the built UI served on 127.0.0.1:5209 and the native API on 8209 |
| Declared-workload benchmark | 300 tasks, 10 clients | all tasks reached a terminal state | `eval/load_bench.py`, results in `eval/results.json` |
| OpenAPI export | 16 operations | exported | `api/openapi.json` from the running API |
| Docker Compose | not run | not verified | the Docker engine did not respond to `docker info` within 15 seconds; it was not restarted |

## Acceptance criteria (PRD section 12)

| Criterion | Evidence | Status |
|---|---|---|
| Setup and execution from a clean checkout using documented commands | README native steps were executed in substance (schema, venv, API, workers, UI). A fresh clone was not run. | Partly verified: Docker path not run |
| API contracts and configuration are versioned | `CONTRACT_VERSION = p09.v1` returned by `/health/live`; `api/openapi.json`; `test_api.py::test_operations_contracts_and_knowledge_endpoints`, `test_api.py::test_openapi_documents_every_operation` | Verified |
| At least 10 positive, negative and boundary tests | `test_contracts.py` (bounds at 99/100, 60000/60001, budget 1 and 100, payload cap), `test_policy.py` (budget boundary 1 vs 2, rate limit 119 vs 120), `test_lifecycle.py` (allowed and forbidden edges), `test_jobs.py` (validator boundaries), plus 40+ API and DB tests | Verified (more than 10) |
| Authorization and tenant isolation tests pass | `test_api.py::test_tenants_cannot_read_or_cancel_each_others_tasks`, `test_task_list_is_scoped_to_the_callers_tenant`, `test_viewer_cannot_submit`, `test_viewer_can_read_but_not_cancel`, `test_snapshot_masks_other_tenants_queued_work`, `test_snapshot_shows_live_workers_and_hides_other_tenants_current_task`; `test_adversarial.py::test_forged_tenant_header_cannot_change_scope`, `test_same_idempotency_key_does_not_leak_across_tenants`, `test_viewer_cannot_escalate_by_submitting` | Verified |
| Timeout, retry and unknown-outcome behaviour demonstrated | Scenarios `deadline-exceeded`, `retry-then-success`, `retries-exhausted`, `budget-exhausted`, `lost-ack-unknown-outcome` in `test_scenarios.py`; `test_queue_db.py::test_expired_lease_is_requeued_then_claimed_again`, `test_expired_lease_fails_when_attempts_are_exhausted`, `test_started_side_effect_becomes_unknown_outcome_never_a_retry` | Verified |
| Traces and operational metrics are queryable | `test_queue_db.py::test_run_once_executes_a_task_and_leaves_queryable_traces`; `test_api.py::test_audit_and_metrics_read_models`; `/metrics` gauges in `test_api.py::test_operations_contracts_and_knowledge_endpoints`; live `/api/v1/runtime/metrics` during the benchmark | Verified |
| README includes architecture, local run, test, security and troubleshooting | README sections and `docs/architecture.md`, `security/threat-model.md` | Verified by document review |
| Known limitations and deferred production controls documented | README "Known limitations and deferred production controls" | Verified by document review |

## Functional requirements (PRD section 5)

| Requirement | Evidence |
|---|---|
| 1. Validated request with tenant, caller, purpose and correlation | `test_contracts.py`, `test_api.py::test_submit_creates_then_replays_idempotently`, `test_adversarial.py::test_privilege_escalation_fields_in_payload_are_refused` |
| 2. Explicit, versioned contracts | `contracts.py` (`CONTRACT_VERSION`), `api/openapi.json` |
| 3. Validate all proposals before use | `test_jobs.py::test_validators_reject_out_of_contract_payloads`, `test_policy.py::test_unknown_job_type_is_denied_by_default`, `test_policy.py::test_unknown_payload_field_is_rejected`, `test_api.py::test_unknown_job_type_is_denied_by_default` |
| 4. Deadlines, budgets, retry limits, cancellation | `test_jobs.py::test_step_refuses_to_exceed_budget_before_charging`, `test_step_observes_an_elapsed_deadline`, `test_policy.py::test_only_transient_failures_retry_and_only_within_limits`, `test_api.py::test_cancel_queued_then_second_cancel_is_a_conflict`, `test_queue_db.py::test_heartbeat_flags_lost_lease_and_relays_cancellation` |
| 5. Persist state for idempotency, recovery and audit | `test_queue_db.py::test_side_effect_ledger_is_written_once`, `test_queue_db.py::test_fencing_rejects_a_stale_owner_after_reclaim`, `test_api.py::test_submit_creates_then_replays_idempotently`, `test_api.py::test_audit_and_metrics_read_models` |
| 6. Structured result with status, evidence and error codes | Error envelope tests in `test_api.py` (401, 403, 404, 409, 422, 429); `test_errors.py::test_every_task_error_code_maps_to_a_taxonomy_category` |
| 7. Health, readiness and metrics | `test_api.py::test_operations_contracts_and_knowledge_endpoints` |
| 8. Deterministic fixtures and replayable scenarios | `fixtures/scenarios.json` (7 scenarios) replayed by `test_scenarios.py` (7 parametrised tests) |

## Adversarial and failure cases

- Duplicate submission: same idempotency key and body returns the original task (200); different body returns 409.
- Lost acknowledgement: `side_effect` with `drop_ack` leaves the task `unknown_outcome`, with no retry.
- Stale owner after reclaim: a finish from the old owner is rejected.
- Forged tenant header, cross-tenant idempotency key, hostile idempotency keys, payload that tries to set role or tenant, validation errors that must not echo values, injection text in a task message (run as data, not instructions), knowledge path traversal (404).

## Notes on how the checks were run

- **Vitest from a mirror:** the workspace path contains `:`, which breaks Vitest's jsdom suites. The frontend folder was copied to a scratch directory without `:` in its path and Vitest ran there. The same source files were used.
- **Native PostgreSQL:** a private cluster on port 55434. A shared scratch cluster was damaged during the session, so a new cluster was created in the home directory and the schema reapplied.
- **Worker processes:** two `python -m app.runtime.supervisor` processes (`worker-a`, `worker-b`, two slots each) ran against the same database during the smoke test and the benchmark. Their four leases were observed in the runtime snapshot.
- **Benchmark:** a fixture-only workload. It measures this runtime's latency and throughput, not model performance. The submit rate limit was raised for the run (`SUBMIT_RATE_PER_MINUTE`) so the declared workload was not throttled.

## Not verified

- Docker Compose: `docker compose config`, `docker compose up --build -d`, and the `/health/ready` check through the container were not run, because the Docker engine did not respond.
- Live Azure OpenAI and any Azure resource. Azure was not reachable, so none of the Azure notes were exercised.
- `deploy/azure/main.bicep` was not compiled or validated with `az bicep build`.
- OpenTelemetry OTLP export was not exercised, because no collector was running.
- The Playwright suite ran against the Vite preview server, not against the nginx container.
- A fresh clone was not used to repeat the setup.
- Load beyond 300 tasks, sustained-run soak tests, and multi-host runs were not measured.
- `unknown_outcome` reconciliation tooling does not exist yet.
