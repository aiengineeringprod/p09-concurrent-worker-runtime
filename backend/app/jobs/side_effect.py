"""side_effect: records one external side effect keyed by task id.

The effect key is written to the side-effect ledger before the commit step. If the worker
dies after that point (drop_ack fault injection), the reaper cannot know whether the effect
was applied, so the task becomes unknown_outcome and is never retried automatically.
"""

from typing import Any

from .base import Job, JobContext, SimulatedCrash, only_fields


def validate(payload: dict[str, Any]) -> dict[str, Any]:
    only_fields(payload, {"drop_ack"})
    drop_ack = payload.get("drop_ack", False)
    if not isinstance(drop_ack, bool):
        raise ValueError("drop_ack must be a boolean")
    return {"drop_ack": drop_ack}


async def run(ctx: JobContext) -> dict[str, Any]:
    spec = validate(ctx.payload)
    await ctx.step(1, "side_effect.prepare", 0.02)
    first_time = await ctx.record_effect(f"{ctx.task_id}:charge")
    if spec["drop_ack"] and ctx.attempt == 1:
        raise SimulatedCrash()
    await ctx.step(2, "side_effect.commit", 0.02)
    return {"effect_recorded": first_time}


JOB = Job(
    name="side_effect",
    description="Records one ledger effect before commit. drop_ack simulates a lost reply.",
    step_cost=1,
    fields={"drop_ack": "boolean (default false): crash after the effect starts"},
    validate=validate,
    run=run,
)
