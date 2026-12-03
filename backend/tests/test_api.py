import dataclasses
import uuid

import httpx
import pytest
import pytest_asyncio

from app.main import create_app
from tests.conftest import OPERATOR_KEY, PARTNER_KEY, VIEWER_KEY

pytestmark = pytest.mark.db


@pytest_asyncio.fixture
async def client(settings, engine):
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http


def op(key=OPERATOR_KEY, idem=None):
    headers = {"X-API-Key": key}
    if idem:
        headers["Idempotency-Key"] = idem
    return headers


def echo_body(message="hello", **extra):
    return {
        "job_type": "echo",
        "purpose": "API contract test",
        "payload": {"message": message},
        **extra,
    }


async def submit(client, key=OPERATOR_KEY, idem=None, body=None):
    return await client.post(
        "/api/v1/tasks", headers=op(key, idem or str(uuid.uuid4())), json=body or echo_body()
    )


async def test_requests_without_a_valid_key_are_denied_with_the_error_envelope(client):
    response = await client.get("/api/v1/session")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
    assert "request_id" in response.json()
    bad = await client.get(
        "/api/v1/session", headers={"X-API-Key": "not-a-real-key-of-length-thirty-two"}
    )
    assert bad.status_code == 401


async def test_session_reports_identity_without_echoing_the_key(client):
    response = await client.get("/api/v1/session", headers=op())
    assert response.status_code == 200
    assert response.json() == {
        "tenant_id": "learning-lab",
        "caller_id": "engineer-a",
        "role": "operator",
    }
    assert OPERATOR_KEY not in response.text


async def test_submit_creates_then_replays_idempotently(client):
    key = str(uuid.uuid4())
    first = await submit(client, idem=key)
    assert first.status_code == 201
    replay = await submit(client, idem=key)
    assert replay.status_code == 200
    assert replay.json()["id"] == first.json()["id"]
    assert first.json()["status"] == "queued"


async def test_same_key_with_a_different_body_is_a_conflict(client):
    key = str(uuid.uuid4())
    assert (await submit(client, idem=key, body=echo_body("one"))).status_code == 201
    conflict = await submit(client, idem=key, body=echo_body("two"))
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


async def test_viewer_cannot_submit(client):
    response = await submit(client, key=VIEWER_KEY)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN_ROLE"


