"""Worker slot: one concurrent lane of a worker process.

run_once performs one scheduling step: reclaim expired leases, claim a task, execute it, and
update the worker registry. run_slot loops over it with a poll interval and a crash-recovery
pause, so the UI can show busy, crashed and idle states.
"""

import asyncio
import socket
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from ..config import Settings
from .executor import execute
from .queue import claim_next
from .reaper import reclaim_expired


async def set_worker(
    engine: AsyncEngine,
    worker_id: str,
    state: str,
    current_task: str | None,
    *,
    completed: bool = False,
    abandoned: bool = False,
) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text("""
            INSERT INTO workers (id, host, state, current_task_id, heartbeat_at, completed_count, abandoned_count)
            VALUES (:id, :host, :state, CAST(:task AS uuid), now(), :c, :a)
            ON CONFLICT (id) DO UPDATE SET state = EXCLUDED.state,
              current_task_id = EXCLUDED.current_task_id, heartbeat_at = now(),
              completed_count = workers.completed_count + :c,
              abandoned_count = workers.abandoned_count + :a"""),
            {
                "id": worker_id,
                "host": socket.gethostname(),
                "state": state,
                "task": current_task,
                "c": 1 if completed else 0,
                "a": 1 if abandoned else 0,
            },
        )


async def run_once(engine: AsyncEngine, settings: Settings, worker_id: str) -> str | None:
    """One scheduling step. Returns None when there was nothing to do."""
    reclaimed = await reclaim_expired(
        engine, settings.backoff_base_seconds, settings.backoff_cap_seconds
    )
    task: dict[str, Any] | None = await claim_next(engine, worker_id, settings.lease_seconds)
    if task is None:
        return "reclaimed" if reclaimed else None
    await set_worker(engine, worker_id, "busy", task["id"])
    outcome = await execute(
        engine,
        worker_id,
        task,
        settings.lease_seconds,
        settings.backoff_base_seconds,
        settings.backoff_cap_seconds,
    )
    if outcome == "abandoned":
        await set_worker(engine, worker_id, "crashed", None, abandoned=True)
    else:
        await set_worker(engine, worker_id, "idle", None, completed=outcome.startswith("finished"))
    return outcome


async def run_slot(
    engine: AsyncEngine, settings: Settings, slot_index: int, stop: asyncio.Event
) -> None:
    worker_id = f"{settings.worker_name}-{slot_index}"
    await set_worker(engine, worker_id, "idle", None)
    last_beat = 0.0
    loop = asyncio.get_running_loop()
    while not stop.is_set():
        outcome = await run_once(engine, settings, worker_id)
        if outcome == "abandoned":
            await asyncio.sleep(settings.crash_recovery_seconds)
            await set_worker(engine, worker_id, "idle", None)
            continue
        if outcome is None and loop.time() - last_beat > 1.0:
            await set_worker(engine, worker_id, "idle", None)
            last_beat = loop.time()
        if outcome is None:
            try:
                await asyncio.wait_for(stop.wait(), timeout=settings.poll_interval_seconds)
            except TimeoutError:
                pass
    await set_worker(engine, worker_id, "stopped", None)
