"""slow: several steps with a fixed sleep each. Demonstrates deadlines and budgets."""

from typing import Any

from .base import Job, JobContext, int_field, only_fields

STEP_COST = 2


def validate(payload: dict[str, Any]) -> dict[str, Any]:
    only_fields(payload, {"steps", "step_ms"})
    return {
        "steps": int_field(payload, "steps", 1, 5, 3),
        "step_ms": int_field(payload, "step_ms", 10, 2000, 100),
    }


async def run(ctx: JobContext) -> dict[str, Any]:
    spec = validate(ctx.payload)
    for index in range(spec["steps"]):
        await ctx.step(STEP_COST, f"slow.step{index + 1}", spec["step_ms"] / 1000)
    return {"steps_completed": spec["steps"]}


JOB = Job(
    name="slow",
    description="Several steps, each costing two budget units and sleeping step_ms.",
    step_cost=STEP_COST,
    fields={"steps": "integer 1-5 (default 3)", "step_ms": "integer 10-2000 (default 100)"},
    validate=validate,
    run=run,
)
