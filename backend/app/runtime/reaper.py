"""Reaper component: recovers tasks whose lease expired because the worker died or stalled.

Decision order matters:
1. cancel requested -> cancelled (nothing more to do)
2. side effect started -> unknown_outcome (never auto-retried: the remote result is unknown)
3. deadline passed -> deadline_exceeded
4. attempts remain -> queued with backoff
5. otherwise -> failed
"""

from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from ..errors import TASK_ERROR_CODES
from ..policy import retry_backoff_seconds, should_retry
from .queue import add_event


def decide(
    row: dict[str, Any], now: datetime, backoff_base: float, backoff_cap: float
) -> tuple[str, str, str]:
    """Pure decision: returns (next_status, error_code, error_category)."""
    if row["status"] == "cancel_requested":
        return "cancelled", "CANCELLED", TASK_ERROR_CODES["CANCELLED"]
    if row["effect_started"]:
        return "unknown_outcome", "UNKNOWN_OUTCOME", TASK_ERROR_CODES["UNKNOWN_OUTCOME"]
    if now >= row["deadline_at"]:
        return "deadline_exceeded", "DEADLINE_EXCEEDED", TASK_ERROR_CODES["DEADLINE_EXCEEDED"]
    backoff = retry_backoff_seconds(max(int(row["attempt"]), 1), backoff_base, backoff_cap)
    if should_retry(
        "dependency_timeout", row["attempt"], row["max_attempts"], now, row["deadline_at"], backoff
    ):
        return "queued", "LEASE_EXPIRED", TASK_ERROR_CODES["LEASE_EXPIRED"]
    return "failed", "LEASE_EXPIRED", TASK_ERROR_CODES["LEASE_EXPIRED"]


async def reclaim_expired(
    engine: AsyncEngine, backoff_base: float = 0.2, backoff_cap: float = 2.0, limit: int = 20
) -> int:
    reclaimed = 0
    async with engine.begin() as conn:
        rows = (
            await conn.execute(
                text("""
            SELECT id::text AS id, tenant_id, status, attempt, max_attempts, effect_started,
              deadline_at, lease_owner, correlation_id, spent_units, now() AS db_now
            FROM tasks WHERE status IN ('running', 'cancel_requested')
              AND lease_expires_at < now()
            ORDER BY lease_expires_at LIMIT :limit FOR UPDATE SKIP LOCKED"""),
                {"limit": limit},
            )
        ).all()
        for raw in rows:
            row = dict(raw._mapping)
            next_status, code, category = decide(row, row["db_now"], backoff_base, backoff_cap)
            if next_status == "queued":
                backoff = retry_backoff_seconds(row["attempt"], backoff_base, backoff_cap)
                await conn.execute(
                    text("""UPDATE tasks SET status = 'queued', error_code = :code,
                  error_category = :cat, lease_owner = NULL, lease_expires_at = NULL,
                  available_at = now() + make_interval(secs => :backoff), updated_at = now()
                  WHERE id = CAST(:id AS uuid)"""),
                    {"code": code, "cat": category, "backoff": backoff, "id": row["id"]},
                )
            else:
                await conn.execute(
                    text("""UPDATE tasks SET status = :status, error_code = :code,
                  error_category = :cat, lease_owner = NULL, lease_expires_at = NULL,
                  finished_at = now(), updated_at = now() WHERE id = CAST(:id AS uuid)"""),
                    {"status": next_status, "code": code, "cat": category, "id": row["id"]},
                )
            await add_event(
                conn,
                row,
                "reaper",
                "lease.reclaim",
                next_status,
                0,
                {"previous_owner": row["lease_owner"], "effect_started": row["effect_started"]},
            )
            await conn.execute(
                text("""INSERT INTO audit_events (tenant_id, actor, action, resource,
                policy_version, outcome, request_id) VALUES (:tenant, 'system:reaper', 'lease.reclaim',
                :resource, 'p09-policy-2026-12-01', :outcome, :rid)"""),
                {
                    "tenant": row["tenant_id"],
                    "resource": f"task/{row['id']}",
                    "outcome": next_status,
                    "rid": row["correlation_id"],
                },
            )
            reclaimed += 1
    return reclaimed
