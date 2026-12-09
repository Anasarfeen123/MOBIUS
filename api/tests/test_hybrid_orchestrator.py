
import json
from types import SimpleNamespace

from app.engine.hybrid_orchestrator import _validate_source_bundle
import pytest

from app.engine.exporter import ExportBundle
from app.engine.hybrid_orchestrator import (
    HybridOrchestrationError,
    _filtered_bundle,
)


class FakeProcess:
    def __init__(self, process_id, exchanges):
        self.id = process_id
        self.exchanges = list(exchanges)

    def to_json(self):
        return json.dumps({
            "id": self.id,
            "exchanges": [
                {"description": exchange.description}
                for exchange in self.exchanges
            ],
        })


def make_exchange(exchange_id):
    return SimpleNamespace(
        description=f"MOBIUS exchange {exchange_id}; flow_code=test"
    )


def make_bundle():
    processes = [
        FakeProcess(
            "root",
            [
                make_exchange("reference"),
                make_exchange("provider-input"),
                make_exchange("co2"),
                make_exchange("co2e"),
                make_exchange("cutoff"),
            ],
        )
    ]

    ids = [
        "reference",
        "provider-input",
        "co2",
        "co2e",
        "cutoff",
    ]

    return ExportBundle(
        processes=processes,
        manifest={
            "dataset_version": "nexon-test",
            "process_count": 1,
            "process_ids": ["root"],
            "exchange_count": len(ids),
            "exchanges": [
                {"exchange_id": item, "process_id": "root"}
                for item in ids
            ],
            "exchange_sources": [
                {"exchange_id": item, "source_id": f"source-{item}"}
                for item in ids
            ],
            "sha256": "source-hash",
        },
    )


def test_filtered_bundle_keeps_only_requested_exchanges():
    source = make_bundle()

    result = _filtered_bundle(
        source,
        included_ids={"reference", "provider-input", "co2"},
        engine_label="numpy_ar6",
    )

    result_ids = {
        exchange.description.split("MOBIUS exchange ", 1)[1].split(";", 1)[0]
        for process in result.processes
        for exchange in process.exchanges
    }

    assert result_ids == {"reference", "provider-input", "co2"}
    assert result.manifest["exchange_count"] == 3
    assert {
        row["exchange_id"]
        for row in result.manifest["exchange_sources"]
    } == result_ids


def test_filter_does_not_mutate_source_bundle():
    source = make_bundle()
    original_count = len(source.processes[0].exchanges)

    _filtered_bundle(
        source,
        included_ids={"reference", "co2"},
        engine_label="numpy_ar6",
    )

    assert len(source.processes[0].exchanges) == original_count
    assert source.manifest["exchange_count"] == original_count


def test_filtered_bundle_updates_hashes():
    source = make_bundle()

    result = _filtered_bundle(
        source,
        included_ids={"reference", "co2"},
        engine_label="numpy_ar6",
    )

    assert result.manifest["sha256"] != source.manifest["sha256"]
    assert result.manifest["openlca_processes_sha256"]
    assert result.manifest["hybrid_engine_view"] == "numpy_ar6"


def test_filter_rejects_missing_manifest_exchange():
    source = make_bundle()

    with pytest.raises(
        HybridOrchestrationError,
        match="manifest is missing",
    ):
        _filtered_bundle(
            source,
            included_ids={"reference", "not-in-manifest"},
            engine_label="numpy_ar6",
        )


def test_filter_preserves_all_processes():
    source = make_bundle()

    result = _filtered_bundle(
        source,
        included_ids={"reference", "co2"},
        engine_label="numpy_ar6",
    )

    assert [process.id for process in result.processes] == ["root"]
    assert result.manifest["process_ids"] == ["root"]


def test_source_validation_rejects_duplicate_exported_exchange_ids():
    source = make_bundle()
    source.processes[0].exchanges.append(
        make_exchange("co2")
    )

    with pytest.raises(
        HybridOrchestrationError,
        match="Duplicate exported exchange ID",
    ):
        _validate_source_bundle(
            SimpleNamespace(
                process_ids=("root",),
                exchanges=[
                    {"id": item, "process_id": "root"}
                    for item in (
                        "reference",
                        "provider-input",
                        "co2",
                        "co2e",
                        "cutoff",
                    )
                ],
            ),
            source,
            {"root"},
        )


def test_source_validation_rejects_wrong_exchange_owner():
    source = make_bundle()
    source.processes[0].id = "wrong-process"

    resolved = SimpleNamespace(
        process_ids=("root",),
        exchanges=[
            {"id": item, "process_id": "root"}
            for item in (
                "reference",
                "provider-input",
                "co2",
                "co2e",
                "cutoff",
            )
        ],
    )

    with pytest.raises(
        HybridOrchestrationError,
        match="process closure",
    ):
        _validate_source_bundle(resolved, source, {"root"})


def test_source_validation_rejects_duplicate_manifest_exchange_ids():
    source = make_bundle()
    source.manifest["exchanges"].append(
        dict(source.manifest["exchanges"][0])
    )

    resolved = SimpleNamespace(
        process_ids=("root",),
        exchanges=[
            {"id": item, "process_id": "root"}
            for item in (
                "reference",
                "provider-input",
                "co2",
                "co2e",
                "cutoff",
            )
        ],
    )

    with pytest.raises(
        HybridOrchestrationError,
        match="duplicate exchange IDs",
    ):
        _validate_source_bundle(resolved, source, {"root"})


def test_source_validation_rejects_missing_dataset_version():
    source = make_bundle()
    source.manifest["dataset_version"] = ""

    resolved = SimpleNamespace(
        process_ids=("root",),
        exchanges=[
            {"id": item, "process_id": "root"}
            for item in (
                "reference",
                "provider-input",
                "co2",
                "co2e",
                "cutoff",
            )
        ],
    )

    with pytest.raises(
        HybridOrchestrationError,
        match="dataset_version",
    ):
        _validate_source_bundle(resolved, source, {"root"})
