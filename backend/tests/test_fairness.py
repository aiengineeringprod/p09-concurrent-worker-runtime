from datetime import UTC, datetime, timedelta

from app.fairness import Candidate, order_candidates, pick_fair

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def cand(task, tenant, priority=0, age=0):
    return Candidate(task, tenant, priority, T0 + timedelta(seconds=age))


def test_less_loaded_tenant_is_preferred_over_an_older_task():
    old_noisy = cand("a1", "noisy", age=0)
    fresh_quiet = cand("b1", "quiet", age=10)
    assert pick_fair([old_noisy, fresh_quiet], {"noisy": 3}).task_id == "b1"


def test_priority_breaks_ties_before_age():
    low = cand("low", "t", priority=0, age=0)
    high = cand("high", "t", priority=5, age=9)
    assert [c.task_id for c in order_candidates([low, high], {})] == ["high", "low"]


def test_empty_queue_returns_none():
    assert pick_fair([], {}) is None


def test_ties_are_deterministic_by_task_id():
    ordered = order_candidates([cand("b", "t"), cand("a", "t")], {})
    assert [c.task_id for c in ordered] == ["a", "b"]
