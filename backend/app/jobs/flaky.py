"""flaky: fails with a transient error a fixed number of times, then succeeds.

Exercises bounded retries: the failure is classified as retryable and the attempt
count, backoff and deadline decide whether another attempt is scheduled.
"""

from typing import Any

from .base import Job, JobContext, TransientFailure, int_field, only_fields


def validate(payload: dict[str, Any]) -> dict[str, Any]:
    only_fields(payload, {"fail_times"})
    return {"fail_times": int_field(payload, "fail_times", 0, 2, 0)}


async def run(ctx: JobContext) -> dict[str, Any]:
    fail_times = validate(ctx.payload)["fail_times"]
    if ctx.attempt <= fail_times:
        raise TransientFailure("simulated dependency timeout")
    await ctx.step(1, "flaky.work", 0.02)
    return {"succeeded_on_attempt": ctx.attempt}


JOB = Job(
    name="flaky",
    description="Fails transiently for fail_times attempts, then succeeds.",
    step_cost=1,
    fields={"fail_times": "integer 0-2 (default 0)"},
    validate=validate,
    run=run,
)