async def test_unknown_job_type_is_denied_by_default(client):
    response = await submit(
        client, body={"job_type": "shell", "purpose": "Should not run", "payload": {}}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "JOB_TYPE_NOT_ALLOWED"


async def test_missing_idempotency_key_is_rejected(client):
    response = await client.post("/api/v1/tasks", headers=op(), json=echo_body())
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_tenant_identity_in_the_body_is_rejected(client):
    response = await submit(client, body=echo_body(tenant_id="partner-team"))
    assert response.status_code == 422


async def test_tenants_cannot_read_or_cancel_each_others_tasks(client):
    task = (await submit(client)).json()
    assert (
        await client.get(f"/api/v1/tasks/{task['id']}", headers=op(PARTNER_KEY))
    ).status_code == 404
    assert (
        await client.post(f"/api/v1/tasks/{task['id']}/cancel", headers=op(PARTNER_KEY))
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/tasks/{task['id']}/events", headers=op(PARTNER_KEY))
    ).status_code == 404
    own = await client.get(f"/api/v1/tasks/{task['id']}", headers=op())
    assert own.status_code == 200


async def test_task_list_is_scoped_to_the_callers_tenant(client):
    await submit(client, key=OPERATOR_KEY)
    await submit(client, key=PARTNER_KEY)
    mine = (await client.get("/api/v1/tasks", headers=op())).json()
    theirs = (await client.get("/api/v1/tasks", headers=op(PARTNER_KEY))).json()
    assert mine and all(t["tenant_id"] == "learning-lab" for t in mine)
    assert theirs and all(t["tenant_id"] == "partner-team" for t in theirs)


async def test_cancel_queued_then_second_cancel_is_a_conflict(client):
    task = (await submit(client)).json()
    cancelled = await client.post(f"/api/v1/tasks/{task['id']}/cancel", headers=op())
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    again = await client.post(f"/api/v1/tasks/{task['id']}/cancel", headers=op())
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "TASK_ALREADY_FINISHED"


async def test_viewer_can_read_but_not_cancel(client):
    task = (await submit(client)).json()
    assert (
        await client.get(f"/api/v1/tasks/{task['id']}", headers=op(VIEWER_KEY))
    ).status_code == 200
    assert (
        await client.post(f"/api/v1/tasks/{task['id']}/cancel", headers=op(VIEWER_KEY))
    ).status_code == 403


async def test_snapshot_masks_other_tenants_queued_work(client):
    task = (await submit(client)).json()
    snapshot = (await client.get("/api/v1/runtime/snapshot", headers=op(PARTNER_KEY))).json()
    assert snapshot["queue_depth"] >= 1
    masked = [item for item in snapshot["queued"] if item["tenant_id"] == "other-tenant"]
    assert masked and all(
        item["id"] == "masked" and item["job_type"] == "masked" for item in masked
    )
    assert task["id"] not in str(snapshot)


async def test_submission_rate_limit_is_enforced_per_tenant(settings, engine):
    tight = dataclasses.replace(settings, submit_rate_per_minute=2)
    app = create_app(tight)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            codes = [(await submit(http)).status_code for _ in range(3)]
            assert codes == [201, 201, 429]
            other = await submit(http, key=PARTNER_KEY)
            assert other.status_code == 201


async def test_operations_contracts_and_knowledge_endpoints(client):
    assert (await client.get("/health/live")).json()["contract"] == "p09.v1"
    assert (await client.get("/health/ready")).json() == {"status": "ready"}
    metrics = await client.get("/metrics")
    assert "p09_queue_depth" in metrics.text
    jobs = (await client.get("/api/v1/job-types", headers=op())).json()
    assert {j["job_type"] for j in jobs} == {"echo", "slow", "flaky", "side_effect"}
    taxonomy = (await client.get("/api/v1/taxonomy", headers=op())).json()
    assert any(
        t["category"] == "unknown_remote_outcome" and t["retryable"] is False for t in taxonomy
    )
    assert len((await client.get("/api/v1/scenarios", headers=op())).json()) == 7
    source = await client.get("/api/v1/knowledge/source/lease", headers=op())
    assert source.status_code == 200 and "renew_once" in source.json()["source"]
    assert (await client.get("/api/v1/knowledge/source/settings", headers=op())).status_code == 404


async def test_audit_and_metrics_read_models(client):
    await submit(client)
    audit = (await client.get("/api/v1/audit", headers=op())).json()
    assert (
        audit
        and audit[0]["action"] == "task.submit"
        and audit[0]["policy_version"].startswith("p09-policy")
    )
    metrics = (await client.get("/api/v1/runtime/metrics", headers=op())).json()
    assert metrics["tenant_id"] == "learning-lab" and metrics["tasks_total"] >= 1
    assert set(metrics["latency_ms"]) == {"p50", "p95", "p99"}


async def test_openapi_documents_every_operation(client):
    spec = (await client.get("/openapi.json")).json()
    post = spec["paths"]["/api/v1/tasks"]["post"]
    assert post["summary"] and post["description"] and post["tags"] == ["Tasks"]
    assert "Idempotency-Key" in str(post["parameters"]) or "Idempotency-Key" in str(
        spec["components"]
    )
    assert "/docs" not in spec["paths"]
    for path, item in spec["paths"].items():
        for method, operation in item.items():
            assert operation.get("summary"), f"{method} {path} has no summary"


async def test_snapshot_shows_live_workers_and_hides_other_tenants_current_task(client, engine):
    from app.runtime.slot import set_worker

    task = (await submit(client)).json()
    await set_worker(engine, "worker-test-1", "busy", task["id"])
    own = (await client.get("/api/v1/runtime/snapshot", headers=op())).json()
    other = (await client.get("/api/v1/runtime/snapshot", headers=op(PARTNER_KEY))).json()
    assert own["workers"][0]["current_task_id"] == task["id"] and own["workers"][0]["current_task_visible"]
    assert other["workers"][0]["current_task_id"] is None
    assert not other["workers"][0]["current_task_visible"]
    assert "current_tenant" not in own["workers"][0]
