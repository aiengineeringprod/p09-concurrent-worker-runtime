"""echo: the smallest job. One step, returns a bounded message. Used for smoke and fairness tests."""

from typing import Any

from .base import Job, JobContext, only_fields


def validate(payload: dict[str, Any]) -> dict[str, Any]:
    only_fields(payload, {"message"})
    message = payload.get("message", "hello")
    if not isinstance(message, str) or len(message) > 200:
        raise ValueError("message must be a string of at most 200 characters")
    return {"message": message}


async def run(ctx: JobContext) -> dict[str, Any]:
    await ctx.step(1, "echo.reply")
    return {"message": ctx.payload.get("message", "hello")}


JOB = Job(
    name="echo",
    description="One bounded step that returns the message it was given.",
    step_cost=1,
    fields={"message": "string, at most 200 characters (default hello)"},
    validate=validate,
    run=run,
)
