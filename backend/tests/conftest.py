import os
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from sqlalchemy import text

from app.config import Settings
from app.contracts import Principal

OPERATOR_KEY = "op-learning-lab-" + "x" * 32
VIEWER_KEY = "view-learning-lab-" + "y" * 32
PARTNER_KEY = "op-partner-team-" + "z" * 32
AUTH_KEYS = {
    OPERATOR_KEY: Principal(tenant_id="learning-lab", caller_id="engineer-a", role="operator"),
    VIEWER_KEY: Principal(tenant_id="learning-lab", caller_id="auditor-a", role="viewer"),
    PARTNER_KEY: Principal(tenant_id="partner-team", caller_id="engineer-b", role="operator"),
}
TEST_DB = os.getenv("TEST_DATABASE_URL", "")


def pytest_collection_modifyitems(config, items):
    if TEST_DB:
        return
    skip = pytest.mark.skip(reason="TEST_DATABASE_URL not set")
    for item in items:
        if "db" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url=TEST_DB or "postgresql+asyncpg://unused@localhost/unused",
        auth_keys=AUTH_KEYS,
        lease_seconds=5.0,
        backoff_base_seconds=0.05,
        backoff_cap_seconds=0.2,
        submit_rate_per_minute=1000,
    )


@pytest.fixture
def now() -> datetime:
    return datetime.now(UTC)


@pytest_asyncio.fixture
async def engine(settings):
    from app.db import create_engine, schema_statements

    eng = create_engine(settings.database_url)
    async with eng.begin() as conn:
        for statement in schema_statements():
            await conn.execute(text(statement))
        await conn.execute(
            text(
                "TRUNCATE tasks, task_events, side_effects, audit_events, workers RESTART IDENTITY CASCADE"
            )
        )
    yield eng
    await eng.dispose()
