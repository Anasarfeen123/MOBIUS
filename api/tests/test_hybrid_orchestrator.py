import json
from types import SimpleNamespace

import pytest

from app.engine.exporter import ExportBundle
from app.engine.hybrid_orchestrator import (
    HybridOrchestrationError,
    _filtered_bundle,
    _validate_source_bundle,
)


class FakeProcess:
    def __init__(self, process_id, exchanges):
        self.id = process_id
        self.exchanges = list(exchanges)

    def to_json(self):
        return json.dumps(
            {
                "id": self.id,
                "exchanges": [{"description": exchange.description} for exchange in self.exchanges],
            }
        )


def make_exchange(exchange_id):
    return SimpleNamespace(description=f"MOBIUS exchange {exchange_id}; flow_code=test")


def make_resolved():
    ids = [
        "reference",
        "provider-input",
        "co2",
        "co2e",
        "cutoff",
    ]

    return SimpleNamespace(
        process_ids=("root",),
        exchanges=[{"id": item, "process_id": "root"} for item in ids],
    )


def make_bundle():
    ids = [
        "reference",
        "provider-input",
        "co2",
        "co2e",
        "cutoff",
    ]

    processes = [
        FakeProcess(
            "root",
            [make_exchange(item) for item in ids],
        )
    ]

    manifest_exchanges = [{"exchange_id": item, "process_id": "root"} for item in ids]

    manifest = {
        "dataset_version": "nexon-test",
        "process_count": 1,
        "process_ids": ["root"],
        "exchange_count": len(ids),
        "processes": [{"process_id": "root"}],
        "exchanges": manifest_exchanges,
        "exchange_sources": [{"exchange_id": item, "source_id": f"source-{item}"} for item in ids],
        "source_inventory": [{"id": item, "process_id": "root"} for item in ids],
        "source_inventory_count": len(ids),
        "source_process_ids": ["root"],
        "source_exchange_ids": sorted(ids),
        "serialized_exchange_ids": sorted(ids),
        "sha256": "source-hash",
    }

    return ExportBundle(
        processes=processes,
        manifest=manifest,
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
    assert {row["exchange_id"] for row in result.manifest["exchange_sources"]} == result_ids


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
        match="process objects do not match",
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
    source.processes[0].exchanges.append(make_exchange("co2"))

    with pytest.raises(
        HybridOrchestrationError,
        match="Duplicate serialized exchange ID",
    ):
        _validate_source_bundle(
            make_resolved(),
            source,
            {"root"},
        )


def test_source_validation_rejects_wrong_exchange_owner():
    source = make_bundle()
    source.processes[0].id = "wrong-process"

    with pytest.raises(
        HybridOrchestrationError,
        match="Exported process objects",
    ):
        _validate_source_bundle(
            make_resolved(),
            source,
            {"root"},
        )


def test_source_validation_rejects_duplicate_manifest_exchange_ids():
    source = make_bundle()
    source.manifest["exchanges"].append(dict(source.manifest["exchanges"][0]))

    with pytest.raises(
        HybridOrchestrationError,
        match="duplicate serialized exchange IDs",
    ):
        _validate_source_bundle(
            make_resolved(),
            source,
            {"root"},
        )


def test_source_validation_rejects_missing_dataset_version():
    source = make_bundle()
    source.manifest["dataset_version"] = ""

    with pytest.raises(
        HybridOrchestrationError,
        match="dataset_version",
    ):
        _validate_source_bundle(
            make_resolved(),
            source,
            {"root"},
        )


def test_source_validation_rejects_incomplete_source_inventory():
    source = make_bundle()
    source.manifest["source_inventory"].pop()

    with pytest.raises(
        HybridOrchestrationError,
        match="Source inventory does not match",
    ):
        _validate_source_bundle(
            make_resolved(),
            source,
            {"root"},
        )


def test_source_validation_rejects_serialized_exchange_mismatch():
    source = make_bundle()
    source.manifest["serialized_exchange_ids"].remove("co2")

    with pytest.raises(
        HybridOrchestrationError,
        match="Declared serialized exchange IDs",
    ):
        _validate_source_bundle(
            make_resolved(),
            source,
            {"root"},
        )
