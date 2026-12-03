import pytest

from app.contracts import TaskCreate
from app.errors import ERROR_TAXONOMY, TASK_ERROR_CODES, DomainError
from app.knowledge import SOURCE_MODULES, read_source


def test_taxonomy_covers_the_required_failure_classes():
    for category in (
        "validation",
        "authentication",
        "authorization",
        "conflict",
        "dependency_timeout",
        "rate_limit",
        "unknown_remote_outcome",
        "internal",
    ):
        assert category in ERROR_TAXONOMY
    assert ERROR_TAXONOMY["unknown_remote_outcome"][0] is False
    assert ERROR_TAXONOMY["dependency_timeout"][0] is True


def test_every_task_error_code_maps_to_a_taxonomy_category():
    assert set(TASK_ERROR_CODES.values()) <= set(ERROR_TAXONOMY)


def test_knowledge_reader_serves_only_allowlisted_modules():
    path, text = read_source("policy")
    assert path == "policy.py" and "def authorize" in text
    for hostile in ("../../.env", "config", "/etc/passwd", "store", "", "..%2F.env"):
        with pytest.raises(DomainError) as exc:
            read_source(hostile)
        assert exc.value.status == 404


def test_allowlist_never_contains_configuration_or_secret_paths():
    assert not any(
        name in path for name in (".env", "config", "auth") for path in SOURCE_MODULES.values()
    )


def test_task_create_is_strict_about_unknown_fields():
    with pytest.raises(ValueError):
        TaskCreate(job_type="echo", purpose="Strict fields", role="operator")
