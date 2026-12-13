import inspect
import os
from typing import Any
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine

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


def test_allow_test_mappings_defaults_to_false() -> None:
    assert (
        inspect.signature(build_export_from_database).parameters["allow_test_mappings"].default
        is False
    )


def test_allow_research_mappings_defaults_to_false() -> None:
    assert (
        inspect.signature(build_export_from_database).parameters["allow_research_mappings"].default
        is False
    )


def test_allow_test_mappings_is_passed_to_exporter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = Mock()
    version_result = Mock()
    version_result.mappings.return_value.one_or_none.return_value = {
        "id": "fixture-id",
        "label": "fixture-exporter-v0",
        "status": "draft",
    }
    empty_result = Mock()
    empty_result.mappings.return_value = []
    process_result = Mock()
    process_result.mappings.return_value = [{"id": "fixture-process"}]
    connection.execute.side_effect = [
        version_result,
        process_result,
        empty_result,
        empty_result,
        empty_result,
    ]
    captured: dict[str, Any] = {}

    def capture_export(**kwargs: Any) -> Any:
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(repository, "build_export", capture_export)
    repository.build_export_from_database(
        connection=connection,
        dataset_version_label="fixture-exporter-v0",
        flow_mappings={},
        allow_test_mappings=True,
    )

    assert captured["allow_test_mappings"] is True


def test_allow_research_mappings_is_passed_to_exporter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = Mock()
    version_result = Mock()
    version_result.mappings.return_value.one_or_none.return_value = {
        "id": "fixture-id",
        "label": "fixture-exporter-v0",
        "status": "draft",
    }
    empty_result = Mock()
    empty_result.mappings.return_value = []
    process_result = Mock()
    process_result.mappings.return_value = [{"id": "fixture-process"}]
    connection.execute.side_effect = [
        version_result,
        process_result,
        empty_result,
        empty_result,
        empty_result,
    ]
    captured: dict[str, Any] = {}

    def capture_export(**kwargs: Any) -> Any:
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(repository, "build_export", capture_export)
    repository.build_export_from_database(
        connection=connection,
        dataset_version_label="fixture-exporter-v0",
        flow_mappings={},
        allow_research_mappings=True,
    )

    assert captured["allow_research_mappings"] is True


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
        lambda **kwargs: captured.update(loader_kwargs=kwargs) or mappings,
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
    assert captured["allow_research_mappings"] is False
    assert captured["required_status"] == "draft"
    assert captured["loader_kwargs"]["allow_research"] is False


def test_config_wrapper_explicitly_loads_research_mappings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: dict[str, Any] = {}
    mappings = {"research-flow": {"mapping_scope": "research"}}

    def fake_load(**kwargs: Any) -> dict[str, dict[str, str]]:
        observed.update(kwargs)
        return mappings

    def fake_build(**kwargs: Any) -> object:
        observed.update(kwargs)
        return object()

    monkeypatch.setattr(repository, "load_verified_flow_mappings", fake_load)
    monkeypatch.setattr(repository, "build_export_from_database", fake_build)

    repository.build_export_from_database_with_config(
        connection=Mock(),
        dataset_version_label="research-dataset",
        allow_research_mappings=True,
    )

    assert observed["allow_research"] is True
    assert observed["allow_research_mappings"] is True
    assert observed["flow_mappings"] == mappings


@pytest.mark.skipif(
    os.getenv("MOBIUS_TEST_DATABASE") != "1" or not os.getenv("MOBIUS_TEST_DATABASE_URL"),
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

    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])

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
        assert captured["allow_test_mappings"] is False

        licences = {source["licence_code"] for source in captured["exchange_sources"]}
        assert licences == {"FIXTURE-GOI-PUBLICATION", "FIXTURE-SYNTHETIC"}

        goi_source = next(
            source
            for source in captured["exchange_sources"]
            if source["licence_code"] == "FIXTURE-GOI-PUBLICATION"
        )
        assert goi_source["may_redistribute_values"] is False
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


@pytest.mark.parametrize(
    ("status", "synthetic", "allow_test_mappings", "message"),
    [
        ("draft", False, False, "must be published"),
        ("published", True, False, "Synthetic datasets"),
        ("published", False, True, "Test flow mappings"),
    ],
)
def test_production_export_rejects_ineligible_versions_and_test_mappings(
    status: str, synthetic: bool, allow_test_mappings: bool, message: str
) -> None:
    connection = Mock()
    connection.execute.return_value.mappings.return_value.one_or_none.return_value = {
        "id": "test-id",
        "label": "test-dataset",
        "status": status,
        "is_synthetic": synthetic,
    }

    with pytest.raises(ExportError, match=message):
        repository.build_export_from_database(
            connection,
            "test-dataset",
            {},
            allow_test_mappings=allow_test_mappings,
            required_status="published",
        )

    assert connection.execute.call_count == 1


def test_published_export_rejects_research_mappings() -> None:
    connection = Mock()
    connection.execute.return_value.mappings.return_value.one_or_none.return_value = {
        "id": "published-id",
        "label": "published-v1",
        "status": "published",
        "is_synthetic": False,
    }

    with pytest.raises(ExportError, match="Research flow mappings"):
        repository.build_export_from_database(
            connection,
            "published-v1",
            {},
            allow_research_mappings=True,
            required_status="published",
        )

    assert connection.execute.call_count == 1


def test_published_export_uses_exact_version_without_test_mappings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = Mock()
    version_result = Mock()
    version_result.mappings.return_value.one_or_none.return_value = {
        "id": "published-id",
        "label": "published-v1",
        "status": "published",
        "is_synthetic": False,
    }
    empty_result = Mock()
    empty_result.mappings.return_value = []
    process_result = Mock()
    process_result.mappings.return_value = [{"id": "process-id"}]
    connection.execute.side_effect = [
        version_result,
        process_result,
        empty_result,
        empty_result,
        empty_result,
    ]
    captured: dict[str, Any] = {}

    def capture_export(**kwargs: Any) -> object:
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(repository, "build_export", capture_export)
    repository.build_export_from_database(
        connection, "published-v1", {}, required_status="published"
    )

    assert captured["dataset_version"] == "published-v1"
    assert captured["allow_test_mappings"] is False
    assert len(captured["processes"]) == 1


@pytest.mark.skipif(
    os.getenv("MOBIUS_TEST_DATABASE") != "1" or not os.getenv("MOBIUS_TEST_DATABASE_URL"),
    reason="PostgreSQL integration test is disabled",
)
def test_fixture_export_is_deterministic():
    from tests.test_exporter import exporter_fixture_data

    _, _, _, _, flow_mappings, _ = exporter_fixture_data()
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])

    try:
        with engine.connect() as connection, connection.begin():
            connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")

            first = build_export_from_database(
                connection, "fixture-exporter-v0", flow_mappings, allow_test_mappings=True
            )
            second = build_export_from_database(
                connection, "fixture-exporter-v0", flow_mappings, allow_test_mappings=True
            )

        assert len(first.processes) == 3
        assert first.manifest["exchange_count"] == 9
        assert len(first.manifest["exchanges"]) == 9
        assert len(first.manifest["exchange_sources"]) == 9
        assert first.manifest["sha256"] == second.manifest["sha256"]
    finally:
        engine.dispose()
