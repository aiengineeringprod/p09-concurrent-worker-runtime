"""Executor component: runs one claimed job under its deadline, budget and lease watch.

Returns an outcome label. Labels that imply no write ('lease_lost', 'abandoned') leave the
row to the reaper, which is the only correct behaviour once the lease is no longer ours.
"""

import asyncio
import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine

from ..errors import TASK_ERROR_CODES
from ..jobs.base import (
    BudgetExhausted,
    DeadlineExceeded,
    JobCancelled,
    JobContext,
    LeaseLost,
    SimulatedCrash,
    TransientFailure,
    Watch,
)
from ..jobs.registry import JOBS
from ..policy import retry_backoff_seconds, should_retry
from ..telemetry import record_outcome, tracer
from .lease import heartbeat_loop
from .queue import finish, record_effect, requeue


async def execute(
    engine: AsyncEngine,
    worker_id: str,
    task: dict[str, Any],
    lease_seconds: float,
    backoff_base: float = 0.2,
    backoff_cap: float = 2.0,
) -> str:
    job = JOBS[task["job_type"]]
    owner = worker_id
    watch = Watch()
    deadline = task["deadline_at"]

    async def effect(key: str) -> bool:
        return await record_effect(engine, task, owner, key)

    ctx = JobContext(
        task_id=task["id"],
        tenant_id=task["tenant_id"],
        attempt=task["attempt"],
        payload=task["payload"],
        budget_units=task["budget_units"],
        spent_units=task["spent_units"],
        deadline_at=deadline,
        watch=watch,
        record_effect=effect,
    )
    beat = asyncio.create_task(heartbeat_loop(engine, task["id"], owner, lease_seconds, watch))
    started = time.perf_counter()
    status, code, category, result, transient = "failed", "JOB_FAILED", "internal", None, False
    with tracer.start_as_current_span("job.execute") as span:
        span.set_attribute("p09.task_id", task["id"])
        span.set_attribute("p09.job_type", task["job_type"])
        span.set_attribute("p09.attempt", task["attempt"])
        try:
            if ctx.remaining_seconds() <= 0:
                raise DeadlineExceeded()
            result = await asyncio.wait_for(
                job.run(ctx), timeout=max(ctx.remaining_seconds(), 0.01)
            )
            status, code, category = "succeeded", None, None
        except LeaseLost:
            return "lease_lost"
        except SimulatedCrash:
            return "abandoned"
        except JobCancelled:
            status, code, category = "cancelled", "CANCELLED", "conflict"
        except (DeadlineExceeded, TimeoutError):
            status, code, category = "deadline_exceeded", "DEADLINE_EXCEEDED", "dependency_timeout"
        except BudgetExhausted:
            status, code, category = "budget_exhausted", "BUDGET_EXHAUSTED", "validation"
        except TransientFailure:
            transient = True
            code, category = "TRANSIENT_FAILURE", TASK_ERROR_CODES["TRANSIENT_FAILURE"]
        except Exception:  # fixed message only; exception text is never stored
            status, code, category = "failed", "JOB_FAILED", "internal"
        finally:
            beat.cancel()
        if watch.lease_lost:
            return "lease_lost"
        duration_ms = int((time.perf_counter() - started) * 1000)
        span.set_attribute("p09.outcome", status if not transient else "transient")
        spent = ctx.spent_units

        if transient:
            backoff = retry_backoff_seconds(task["attempt"], backoff_base, backoff_cap)
            now = datetime.now(UTC)
            if should_retry(
                "dependency_timeout", task["attempt"], task["max_attempts"], now, deadline, backoff
            ):
                ok = await requeue(
                    engine,
                    task,
                    owner,
                    backoff_seconds=backoff,
                    error_code=code,
                    error_category=category,
                    spent_units=spent,
                    duration_ms=duration_ms,
                )
                record_outcome("retry_scheduled")
                return "retry_scheduled" if ok else "lease_lost"
            status = "failed"

        ok = await finish(
            engine,
            task,
            owner,
            status,
            error_code=code,
            error_category=category,
            result=result,
            spent_units=spent,
            duration_ms=duration_ms,
            actor=owner,
        )
        record_outcome(status)
        return f"finished:{status}" if ok else "lease_lost"
