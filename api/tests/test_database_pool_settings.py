"""The API can cap its connection pool for hosted poolers with per-login limits."""

from app.config import Settings
from app.execution import ExecutionService

URL = "postgresql+psycopg://user:secret@127.0.0.1:1/mobius"


def test_pool_defaults_are_unchanged() -> None:
    service = ExecutionService.production(URL, engine_kind="numpy")
    assert service.engine.pool.size() == 5
    assert service.engine.pool._max_overflow == 10  # type: ignore[attr-defined]


def test_pool_can_be_capped() -> None:
    service = ExecutionService.production(URL, engine_kind="numpy", pool_size=3, max_overflow=0)
    assert service.engine.pool.size() == 3
    assert service.engine.pool._max_overflow == 0  # type: ignore[attr-defined]


def test_pool_settings_read_from_environment(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("MOBIUS_DATABASE_POOL_SIZE", "3")
    monkeypatch.setenv("MOBIUS_DATABASE_MAX_OVERFLOW", "0")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert (settings.database_pool_size, settings.database_max_overflow) == (3, 0)
