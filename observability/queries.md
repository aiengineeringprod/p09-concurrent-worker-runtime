# Querying traces and metrics

```bash
# Trace events for one task (identifiers and states only)
curl -s http://127.0.0.1:5209/api/v1/tasks/<task_id>/events -H "X-API-Key: $P09_OPERATOR_KEY"

# Tenant latency percentiles, throughput and spend
curl -s http://127.0.0.1:5209/api/v1/runtime/metrics -H "X-API-Key: $P09_OPERATOR_KEY"

# Fleet gauges (queue depth, leases, live workers), read from PostgreSQL at scrape time
curl -s http://127.0.0.1:5209/metrics | grep '^p09_'
```

Direct SQL for operators with database access:

```sql
-- Leases that will expire soon, with owners
SELECT id, tenant_id, lease_owner, lease_expires_at FROM tasks
WHERE status IN ('running','cancel_requested') ORDER BY lease_expires_at LIMIT 20;

-- Reclaim decisions over the last hour
SELECT at, span, outcome, attributes FROM task_events
WHERE span = 'lease.reclaim' AND at > now() - interval '1 hour' ORDER BY at DESC;
```
