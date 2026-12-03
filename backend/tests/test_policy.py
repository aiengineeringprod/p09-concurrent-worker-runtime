from datetime import timedelta

import pytest

from app.contracts import Principal, TaskCreate
from app.errors import DomainError
from app.policy import (
    authorize,
    check_submission,
    rate_limit_allows,
    request_fingerprint,
    retry_backoff_seconds,
    should_retry,
)


def body(**changes) -> TaskCreate:
    values = {"job_type": "echo", "purpose": "Policy test", "payload": {}}
    values.update(changes)
    return TaskCreate(**values)


def test_viewer_cannot_submit_or_cancel_but_can_read():
    viewer = Principal(tenant_id="learning-lab", caller_id="auditor", role="viewer")
    authorize(viewer, "read")
    with pytest.raises(DomainError) as denied:
        authorize(viewer, "submit")
    assert denied.value.status == 403
    with pytest.raises(DomainError):
        authorize(viewer, "cancel")


def test_unknown_job_type_is_denied_by_default():
    with pytest.raises(DomainError) as exc:
        check_submission(body(job_type="shell"))
    assert (exc.value.status, exc.value.code) == (422, "JOB_TYPE_NOT_ALLOWED")


def test_unknown_payload_field_is_rejected():
    with pytest.raises(DomainError) as exc:
        check_submission(body(payload={"command": "rm -rf /"}))
    assert exc.value.code == "PAYLOAD_INVALID"


def test_budget_must_cover_one_step_boundary():
    with pytest.raises(DomainError) as exc:
        check_submission(body(job_type="slow", budget_units=1))
    assert exc.value.code == "BUDGET_TOO_LOW"
    check_submission(body(job_type="slow", budget_units=2))


def test_fingerprint_is_stable_and_tenant_sensitive():
    request = body(payload={"message": "same"})
    a = Principal(tenant_id="learning-lab", caller_id="engineer", role="operator")
    b = Principal(tenant_id="partner-team", caller_id="engineer", role="operator")
    assert request_fingerprint(a, request) == request_fingerprint(a, request)
    assert request_fingerprint(a, request) != request_fingerprint(b, request)


def test_backoff_is_exponential_and_capped():
    assert [retry_backoff_seconds(n, 0.2, 2.0) for n in (1, 2, 3, 4, 5)] == [
        0.2,
        0.4,
        0.8,
        1.6,
        2.0,
    ]
    with pytest.raises(ValueError):
        retry_backoff_seconds(0, 0.2, 2.0)


def test_only_transient_failures_retry_and_only_within_limits(now):
    deadline = now + timedelta(seconds=5)
    assert should_retry("dependency_timeout", 1, 3, now, deadline, 0.2)
    assert not should_retry("validation", 1, 3, now, deadline, 0.2)
    assert not should_retry("dependency_timeout", 3, 3, now, deadline, 0.2)
    assert not should_retry("dependency_timeout", 1, 3, now, now + timedelta(seconds=0.1), 0.2)


def test_rate_limit_boundary():
    assert rate_limit_allows(119, 120)
    assert not rate_limit_allows(120, 120)
