"""Job contract. A job is a bounded, cooperative unit of work that checks the runtime
between steps for cancellation, lease loss, deadline and budget."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


class JobCancelled(Exception):
    """The caller requested cancellation."""


class DeadlineExceeded(Exception):
    """The task deadline passed before the job finished."""


class BudgetExhausted(Exception):
    """The next step would exceed the task budget."""


class TransientFailure(Exception):
    """A retryable dependency failure."""


class LeaseLost(Exception):
    """Another owner now holds the lease. This worker must stop without writing."""


class SimulatedCrash(Exception):
    """Fault injection: the worker process dies after a side effect started."""


class Watch:
    """Read-only view of the lease flags maintained by the heartbeat loop."""

    def __init__(self) -> None:
        self.cancel_requested = False
        self.lease_lost = False


@dataclass
class JobContext:
    task_id: str
    tenant_id: str
    attempt: int
    payload: dict[str, Any]
    budget_units: int
    spent_units: int
    deadline_at: datetime
    watch: Watch
    record_effect: Callable[[str], Awaitable[bool]]
    trace: list[str] = field(default_factory=list)

    def remaining_seconds(self) -> float:
        return (self.deadline_at - datetime.now(UTC)).total_seconds()

    async def step(self, cost: int, label: str, seconds: float = 0.0) -> None:
        """One bounded unit of work. Checks happen before any cost is charged."""
        if self.watch.lease_lost:
            raise LeaseLost()
        if self.watch.cancel_requested:
            raise JobCancelled()
        if self.remaining_seconds() <= 0:
            raise DeadlineExceeded()
        if self.spent_units + cost > self.budget_units:
            raise BudgetExhausted()
        self.spent_units += cost
        self.trace.append(label)
        if seconds > 0:
            await asyncio.sleep(seconds)


@dataclass(frozen=True)
class Job:
    name: str
    description: str
    step_cost: int
    fields: dict[str, str]
    validate: Callable[[dict[str, Any]], dict[str, Any]]
    run: Callable[[JobContext], Awaitable[dict[str, Any]]]


def only_fields(payload: dict[str, Any], allowed: set[str]) -> None:
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown payload fields are not allowed: {', '.join(unknown)}")


def int_field(payload: dict[str, Any], key: str, low: int, high: int, default: int) -> int:
    value = payload.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} must be an integer")
    if not low <= value <= high:
        raise ValueError(f"{key} must be between {low} and {high}")
    return value
