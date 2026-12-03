"""Replayable scenarios. A scenario is a versioned script of operations run against the real
database through the real service and runtime. It is deterministic for a single process:
claims are explicit, and drain runs until no work is pending.

Operations: submit, claim (hold a lease without executing), cancel, drain.
"""

import asyncio
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncEngine

from .config import Settings
from .contracts import Principal, TaskCreate
from .db import create_engine
from .runtime.executor import execute
from .runtime.queue import claim_next
from .runtime.slot import run_once
from .service import cancel_task, submit_task
from .store import Store

SCENARIO_CONTRACT = "p09.scenarios.v1"
DRAIN_TIMEOUT_SECONDS = 10.0


def fixtures_path() -> Path:
    here = Path(__file__).resolve()
    for candidate in (
        here.parents[2] / "fixtures" / "scenarios.json",
        here.parents[1] / "fixtures" / "scenarios.json",
    ):
        if candidate.exists():
            return candidate
    raise FileNotFoundError("fixtures/scenarios.json not found")


def load_scenarios() -> dict[str, Any]:
    import json

    data = json.loads(fixtures_path().read_text(encoding="utf-8"))
    if data.get("contract") != SCENARIO_CONTRACT:
        raise ValueError("unsupported scenario contract")
    return data


async def _pending(engine: AsyncEngine) -> int:
    from sqlalchemy import text

    async with engine.connect() as conn:
        return int(
            (
                await conn.execute(
                    text(
                        "SELECT count(*) FROM tasks WHERE status IN ('queued','running','cancel_requested')"
                    )
                )
            ).scalar_one()
        )


async def replay(
    engine: AsyncEngine, settings: Settings, scenario: dict[str, Any]
) -> dict[str, Any]:
    """Run one scenario and return the observed result in the same shape as its expectations."""
    store = Store(engine)
    run_settings = Settings(
        database_url=settings.database_url,
        auth_keys=settings.auth_keys,
        lease_seconds=float(scenario.get("lease_seconds", settings.lease_seconds)),
        backoff_base_seconds=0.05,
        backoff_cap_seconds=0.2,
        submit_rate_per_minute=settings.submit_rate_per_minute,
    )
    labels: dict[str, tuple[str, str]] = {}
    claim_order: list[str] = []
    held: list[tuple[str, dict[str, Any]]] = []
    by_task: dict[str, str] = {}

    for op in scenario["ops"]:
        kind = op["op"]
        if kind == "submit":
            principal = Principal(
                tenant_id=op["tenant"], caller_id="replay-caller", role="operator"
            )
            body = TaskCreate(
                job_type=op["job_type"],
                purpose=f"Replay {scenario['name']}",
                payload=op.get("payload", {}),
                deadline_ms=op.get("deadline_ms", 5000),
                budget_units=op.get("budget_units", 10),
                max_attempts=op.get("max_attempts", 3),
                priority=op.get("priority", 0),
            )
            row, _ = await submit_task(
                store, run_settings, principal, body, str(uuid4()), "replay-0001"
            )
            labels[op["label"]] = (op["tenant"], row["id"])
            by_task[row["id"]] = op["label"]
        elif kind == "claim":
            task = await claim_next(engine, "replay-held", run_settings.lease_seconds)
            if task is None:
                raise RuntimeError("scenario expected a claimable task")
            claim_order.append(by_task[task["id"]])
            held.append(("replay-held", task))
        elif kind == "cancel":
            tenant, task_id = labels[op["label"]]
            await cancel_task(
                store,
                Principal(tenant_id=tenant, caller_id="replay-caller", role="operator"),
                task_id,
                "replay-0002",
            )
        elif kind == "drain":
            for worker_id, task in held:
                await execute(
                    engine,
                    worker_id,
                    task,
                    run_settings.lease_seconds,
                    run_settings.backoff_base_seconds,
                    run_settings.backoff_cap_seconds,
                )
            held.clear()
            started = time.monotonic()
            while time.monotonic() - started < DRAIN_TIMEOUT_SECONDS:
                outcome = await run_once(engine, run_settings, "replay-1")
                if outcome is None:
                    if await _pending(engine) == 0:
                        break
                    await asyncio.sleep(0.05)
        else:
            raise ValueError(f"unknown scenario operation {kind}")

    observed: dict[str, Any] = {}
    for label, (tenant, task_id) in labels.items():
        row = await store.get_task(tenant, task_id)
        observed[label] = {
            "status": row["status"],
            "attempt": row["attempt"],
            "error_code": row["error_code"],
            "spent_units": row["spent_units"],
            "effect_started": row["effect_started"],
        }
    return {"claim_order": claim_order, "labels": observed}


async def replay_named(settings: Settings, name: str) -> dict[str, Any]:
    scenario = next(s for s in load_scenarios()["scenarios"] if s["name"] == name)
    engine = create_engine(settings.database_url)
    try:
        return await replay(engine, settings, scenario)
    finally:
        await engine.dispose()
