"""Persistence for tasks, events, audit, workers and read models. All tenant-scoped reads
take the tenant from the authenticated principal, never from the request body."""

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from .contracts import TaskCreate
from .policy import POLICY_VERSION

TASK_COLUMNS = """
  id::text AS id, tenant_id, caller_id, job_type, purpose, status, priority, attempt,
  max_attempts, budget_units, spent_units, deadline_at, available_at, lease_owner,
  lease_expires_at, effect_started, error_code, error_category, result, correlation_id,
  created_at, updated_at, finished_at
"""


JSON_COLUMNS = ("payload", "result", "attributes")


def _plain(row: Any) -> dict[str, Any]:
    data = dict(row._mapping)
    for key in JSON_COLUMNS:
        if isinstance(data.get(key), str):
            data[key] = json.loads(data[key])
    return data


class Store:
    def __init__(self, engine: AsyncEngine):
        self.engine = engine

    async def ping(self) -> None:
        async with self.engine.connect() as conn:
            await conn.execute(text("SELECT 1 FROM tasks LIMIT 0"))

    async def insert_task(
        self,
        tenant: str,
        caller: str,
        body: TaskCreate,
        fingerprint: str,
        task_id: str,
        idem_key: str,
    ) -> dict[str, Any] | None:
        """Insert a queued task. Returns None when the tenant idempotency key already exists."""
        async with self.engine.begin() as conn:
            result = await conn.execute(
                text(f"""
                INSERT INTO tasks (id, tenant_id, caller_id, job_type, purpose, payload, status,
                  priority, max_attempts, budget_units, deadline_at, idempotency_key,
                  request_fingerprint, correlation_id)
                VALUES (CAST(:id AS uuid), :tenant, :caller, :job_type, :purpose,
                  CAST(:payload AS jsonb), 'queued', :priority, :max_attempts, :budget_units,
                  now() + make_interval(secs => :deadline_s), :idem, :fp, :corr)
                ON CONFLICT (tenant_id, idempotency_key) DO NOTHING
                RETURNING {TASK_COLUMNS}
                """),
                {
                    "id": task_id,
                    "tenant": tenant,
                    "caller": caller,
                    "job_type": body.job_type,
                    "purpose": body.purpose,
                    "payload": json.dumps(body.payload),
                    "priority": body.priority,
                    "max_attempts": body.max_attempts,
                    "budget_units": body.budget_units,
                    "deadline_s": body.deadline_ms / 1000,
                    "idem": idem_key,
                    "fp": fingerprint,
                    "corr": body.correlation_id,
                },
            )
            row = result.first()
            return _plain(row) if row else None

    async def find_by_idempotency(self, tenant: str, key: str) -> dict[str, Any] | None:
        async with self.engine.connect() as conn:
            row = (
                await conn.execute(
                    text(
                        f"SELECT {TASK_COLUMNS}, request_fingerprint FROM tasks "
                        "WHERE tenant_id = :tenant AND idempotency_key = :key"
                    ),
                    {"tenant": tenant, "key": key},
                )
            ).first()
            return _plain(row) if row else None

    async def get_task(self, tenant: str, task_id: str) -> dict[str, Any] | None:
        async with self.engine.connect() as conn:
            row = (
                await conn.execute(
                    text(
                        f"SELECT {TASK_COLUMNS} FROM tasks WHERE id = CAST(:id AS uuid) AND tenant_id = :tenant"
                    ),
                    {"id": task_id, "tenant": tenant},
                )
            ).first()
            return _plain(row) if row else None

    async def list_tasks(self, tenant: str, status: str | None, limit: int) -> list[dict[str, Any]]:
        async with self.engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(f"""SELECT {TASK_COLUMNS} FROM tasks WHERE tenant_id = :tenant
                AND (CAST(:status AS text) IS NULL OR status = CAST(:status AS text))
                ORDER BY created_at DESC LIMIT :limit"""),
                    {"tenant": tenant, "status": status, "limit": limit},
                )
            ).all()
            return [_plain(row) for row in rows]

    async def list_events(self, tenant: str, task_id: str) -> list[dict[str, Any]] | None:
        async with self.engine.connect() as conn:
            owned = (
                await conn.execute(
                    text(
                        "SELECT 1 FROM tasks WHERE id = CAST(:id AS uuid) AND tenant_id = :tenant"
                    ),
                    {"id": task_id, "tenant": tenant},
                )
            ).first()
            if owned is None:
                return None
            rows = (
                await conn.execute(
                    text("""SELECT id, span, worker_id, attempt, outcome, duration_ms, correlation_id,
                attributes, at FROM task_events WHERE task_id = CAST(:id AS uuid) ORDER BY id"""),
                    {"id": task_id},
                )
            ).all()
            return [_plain(row) for row in rows]

    async def list_audit(self, tenant: str, limit: int) -> list[dict[str, Any]]:
        async with self.engine.connect() as conn:
            rows = (
                await conn.execute(
                    text("""SELECT id, actor, action, resource, policy_version, outcome, request_id, at
                FROM audit_events WHERE tenant_id = :tenant ORDER BY id DESC LIMIT :limit"""),
                    {"tenant": tenant, "limit": limit},
                )
            ).all()
            return [_plain(row) for row in rows]

    async def recent_submissions(self, tenant: str) -> int:
        async with self.engine.connect() as conn:
            value = (
                await conn.execute(
                    text(
                        "SELECT count(*) FROM tasks WHERE tenant_id = :tenant "
                        "AND created_at > now() - interval '60 seconds'"
                    ),
                    {"tenant": tenant},
                )
            ).scalar_one()
            return int(value)

    async def add_audit(
        self,
        conn: AsyncConnection,
        tenant: str,
        actor: str,
        action: str,
        resource: str,
        outcome: str,
        request_id: str,
    ) -> None:
        await conn.execute(
            text("""INSERT INTO audit_events (tenant_id, actor, action, resource, policy_version,
            outcome, request_id) VALUES (:tenant, :actor, :action, :resource, :policy, :outcome, :rid)"""),
            {
                "tenant": tenant,
                "actor": actor,
                "action": action,
                "resource": resource,
                "policy": POLICY_VERSION,
                "outcome": outcome,
                "rid": request_id,
            },
        )

    async def add_event(
        self,
        conn: AsyncConnection,
        *,
        task_id: str,
        tenant: str,
        span: str,
        worker_id: str | None,
        attempt: int,
        outcome: str,
        duration_ms: int,
        correlation_id: str,
        attributes: dict[str, Any] | None = None,
    ) -> None:
        # Attributes carry identifiers and states only. Payloads and results are never traced.
        await conn.execute(
            text("""INSERT INTO task_events (task_id, tenant_id, span, worker_id, attempt, outcome,
            duration_ms, correlation_id, attributes) VALUES (CAST(:task AS uuid), :tenant, :span,
            :worker, :attempt, :outcome, :dur, :corr, CAST(:attrs AS jsonb))"""),
            {
                "task": task_id,
                "tenant": tenant,
                "span": span,
                "worker": worker_id,
                "attempt": attempt,
                "outcome": outcome,
                "dur": duration_ms,
                "corr": correlation_id,
                "attrs": json.dumps(attributes or {}),
            },
        )

    async def audit(
        self, tenant: str, actor: str, action: str, resource: str, outcome: str, request_id: str
    ) -> None:
        async with self.engine.begin() as conn:
            await self.add_audit(conn, tenant, actor, action, resource, outcome, request_id)

    async def cancel(self, tenant: str, task_id: str) -> dict[str, Any] | None:
        """queued -> cancelled immediately; running -> cancel_requested for the lease owner."""
        async with self.engine.begin() as conn:
            row = (
                await conn.execute(
                    text(f"""UPDATE tasks SET
                  status = CASE WHEN status = 'queued' THEN 'cancelled' ELSE 'cancel_requested' END,
                  finished_at = CASE WHEN status = 'queued' THEN now() ELSE finished_at END,
                  error_code = CASE WHEN status = 'queued' THEN 'CANCELLED' ELSE error_code END,
                  updated_at = now()
                WHERE id = CAST(:id AS uuid) AND tenant_id = :tenant
                  AND status IN ('queued', 'running')
                RETURNING {TASK_COLUMNS}"""),
                    {"id": task_id, "tenant": tenant},
                )
            ).first()
            return _plain(row) if row else None

    async def task_state(self, tenant: str, task_id: str) -> str | None:
        async with self.engine.connect() as conn:
            return (
                await conn.execute(
                    text(
                        "SELECT status FROM tasks WHERE id = CAST(:id AS uuid) AND tenant_id = :tenant"
                    ),
                    {"id": task_id, "tenant": tenant},
                )
            ).scalar_one_or_none()

    async def snapshot(self, lease_seconds: float, limit: int = 30) -> dict[str, Any]:
        """Cross-tenant infrastructure view. The service layer masks other tenants' rows."""
        async with self.engine.connect() as conn:
            now = (await conn.execute(text("SELECT now() AS t"))).scalar_one()
            counts = (
                await conn.execute(
                    text(
                        "SELECT status, count(*) AS n FROM tasks WHERE status IN "
                        "('queued','running','cancel_requested') GROUP BY status"
                    )
                )
            ).all()
            queued = (
                await conn.execute(
                    text("""SELECT id::text AS id, tenant_id, job_type, priority, attempt, available_at,
                created_at FROM tasks WHERE status = 'queued' AND available_at <= now()
                ORDER BY priority DESC, created_at LIMIT :limit"""),
                    {"limit": limit},
                )
            ).all()
            leases = (
                await conn.execute(
                    text("""SELECT id::text AS task_id, tenant_id, job_type, status, lease_owner,
                lease_expires_at, attempt, spent_units, budget_units, effect_started
                FROM tasks WHERE status IN ('running','cancel_requested') AND lease_owner IS NOT NULL
                ORDER BY lease_expires_at LIMIT :limit"""),
                    {"limit": limit},
                )
            ).all()
            workers = (
                await conn.execute(
                    text("""SELECT w.id, w.host, w.state, w.current_task_id::text AS current_task_id,
                t.tenant_id AS current_tenant, w.heartbeat_at, w.completed_count, w.abandoned_count
                FROM workers w LEFT JOIN tasks t ON t.id = w.current_task_id
                WHERE w.heartbeat_at > now() - interval '60 seconds' ORDER BY w.id LIMIT :limit"""),
                    {"limit": limit},
                )
            ).all()
        return {
            "server_time": now,
            "lease_seconds": lease_seconds,
            "queue_depth": sum(int(r.n) for r in counts if r.status == "queued"),
            "counts_by_status": {r.status: int(r.n) for r in counts},
            "queued": [_plain(r) for r in queued],
            "leases": [_plain(r) for r in leases],
            "workers": [_plain(w) for w in workers],
        }

    async def metrics(self, tenant: str) -> dict[str, Any]:
        async with self.engine.connect() as conn:
            counts = (
                await conn.execute(
                    text(
                        "SELECT status, count(*) AS n, COALESCE(sum(spent_units),0) AS spent, "
                        "COALESCE(avg(attempt),0) AS attempts FROM tasks WHERE tenant_id = :tenant "
                        "GROUP BY status"
                    ),
                    {"tenant": tenant},
                )
            ).all()
            latency = (
                await conn.execute(
                    text("""SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY ms) AS p50,
                percentile_cont(0.95) WITHIN GROUP (ORDER BY ms) AS p95,
                percentile_cont(0.99) WITHIN GROUP (ORDER BY ms) AS p99
                FROM (SELECT EXTRACT(EPOCH FROM (finished_at - created_at)) * 1000 AS ms
                FROM tasks WHERE tenant_id = :tenant AND status = 'succeeded'
                AND finished_at IS NOT NULL) s"""),
                    {"tenant": tenant},
                )
            ).one()
            last_minute = (
                await conn.execute(
                    text(
                        "SELECT count(*) FROM tasks WHERE tenant_id = :tenant AND status = 'succeeded' "
                        "AND finished_at > now() - interval '60 seconds'"
                    ),
                    {"tenant": tenant},
                )
            ).scalar_one()
        by_status = {r.status: int(r.n) for r in counts}
        total = sum(by_status.values())
        spent = sum(int(r.spent) for r in counts)
        attempts = [float(r.attempts) for r in counts if r.n]
        average = round(sum(attempts) / len(attempts), 2) if attempts else None

        def _round(value: Any) -> float | None:
            return None if value is None else round(float(value), 1)

        return {
            "tenant_id": tenant,
            "tasks_total": total,
            "counts_by_status": by_status,
            "completed_last_minute": int(last_minute),
            "latency_ms": {
                "p50": _round(latency.p50),
                "p95": _round(latency.p95),
                "p99": _round(latency.p99),
            },
            "spent_units_total": spent,
            "average_attempts": average,
        }

    async def gauges(self) -> dict[str, int]:
        async with self.engine.connect() as conn:
            row = (
                await conn.execute(
                    text("""SELECT
              (SELECT count(*) FROM tasks WHERE status = 'queued') AS queue_depth,
              (SELECT count(*) FROM tasks WHERE status IN ('running','cancel_requested')) AS leases,
              (SELECT count(*) FROM workers WHERE heartbeat_at > now() - interval '15 seconds'
                AND state <> 'stopped') AS workers""")
                )
            ).one()
        return {
            "queue_depth": int(row.queue_depth),
            "leases": int(row.leases),
            "workers": int(row.workers),
        }
