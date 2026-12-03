"""Queue component: claims the next task for a worker and writes fenced state transitions.

Every write that finishes or requeues a task is conditioned on the lease owner. A worker
whose lease was reclaimed cannot overwrite the new owner's state (fencing).
"""

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from ..fairness import Candidate, order_candidates
from ..lifecycle import assert_transition

CLAIM_WINDOW = 5
CANDIDATE_LIMIT = 50


async def claim_next(
    engine: AsyncEngine, worker_id: str, lease_seconds: float
) -> dict[str, Any] | None:
    """Claim one queued task using tenant-fair ordering. Returns None when nothing is ready."""
    async with engine.begin() as conn:
        rows = (
            await conn.execute(
                text("""
            SELECT id::text AS id, tenant_id, priority, created_at FROM tasks
            WHERE status = 'queued' AND available_at <= now()
            ORDER BY priority DESC, created_at LIMIT :limit"""),
                {"limit": CANDIDATE_LIMIT},
            )
        ).all()
        running = {
            row.tenant_id: int(row.n)
            for row in (
                await conn.execute(
                    text(
                        "SELECT tenant_id, count(*) AS n FROM tasks WHERE status IN ('running','cancel_requested') "
                        "GROUP BY tenant_id"
                    )
                )
            ).all()
        }
        candidates = [Candidate(r.id, r.tenant_id, r.priority, r.created_at) for r in rows]
        for candidate in order_candidates(candidates, running)[:CLAIM_WINDOW]:
            claimed = (
                await conn.execute(
                    text("""
                UPDATE tasks SET status = 'running', attempt = attempt + 1, lease_owner = :worker,
                  lease_expires_at = now() + make_interval(secs => :lease), updated_at = now()
                WHERE id = CAST(:id AS uuid) AND status = 'queued' AND available_at <= now()
                RETURNING id::text AS id, tenant_id, caller_id, job_type, purpose, payload::text AS payload, status,
                  priority, attempt, max_attempts, budget_units, spent_units, deadline_at,
                  effect_started, correlation_id, lease_owner, lease_expires_at"""),
                    {"id": candidate.task_id, "worker": worker_id, "lease": lease_seconds},
                )
            ).first()
            if claimed is not None:
                task = dict(claimed._mapping)
                task["payload"] = json.loads(task["payload"])
                await add_event(
                    conn,
                    task,
                    worker_id,
                    "queue.claim",
                    "claimed",
                    0,
                    {"lease_seconds": lease_seconds},
                )
                return task
    return None


async def add_event(
    conn: AsyncConnection,
    task: dict[str, Any],
    worker_id: str | None,
    span: str,
    outcome: str,
    duration_ms: int,
    attributes: dict[str, Any] | None = None,
) -> None:
    await conn.execute(
        text("""
        INSERT INTO task_events (task_id, tenant_id, span, worker_id, attempt, outcome, duration_ms,
          correlation_id, attributes)
        VALUES (CAST(:task AS uuid), :tenant, :span, :worker, :attempt, :outcome, :dur, :corr,
          CAST(:attrs AS jsonb))"""),
        {
            "task": task["id"],
            "tenant": task["tenant_id"],
            "span": span,
            "worker": worker_id,
            "attempt": task["attempt"],
            "outcome": outcome,
            "dur": duration_ms,
            "corr": task["correlation_id"],
            "attrs": json.dumps(attributes or {}),
        },
    )


async def record_effect(engine: AsyncEngine, task: dict[str, Any], owner: str, key: str) -> bool:
    """Write the side-effect ledger row once. Returns True only for the first writer."""
    async with engine.begin() as conn:
        inserted = (
            await conn.execute(
                text("""
            INSERT INTO side_effects (effect_key, tenant_id, task_id, attempt)
            VALUES (:key, :tenant, CAST(:task AS uuid), :attempt)
            ON CONFLICT (effect_key) DO NOTHING RETURNING effect_key"""),
                {
                    "key": key,
                    "tenant": task["tenant_id"],
                    "task": task["id"],
                    "attempt": task["attempt"],
                },
            )
        ).first()
        await conn.execute(
            text("""
            UPDATE tasks SET effect_started = true, updated_at = now()
            WHERE id = CAST(:id AS uuid) AND lease_owner = :owner"""),
            {"id": task["id"], "owner": owner},
        )
        return inserted is not None


async def finish(
    engine: AsyncEngine,
    task: dict[str, Any],
    owner: str,
    status: str,
    *,
    error_code: str | None,
    error_category: str | None,
    result: dict[str, Any] | None,
    spent_units: int,
    duration_ms: int,
    actor: str,
) -> bool:
    """Move a leased task to a terminal status. False means the lease was already lost."""
    assert_transition(_current(task), status)
    async with engine.begin() as conn:
        row = (
            await conn.execute(
                text("""
            UPDATE tasks SET status = :status, error_code = :code, error_category = :category,
              result = CAST(:result AS jsonb), spent_units = :spent, lease_owner = NULL,
              lease_expires_at = NULL, finished_at = now(), updated_at = now()
            WHERE id = CAST(:id AS uuid) AND lease_owner = :owner
              AND status IN ('running', 'cancel_requested')
            RETURNING id"""),
                {
                    "status": status,
                    "code": error_code,
                    "category": error_category,
                    "result": json.dumps(result) if result is not None else None,
                    "spent": spent_units,
                    "id": task["id"],
                    "owner": owner,
                },
            )
        ).first()
        if row is None:
            return False
        await add_event(
            conn,
            task,
            owner,
            "job.finish",
            status,
            duration_ms,
            {"error_code": error_code, "spent_units": spent_units},
        )
        await conn.execute(
            text("""INSERT INTO audit_events (tenant_id, actor, action, resource,
            policy_version, outcome, request_id) VALUES (:tenant, :actor, 'task.finish',
            :resource, 'p09-policy-2026-12-01', :outcome, :rid)"""),
            {
                "tenant": task["tenant_id"],
                "actor": actor,
                "resource": f"task/{task['id']}",
                "outcome": status,
                "rid": task["correlation_id"],
            },
        )
        return True


async def requeue(
    engine: AsyncEngine,
    task: dict[str, Any],
    owner: str,
    *,
    backoff_seconds: float,
    error_code: str,
    error_category: str,
    spent_units: int,
    duration_ms: int,
) -> bool:
    """Schedule the next attempt after backoff. Lease is released; attempt count is kept."""
    assert_transition(_current(task), "queued")
    async with engine.begin() as conn:
        row = (
            await conn.execute(
                text("""
            UPDATE tasks SET status = 'queued', error_code = :code, error_category = :category,
              spent_units = :spent, lease_owner = NULL, lease_expires_at = NULL,
              available_at = now() + make_interval(secs => :backoff), updated_at = now()
            WHERE id = CAST(:id AS uuid) AND lease_owner = :owner AND status = 'running'
            RETURNING id"""),
                {
                    "code": error_code,
                    "category": error_category,
                    "spent": spent_units,
                    "backoff": backoff_seconds,
                    "id": task["id"],
                    "owner": owner,
                },
            )
        ).first()
        if row is None:
            return False
        await add_event(
            conn,
            task,
            owner,
            "job.retry_scheduled",
            "queued",
            duration_ms,
            {"error_code": error_code, "backoff_seconds": backoff_seconds},
        )
        return True


def _current(task: dict[str, Any]) -> str:
    return str(task["status"])
