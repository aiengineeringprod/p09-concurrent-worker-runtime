# Threat model (STRIDE) for the worker runtime

| Threat | Example in this system | Control | Residual risk |
|---|---|---|---|
| Spoofing | Caller presents another tenant's key | Keys map to one tenant; constant-time comparison | Leaked key grants that tenant's access; rotation is deferred |
| Tampering | Stale worker overwrites a reclaimed task | Fenced writes on lease owner and status | A bug that skips the fence would reopen this; covered by a test |
| Repudiation | Operator denies cancelling a task | Audit rows with actor, action, resource, policy version, outcome | Audit is in the same database and can be altered by a DB admin |
| Information disclosure | Other tenant's task ids in the board | Masked queue and lease rows; worker current task hidden unless own | Infrastructure counts are visible to all tenants |
| Information disclosure | Secrets or payloads in errors and traces | Fixed error messages; spans carry ids and states only | Payloads are stored for the owner and not redacted at rest |
| Denial of service | Burst from one tenant | Fair claim order; per-tenant submission rate limit; deadlines and budgets | Rate limit is per API process database count; no global limiter |
| Denial of service | Oversized payload | Payload cap 2 KiB; request body validation | Many small submissions still consume the rate budget |
| Elevation of privilege | Viewer key submits work | Role check at the enforcement point in the service | None known |
| Elevation of privilege | Payload sets role or tenant | Strict models forbid unknown fields; tenant only from the key | None known |
| Injection | Job message says "cancel everything" | Message is data; jobs have fixed step logic | None known |
| Path traversal | Knowledge endpoint asked for `../.env` | Allowlisted module names only | None known |

## Untrusted content
Task payloads, idempotency keys and correlation ids are untrusted. They are validated with patterns and bounds before use, and never interpreted as instructions.

## Human intervention
`unknown_outcome` tasks require an operator to reconcile the external system. Operators can cancel queued or running work. Key rotation procedures and reconciliation tooling are not yet implemented.

## Privacy
Retention and deletion are not implemented. Intended rule: delete `task_events`, `audit_events` and payloads older than the tenant's retention period. This is deferred.
