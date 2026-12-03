import pytest

from app.lifecycle import InvalidTransition, assert_transition, can_transition


@pytest.mark.parametrize(
    "source,target",
    [
        ("queued", "running"),
        ("queued", "cancelled"),
        ("running", "succeeded"),
        ("running", "queued"),
        ("running", "cancel_requested"),
        ("running", "unknown_outcome"),
        ("cancel_requested", "cancelled"),
        ("cancel_requested", "succeeded"),
    ],
)
def test_allowed_edges(source, target):
    assert can_transition(source, target)
    assert_transition(source, target)


@pytest.mark.parametrize(
    "source,target",
    [
        ("queued", "succeeded"),
        ("queued", "unknown_outcome"),
        ("running", "running"),
        ("cancel_requested", "running"),
        ("cancel_requested", "queued_again"),
    ],
)
def test_forbidden_edges(source, target):
    assert not can_transition(source, target)
    with pytest.raises(InvalidTransition):
        assert_transition(source, target)


@pytest.mark.parametrize(
    "terminal",
    [
        "succeeded",
        "failed",
        "cancelled",
        "deadline_exceeded",
        "budget_exhausted",
        "unknown_outcome",
    ],
)
def test_terminal_states_are_immutable(terminal):
    with pytest.raises(InvalidTransition):
        assert_transition(terminal, "queued")
