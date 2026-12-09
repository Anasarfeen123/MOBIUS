import os
import re
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import get_settings

DB_URL = os.environ.get("MOBIUS_TEST_DATABASE_URL")


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> Iterator[None]:
    """Reset cached Pydantic settings around every test to prevent env-override bleed."""
    get_settings.cache_clear()
    try:
        yield
    finally:
        get_settings.cache_clear()


def pytest_sessionstart(session: pytest.Session) -> None:
    """Fail closed before any test fixtures write to a research database."""
    if not DB_URL:
        return
    target = make_url(DB_URL)
    name = target.database or ""
    if target.get_backend_name() != "postgresql" or not re.fullmatch(
        r"(?:test_[a-zA-Z0-9_]+|[a-zA-Z0-9_]+_test(?:_[a-zA-Z0-9_]+)?)", name
    ):
        raise pytest.UsageError(
            "MOBIUS_TEST_DATABASE_URL must identify a dedicated PostgreSQL test database "
            "(for example mobius_test). Never use the populated research database."
        )
    active = os.environ.get("MOBIUS_DATABASE_URL")
    if active and make_url(active).database == name:
        raise pytest.UsageError("Test and application database names must be different.")
    engine = create_engine(DB_URL, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as db:
            db.execute(text("SET TRANSACTION READ ONLY"))
            if db.execute(text("SELECT current_database()")).scalar_one() != name:
                raise pytest.UsageError("Unexpected test database identity.")
            if (
                db.execute(
                    text("SELECT to_regclass('mobius_private.evidence_observation')")
                ).scalar_one()
                and db.execute(
                    text("SELECT EXISTS (SELECT 1 FROM mobius_private.evidence_observation)")
                ).scalar_one()
            ):
                raise pytest.UsageError("Test database contains private research evidence.")
            if (
                db.execute(text("SELECT to_regclass('mobius.dataset_version')")).scalar_one()
                and db.execute(
                    text(
                        """SELECT EXISTS (SELECT 1 FROM mobius.dataset_version
                           WHERE label IN ('2026-04-india-v0.1',
                               'track13-scientific-20261207',
                               'nexon-pair-candidate-20261208')
                           OR COALESCE((to_jsonb(dataset_version)
                               ->>'research_reference_only')::boolean, false))"""
                    )
                ).scalar_one()
            ):
                raise pytest.UsageError("Test database contains research dataset versions.")
    finally:
        engine.dispose()


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if DB_URL:
        return
    skip_db = pytest.mark.skip(reason="set MOBIUS_TEST_DATABASE_URL to run database tests")
    for item in items:
        if "db" in item.keywords:
            item.add_marker(skip_db)
