"""The health probe must not queue behind slow reads on a small connection pool."""

from types import SimpleNamespace
from typing import Any, cast

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.pool import QueuePool

from app.execution import ExecutionService
from app.routers import health


class _Service:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def db(self) -> Any:
        raise RuntimeError("the probe asked for a connection")


def _status(engine: Engine) -> int:
    return health.ready(cast(ExecutionService, _Service(engine))).status_code


def test_full_pool_is_ready_only_after_a_recent_success(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine("sqlite://", poolclass=QueuePool, pool_size=1, max_overflow=0)
    monkeypatch.setattr(health, "_last_ready", health.monotonic())
    assert _status(engine) == 503  # a free connection exists, so the probe really checks
    with engine.connect():
        assert _status(engine) == 204
        monkeypatch.setattr(health, "_last_ready", float("-inf"))
        assert _status(engine) == 503
    engine.dispose()


def test_other_pools_are_never_reported_full() -> None:
    assert not health._pool_full(cast(Engine, SimpleNamespace(pool=object())))
