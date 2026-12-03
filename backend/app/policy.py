"""Deterministic policy: deny by default, least privilege, bounded retries.

The model-free policy gate runs before any job is queued and again before any retry is
scheduled. Nothing in a payload can widen a role, a tenant or a budget.
"""

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any, Final

from .contracts import Principal, TaskCreate
from .errors import DomainError
from .jobs.registry import JOBS

POLICY_VERSION: Final[str] = "p09-policy-2026-12-01"
ACTION_ROLES: Final[dict[str, frozenset[str]]] = {
    "submit": frozenset({"operator"}),
    "cancel": frozenset({"operator"}),
    "read": frozenset({"operator", "viewer"}),
}
TRANSIENT_CATEGORIES: Final[frozenset[str]] = frozenset({"dependency_timeout"})


def authorize(principal: Principal, action: str) -> None:
    if principal.role not in ACTION_ROLES.get(action, frozenset()):
        raise DomainError(403, "FORBIDDEN_ROLE", "This credential cannot perform that action")


def check_submission(body: TaskCreate) -> None:
    """Deny unknown job types and reject payloads or budgets the job cannot honour."""
    job = JOBS.get(body.job_type)
    if job is None:
        raise DomainError(422, "JOB_TYPE_NOT_ALLOWED", "Job type is not on the allowlist")
    try:
        job.validate(body.payload)
    except ValueError as exc:
        raise DomainError(422, "PAYLOAD_INVALID", str(exc)) from None
    if body.budget_units < job.step_cost:
        raise DomainError(422, "BUDGET_TOO_LOW", "Budget cannot cover one step of this job")


def request_fingerprint(principal: Principal, body: TaskCreate) -> str:
    """Stable hash of the caller-visible request. Replays must match it exactly."""
    canonical = json.dumps(
        {"tenant": principal.tenant_id, "caller": principal.caller_id, **body.model_dump()},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def retry_backoff_seconds(attempt: int, base: float, cap: float) -> float:
    """Exponential backoff for the next attempt: base * 2^(attempt-1), capped. Deterministic."""
    if attempt < 1:
        raise ValueError("attempt starts at 1")
    return min(cap, base * (2 ** (attempt - 1)))


def should_retry(
    category: str,
    attempt: int,
    max_attempts: int,
    now: datetime,
    deadline_at: datetime,
    backoff_seconds: float,
) -> bool:
    """Retry only transient failures, only while attempts remain and only if the backoff fits."""
    if category not in TRANSIENT_CATEGORIES:
        return False
    if attempt >= max_attempts:
        return False
    return now + timedelta(seconds=backoff_seconds) < deadline_at


def rate_limit_allows(recent_submissions: int, limit_per_minute: int) -> bool:
    return recent_submissions < limit_per_minute


def payload_value(payload: dict[str, Any], key: str, default: Any = None) -> Any:
    return payload.get(key, default)
