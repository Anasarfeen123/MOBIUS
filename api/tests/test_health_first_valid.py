"""/health stops at the first valid internal draft; the full check stays complete."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.engine import make_url

from app import execution
from app.routers import health


class _Rows:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def mappings(self) -> _Rows:
        return self

    def all(self) -> list[dict[str, Any]]:
        return self._rows


class _Db:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def execute(self, *_a: Any, **_k: Any) -> _Rows:
        return _Rows(self.rows)


def _row(ref: str, status: str = "draft") -> dict[str, Any]:
    return {
        "variant_id": uuid4(),
        "model_ref": ref,
        "model_content_sha256": "good",
        "characterisation": "m",
        "dataset_version_id": uuid4(),
        "dataset_status": status,
    }


@pytest.fixture
def loads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []

    def load(_db: Any, _v: Any, ref: str) -> dict[str, Any]:
        seen.append(ref)
        return {"ref": ref}

    monkeypatch.setattr(execution, "load_product_system", load)
    monkeypatch.setattr(
        execution, "model_content_hash", lambda ps: "bad" if "stale" in ps["ref"] else "good"
    )
    monkeypatch.setattr(execution, "check_characterisation", lambda *a, **k: None)
    monkeypatch.setattr(execution, "variant_readiness_blocker", lambda *a, **k: None)
    return seen


def _run(rows: list[dict[str, Any]], **kw: Any) -> dict[str, Any]:
    return execution.evaluate_pinned_variants(
        _Db(rows),  # type: ignore[arg-type]
        engine_kind="numpy-fallback",
        engine_version="v",
        approved_sets={},
        research_sets={"m": {}},
        include_internal=True,
        **kw,
    )


def test_health_stops_at_first_valid_draft_but_checks_every_published_row(loads: list[str]) -> None:
    rows = [
        _row("stale-a"),
        _row("ok-b"),
        _row("ok-c"),
        _row("ok-d"),
        _row("pub-stale", "published"),
    ]
    out = _run(rows, first_valid_only=True)
    assert out["valid_internal"] >= 1
    assert "pub-stale" in loads
    assert "ok-c" not in loads and "ok-d" not in loads
    assert out["pub_validation_errors"] == ["Pinned hash mismatch for a published product system"]


def test_full_check_still_validates_every_row(loads: list[str]) -> None:
    rows = [_row("stale-a"), _row("ok-b"), _row("ok-c")]
    out = _run(rows)
    assert loads == ["stale-a", "ok-b", "ok-c"]
    assert out["valid_internal"] == 2
    assert len(out["valid_internal_datasets"]) == 2


def test_health_loads_no_draft_when_no_method_is_enabled(loads: list[str]) -> None:
    rows = [_row("ok-a"), _row("ok-b"), _row("pub-ok", "published")]
    out = execution.evaluate_pinned_variants(
        _Db(rows),  # type: ignore[arg-type]
        engine_kind="numpy-fallback",
        engine_version="v",
        approved_sets={},
        research_sets={},
        include_internal=True,
        first_valid_only=True,
    )
    assert loads == ["pub-ok"]
    assert out["valid_internal"] == 0
    assert "No enabled characterisation method matches m" in out["int_validation_errors"]


def test_catalogue_checks_only_until_first_valid_variant_in_each_draft(loads: list[str]) -> None:
    unmatched, stale, first, duplicate, second = [
        _row(ref) for ref in ("unmatched", "stale", "first", "duplicate", "second")
    ]
    unmatched["characterisation"] = "unavailable"
    for row in (unmatched, stale, duplicate):
        row["dataset_version_id"] = first["dataset_version_id"]
    out = _run([unmatched, stale, first, second, duplicate], first_valid_draft_per_dataset=True)
    assert loads == ["stale", "first", "second"]
    assert out["valid_internal_datasets"] == {
        first["dataset_version_id"],
        second["dataset_version_id"],
    }


def test_health_reuses_pool_for_equivalent_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    configured = (
        "postgresql+psycopg://preview@localhost:5432/postgres"
        "?sslmode=require&passfile=%2Ftmp%2Fpreview.pgpass"
    )
    engine = MagicMock()
    engine.url = make_url(configured)
    assert engine.url.render_as_string(hide_password=False) != configured
    monkeypatch.setenv("MOBIUS_DATABASE_URL", configured)
    monkeypatch.setattr(
        health, "create_engine", lambda *a, **kw: pytest.fail("Opened an extra pool")
    )

    assert health._db_ok(engine, configured)
    engine.connect.assert_called_once_with()


def test_readiness_requires_catalogue_access() -> None:
    service = MagicMock()
    connection = service.db.return_value.__enter__.return_value

    response = health.ready(service)
    assert response.status_code == 204
    assert str(connection.execute.call_args.args[0]) == (
        "SELECT id FROM mobius.dataset_version LIMIT 0"
    )

    connection.execute.side_effect = PermissionError("catalogue access denied")
    response = health.ready(service)
    assert response.status_code == 503
    assert response.body == b""
    assert response.headers["Cache-Control"] == "no-store"
