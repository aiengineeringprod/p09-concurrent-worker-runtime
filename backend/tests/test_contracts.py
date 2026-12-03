import pytest
from pydantic import ValidationError

from app.contracts import MAX_PAYLOAD_BYTES, TaskCreate


def valid(**changes):
    values = {"job_type": "echo", "purpose": "Unit test submission", "payload": {"message": "hi"}}
    values.update(changes)
    return values


def test_minimal_submission_gets_bounded_defaults():
    body = TaskCreate(**valid())
    assert (body.deadline_ms, body.budget_units, body.max_attempts, body.priority) == (
        5000,
        10,
        3,
        0,
    )


def test_tenant_and_caller_cannot_be_supplied_in_the_body():
    with pytest.raises(ValidationError):
        TaskCreate(**valid(tenant_id="partner-team"))
    with pytest.raises(ValidationError):
        TaskCreate(**valid(caller_id="someone"))


@pytest.mark.parametrize(
    "field,value",
    [
        ("deadline_ms", 99),
        ("deadline_ms", 60001),
        ("budget_units", 0),
        ("budget_units", 101),
        ("max_attempts", 0),
        ("max_attempts", 6),
        ("priority", 10),
    ],
)
def test_out_of_range_bounds_are_rejected(field, value):
    with pytest.raises(ValidationError):
        TaskCreate(**valid(**{field: value}))


def test_boundary_values_are_accepted():
    body = TaskCreate(**valid(deadline_ms=100, budget_units=1, max_attempts=1, priority=0))
    assert body.deadline_ms == 100 and body.budget_units == 1
    body = TaskCreate(**valid(deadline_ms=60000, budget_units=100, max_attempts=5, priority=9))
    assert body.max_attempts == 5 and body.priority == 9


def test_oversized_payload_is_rejected():
    with pytest.raises(ValidationError):
        TaskCreate(**valid(payload={"message": "x" * (MAX_PAYLOAD_BYTES + 10)}))


@pytest.mark.parametrize("job_type", ["", "Echo", "drop table", "echo;", "x" * 41])
def test_job_type_must_match_the_identifier_pattern(job_type):
    with pytest.raises(ValidationError):
        TaskCreate(**valid(job_type=job_type))


def test_correlation_id_pattern_blocks_header_injection():
    with pytest.raises(ValidationError):
        TaskCreate(**valid(correlation_id="abc\r\nX-Tenant-Id: partner-team"))
