# ADR 0001: Lease-based claims in PostgreSQL

**Status:** accepted. **Date:** 2026-12-03.

## Context
Several worker processes must take tasks from one queue without a second broker, and a dead worker must not strand its task.

## Decision
Use the `tasks` table as the queue. A claim is one conditional `UPDATE` that sets `status = 'running'`, the lease owner and an expiry. Heartbeats extend the expiry. Finish and requeue are conditioned on the owner. The reaper uses `FOR UPDATE SKIP LOCKED` to reclaim expired leases.

## Consequences
- Fewer moving parts, and the same transaction covers state, events and audit.
- Throughput is bounded by PostgreSQL. The benchmark in `eval/` records measured numbers for the declared workload only.
- Lease expiry depends on database time (`now()`), which avoids clock skew between worker containers.

## Alternatives considered
A dedicated broker (for example RabbitMQ or Redis streams) gives higher throughput but splits state across two stores, which complicates the audit and idempotency guarantees this slice demonstrates.
