import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import text

from app.contracts import Principal, TaskCreate
from app.jobs.base import Watch
from app.runtime.lease import renew_once
from app.runtime.queue import claim_next, finish, record_effect
from app.runtime.reaper import decide, reclaim_expired
from app.runtime.slot import run_once
from app.service import submit_task
from app.store import Store

pytestmark = pytest.mark.db
OPS = Principal(tenant_id="learning-lab", caller_id="engineer-a", role="operator")
PARTNER = Principal(tenant_id="partner-team", caller_id="engineer-b", role="operator")


async def enqueue(store, settings, principal=OPS, job_type="echo", payload=None, **extra):
    body = TaskCreate(job_type=job_type, purpose="Queue test", payload=payload or {}, **extra)
    row, _ = await submit_task(
        store,
        settings,
        principal,
        body,
        f"k-{asyncio.get_running_loop().time()}-{job_type}",
        "req-q",
    )
    return row


async def test_claim_is_tenant_fair_across_queued_tasks(engine, settings):
    store = Store(engine)
    await enqueue(store, settings)
    await enqueue(store, settings)
    await enqueue(store, settings, PARTNER)
    first = await claim_next(engine, "w-1", 30)
    second = await claim_next(engine, "w-2", 30)
    assert first["tenant_id"] == "learning-lab"
    assert second["tenant_id"] == "partner-team"


@pytest.mark.parametrize("count", [6, 12])
async def test_concurrent_claims_never_hand_out_the_same_task(engine, settings, count):
    store = Store(engine)
    for _ in range(count):
        await enqueue(store, settings)
    claims = await asyncio.gather(*(claim_next(engine, f"w-{i}", 30) for i in range(count)))
    ids = [c["id"] for c in claims if c]
    assert len(ids) == count and len(set(ids)) == count


async def test_expired_lease_is_requeued_then_claimed_again(engine, settings):
    store = Store(engine)
    await enqueue(store, settings, max_attempts=3)
    first = await claim_next(engine, "w-dead", 0.1)
    await asyncio.sleep(0.25)
    assert await reclaim_expired(engine) == 1
    await asyncio.sleep(0.25)  # the requeued attempt waits out its backoff
    again = await claim_next(engine, "w-live", 30)
    assert again["id"] == first["id"] and again["attempt"] == 2


async def test_expired_lease_fails_when_attempts_are_exhausted(engine, settings):
    store = Store(engine)
    await enqueue(store, settings, max_attempts=1)
    await claim_next(engine, "w-dead", 0.1)
    await asyncio.sleep(0.25)
    await reclaim_expired(engine)
    async with engine.connect() as conn:
        row = (await conn.execute(text("SELECT status, error_code FROM tasks"))).one()
    assert (row.status, row.error_code) == ("failed", "LEASE_EXPIRED")


async def test_started_side_effect_becomes_unknown_outcome_never_a_retry(engine, settings):
    store = Store(engine)
    await enqueue(
        store, settings, job_type="side_effect", payload={"drop_ack": True}, max_attempts=5
    )
    task = await claim_next(engine, "w-dead", 0.1)
    assert await record_effect(engine, task, "w-dead", f"{task['id']}:charge") is True
    await asyncio.sleep(0.25)
    await reclaim_expired(engine)
    async with engine.connect() as conn:
        status = (await conn.execute(text("SELECT status FROM tasks"))).scalar_one()
    assert status == "unknown_outcome"


async def test_side_effect_ledger_is_written_once(engine, settings):
    store = Store(engine)
    await enqueue(store, settings, job_type="side_effect")
    task = await claim_next(engine, "w-1", 30)
    key = f"{task['id']}:charge"
    assert await record_effect(engine, task, "w-1", key) is True
    assert await record_effect(engine, task, "w-1", key) is False


async def test_fencing_rejects_a_stale_owner_after_reclaim(engine, settings):
    store = Store(engine)
    await enqueue(store, settings)
    task = await claim_next(engine, "w-stale", 0.1)
    await asyncio.sleep(0.25)
    await reclaim_expired(engine)
    accepted = await finish(
        engine,
        task,
        "w-stale",
        "succeeded",
        error_code=None,
        error_category=None,
        result={"late": True},
        spent_units=1,
        duration_ms=5,
        actor="w-stale",
    )
    assert accepted is False
    async with engine.connect() as conn:
        status = (await conn.execute(text("SELECT status FROM tasks"))).scalar_one()
    assert status == "queued"


async def test_heartbeat_flags_lost_lease_and_relays_cancellation(engine, settings):
    store = Store(engine)
    row = await enqueue(store, settings)
    task = await claim_next(engine, "w-1", 30)
    watch = Watch()
    await renew_once(engine, task["id"], "w-1", 30, watch)
    assert not watch.lease_lost and not watch.cancel_requested
    await store.cancel(OPS.tenant_id, row["id"])
    await renew_once(engine, task["id"], "w-1", 30, watch)
    assert watch.cancel_requested
    lost = Watch()
    await renew_once(engine, task["id"], "someone-else", 30, lost)
    assert lost.lease_lost


async def test_run_once_executes_a_task_and_leaves_queryable_traces(engine, settings):
    store = Store(engine)
    row = await enqueue(store, settings, payload={"message": "traced"})
    assert await run_once(engine, settings, "w-1") == "finished:succeeded"
    task = await store.get_task(OPS.tenant_id, row["id"])
    assert task["status"] == "succeeded" and task["result"] == {"message": "traced"}
    events = await store.list_events(OPS.tenant_id, row["id"])
    spans = [e["span"] for e in events]
    assert spans == ["queue.claim", "job.finish"]
    assert "traced" not in str(events)
    assert await run_once(engine, settings, "w-1") is None


async def test_decision_order_for_reclaim_is_pure_and_stable(now):
    base = {
        "status": "running",
        "effect_started": False,
        "deadline_at": now + timedelta(seconds=60),
        "attempt": 1,
        "max_attempts": 3,
    }
    assert decide(base, now, 0.2, 2.0)[0] == "queued"
    assert decide({**base, "status": "cancel_requested"}, now, 0.2, 2.0)[0] == "cancelled"
    assert decide({**base, "effect_started": True}, now, 0.2, 2.0)[0] == "unknown_outcome"
    assert (
        decide({**base, "deadline_at": now - timedelta(seconds=1)}, now, 0.2, 2.0)[0]
        == "deadline_exceeded"
    )
    assert decide({**base, "attempt": 3}, now, 0.2, 2.0)[0] == "failed"
