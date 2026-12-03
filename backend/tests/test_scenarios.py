import pytest

from app.scenarios import load_scenarios, replay

pytestmark = pytest.mark.db
SCENARIOS = load_scenarios()["scenarios"]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["name"] for s in SCENARIOS])
async def test_replayed_scenario_matches_its_expectations(engine, settings, scenario):
    observed = await replay(engine, settings, scenario)
    expected = scenario["expect"]
    if "claim_order" in expected:
        assert observed["claim_order"] == expected["claim_order"]
    for label, wanted in expected.get("labels", {}).items():
        for field, value in wanted.items():
            assert observed["labels"][label][field] == value, (label, field)
