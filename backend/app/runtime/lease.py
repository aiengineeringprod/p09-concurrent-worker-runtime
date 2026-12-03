"""Lease component: renews the worker's claim on a running task and relays cancellation.

Renewal happens every third of the lease. If the renewal matches no row, the lease was
reclaimed by someone else, so the watch flags the job to stop before its next step.
"""

import asyncio
from contextlib import suppress

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from ..jobs.base import Watch


async def renew_once(
    engine: AsyncEngine, task_id: str, owner: str, lease_seconds: float, watch: Watch
) -> None:
    async with engine.begin() as conn:
        status = (
            await conn.execute(
                text("""
            UPDATE tasks SET lease_expires_at = now() + make_interval(secs => :lease), updated_at = now()
            WHERE id = CAST(:id AS uuid) AND lease_owner = :owner
              AND status IN ('running', 'cancel_requested')
            RETURNING status"""),
                {"id": task_id, "owner": owner, "lease": lease_seconds},
            )
        ).scalar_one_or_none()
    if status is None:
        watch.lease_lost = True
    elif status == "cancel_requested":
        watch.cancel_requested = True


async def heartbeat_loop(
    engine: AsyncEngine, task_id: str, owner: str, lease_seconds: float, watch: Watch
) -> None:
    interval = max(lease_seconds / 3, 0.05)
    while not watch.lease_lost:
        await asyncio.sleep(interval)
        with suppress(Exception):
            await renew_once(engine, task_id, owner, lease_seconds, watch)
