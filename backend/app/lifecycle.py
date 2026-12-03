"""Task state machine. Every status change is checked here before it is written."""

from typing import Final

from .contracts import TERMINAL_STATUSES

ALLOWED: Final[dict[str, frozenset[str]]] = {
    "queued": frozenset({"running", "cancelled"}),
    "running": frozenset(
        {
            "succeeded",
            "failed",
            "queued",
            "cancel_requested",
            "cancelled",
            "deadline_exceeded",
            "budget_exhausted",
            "unknown_outcome",
        }
    ),
    "cancel_requested": frozenset(
        {
            "cancelled",
            "succeeded",
            "failed",
            "deadline_exceeded",
            "budget_exhausted",
            "unknown_outcome",
            "queued",
        }
    ),
}


class InvalidTransition(Exception):
    """Raised when code tries to move a task along an edge that does not exist."""


def can_transition(source: str, target: str) -> bool:
    return target in ALLOWED.get(source, frozenset())


def assert_transition(source: str, target: str) -> None:
    if source in TERMINAL_STATUSES:
        raise InvalidTransition(f"terminal status {source} is immutable")
    if not can_transition(source, target):
        raise InvalidTransition(f"{source} -> {target} is not allowed")
