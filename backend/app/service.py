"""Application service: submission, cancellation and read models.

Order of checks on submit: authorize -> validate policy -> idempotent replay -> rate limit ->
insert -> audit. Replays with the same key return the original task; a changed body is a conflict.
"""

from typing import Any
from uuid import uuid4

from .config import Settings
from .contracts import Principal, TaskCreate
from .errors import DomainError
from .policy import (
    authorize,
    check_submission,
    rate_limit_allows,
    request_fingerprint,
)
from .store import Store


def mask_for(tenant: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Other tenants' queue and lease rows keep their shape but lose identifying detail."""
    masked = []
    for row in rows:
        if row.get("tenant_id") == tenant:
            masked.append(row)
        else:
            masked.append(
                {
                    **row,
                    "id": "masked",
                    "task_id": "masked",
                    "tenant_id": "other-tenant",
                    "job_type": "masked",
                    "attempt": 0,
                    "spent_units": 0,
                    "budget_units": 0,
                    "effect_started": False,
                }
            )
    return masked


async def submit_task(
    store: Store,
    settings: Settings,
    principal: Principal,
    body: TaskCreate,
    idem_key: str,
    request_id: str,
) -> tuple[dict[str, Any], bool]:
    authorize(principal, "submit")
    check_submission(body)
    fingerprint = request_fingerprint(principal, body)
    existing = await store.find_by_idempotency(principal.tenant_id, idem_key)
    if existing is not None:
        return _replay(existing, fingerprint), False
    if not rate_limit_allows(
        await store.recent_submissions(principal.tenant_id), settings.submit_rate_per_minute
    ):
        raise DomainError(429, "RATE_LIMITED", "Submission rate limit reached for this tenant")
    row = await store.insert_task(
        principal.tenant_id, principal.caller_id, body, fingerprint, str(uuid4()), idem_key
    )
    if row is None:
        existing = await store.find_by_idempotency(principal.tenant_id, idem_key)
        if existing is None:
            raise DomainError(409, "CONFLICT", "Submission conflicted with another request")
        return _replay(existing, fingerprint), False
    await store.audit(
        principal.tenant_id,
        principal.caller_id,
        "task.submit",
        f"task/{row['id']}",
        "accepted",
        request_id,
    )
    return row, True


def _replay(existing: dict[str, Any], fingerprint: str) -> dict[str, Any]:
    stored = existing.pop("request_fingerprint", None)
    if stored != fingerprint:
        raise DomainError(
            409, "IDEMPOTENCY_CONFLICT", "Idempotency-Key was used for a different request"
        )
    return existing


async def cancel_task(
    store: Store, principal: Principal, task_id: str, request_id: str
) -> dict[str, Any]:
    authorize(principal, "cancel")
    row = await store.cancel(principal.tenant_id, task_id)
    if row is None:
        if await store.task_state(principal.tenant_id, task_id) is None:
            raise DomainError(404, "TASK_NOT_FOUND", "The task does not exist for this tenant")
        raise DomainError(409, "TASK_ALREADY_FINISHED", "The task is already finished")
    await store.audit(
        principal.tenant_id,
        principal.caller_id,
        "task.cancel",
        f"task/{task_id}",
        row["status"],
        request_id,
    )
    return row
