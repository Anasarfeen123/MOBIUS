import os
from typing import Any
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine

from app.config import get_settings
from app.engine import postgres_export_repository as repository
from app.engine.exporter import ExportError
from app.engine.postgres_export_repository import build_export_from_database


def test_missing_dataset_version_is_rejected() -> None:
    from unittest.mock import Mock

    connection = Mock()
    connection.execute.return_value.mappings.return_value.one_or_none.return_value = None

    with pytest.raises(ExportError, match="was not found"):
        repository.build_export_from_database(
            connection=connection,
            dataset_version_label="missing-dataset",
            flow_mappings={},
        )


def test_config_wrapper_uses_verified_mappings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = Mock()
    mappings = {"co2_fossil_air": {"flow_id": "verified-flow"}}
    result_marker = object()
    captured: dict[str, Any] = {}

    def fake_build_export_from_database(**kwargs: Any) -> Any:
        captured.update(kwargs)
        return result_marker

    monkeypatch.setattr(
        repository,
        "load_verified_flow_mappings",
        lambda **_kwargs: mappings,
    )
    monkeypatch.setattr(
        repository,
        "build_export_from_database",
        fake_build_export_from_database,
    )

    result = repository.build_export_from_database_with_config(
        connection=connection,
        dataset_version_label="fixture-exporter-v0",
    )

    assert result is result_marker
    assert captured["connection"] is connection
    assert captured["dataset_version_label"] == "fixture-exporter-v0"
    assert captured["flow_mappings"] == mappings


@pytest.mark.skipif(
    os.getenv("MOBIUS_TEST_DATABASE") != "1",
    reason="Set MOBIUS_TEST_DATABASE=1 to run PostgreSQL integration tests.",
)
def test_fixture_dataset_is_read_and_provenance_preserved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    result_marker = object()

    def capture_export(**kwargs: Any) -> Any:
        captured.update(kwargs)
        return result_marker

    monkeypatch.setattr(repository, "build_export", capture_export)

    engine = create_engine(get_settings().database_url)

    try:
        with engine.connect() as connection, connection.begin():
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")

            result = repository.build_export_from_database(
                connection=connection,
                dataset_version_label="fixture-exporter-v0",
                flow_mappings={},
            )

        assert result is result_marker
        assert len(captured["processes"]) == 3
        assert len(captured["exchanges"]) == 9
        assert len(captured["exchange_sources"]) == 9

        licences = {source["licence_code"] for source in captured["exchange_sources"]}
        assert licences == {"GOI-PUBLICATION", "FIXTURE-SYNTHETIC"}

        cea_source = next(
            source
            for source in captured["exchange_sources"]
            if source["citation_key"] == "cea-co2-v22"
        )
        assert cea_source["may_store_values"] is True
        assert cea_source["may_redistribute_values"] is True
    finally:
        engine.dispose()


def test_non_draft_dataset_version_is_rejected() -> None:
    connection = Mock()
    connection.execute.return_value.mappings.return_value.one_or_none.return_value = {
        "id": "test-id",
        "label": "published-dataset",
        "status": "published",
    }

    with pytest.raises(ExportError, match="must be draft"):
        repository.build_export_from_database(
            connection=connection,
            dataset_version_label="published-dataset",
            flow_mappings={},
        )

    assert connection.execute.call_count == 1


@pytest.mark.skipif(
    os.getenv("MOBIUS_TEST_DATABASE") != "1",
    reason="PostgreSQL integration test is disabled",
)
def test_fixture_export_is_deterministic():
    from app.config import get_settings
    from tests.test_exporter import exporter_fixture_data

    _, _, _, _, flow_mappings, _ = exporter_fixture_data()
    engine = create_engine(get_settings().database_url)

    try:
        with engine.connect() as connection, connection.begin():
            connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")

            first = build_export_from_database(connection, "fixture-exporter-v0", flow_mappings)
            second = build_export_from_database(connection, "fixture-exporter-v0", flow_mappings)

        assert len(first.processes) == 3
        assert first.manifest["exchange_count"] == 9
        assert len(first.manifest["exchanges"]) == 9
        assert len(first.manifest["exchange_sources"]) == 9
        assert first.manifest["sha256"] == second.manifest["sha256"]
        assert first.manifest["sha256"] == second.manifest["sha256"]
    finally:
        engine.dispose()
