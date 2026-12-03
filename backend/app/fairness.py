"""Tenant-fair candidate selection. Pure function so the policy is unit-testable.

Rule: prefer the tenant with the fewest in-flight leases, then higher priority, then the
older task. A single noisy tenant therefore cannot hold every worker slot.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Candidate:
    task_id: str
    tenant_id: str
    priority: int
    created_at: datetime


def order_candidates(
    candidates: Iterable[Candidate], running_by_tenant: Mapping[str, int]
) -> list[Candidate]:
    return sorted(
        candidates,
        key=lambda c: (running_by_tenant.get(c.tenant_id, 0), -c.priority, c.created_at, c.task_id),
    )


def pick_fair(
    candidates: Iterable[Candidate], running_by_tenant: Mapping[str, int]
) -> Candidate | None:
    ordered = order_candidates(candidates, running_by_tenant)
    return ordered[0] if ordered else None
