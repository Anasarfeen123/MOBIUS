from types import SimpleNamespace

import pytest

from app.engine import export_pipeline
from app.engine.export_pipeline import import_export_bundle
from app.engine.exporter import ExportBundle, build_export
from tests.test_exporter import sample_data


class FakeIPCClient:
    def __init__(self):
        self.calls = []
        self.get_calls = []
        self.entities = {}

    def put(self, model):
        self.calls.append(model)
        self.entities[model.id] = model
        return SimpleNamespace(id=model.id)

    def get(self, model_type, uid=None, name=None):
        self.get_calls.append((model_type, uid, name))
        return self.entities.get(uid)


def make_bundle():
    processes = [
        SimpleNamespace(id="p1", name="Process 1"),
        SimpleNamespace(id="p2", name="Process 2"),
    ]

    return ExportBundle(
        processes=processes,
        manifest={
            "sha256": "abc123",
            "dataset_version": "test-v1",
        },
    )


def test_pipeline_imports_exported_processes():
    bundle = make_bundle()
    client = FakeIPCClient()

    result = import_export_bundle(client, bundle)

    assert result.manifest_hash == "abc123"
    assert result.import_report.success_count == 2
    assert result.import_report.failure_count == 0
    assert len(client.calls) == 2


def test_pipeline_preserves_manifest_json():
    bundle = make_bundle()
    client = FakeIPCClient()

    result = import_export_bundle(client, bundle)

    assert result.manifest_json == bundle.manifest_json()


def test_pipeline_returns_partial_import_failures():
    bundle = make_bundle()

    class PartialFailureClient:
        def __init__(self):
            self.calls = 0
            self.entities = {}

        def put(self, model):
            self.calls += 1

            if self.calls == 1:
                return None

            self.entities[model.id] = model
            return SimpleNamespace(id="p2")

        def get(self, model_type, uid=None, name=None):
            return self.entities.get(uid)

    result = import_export_bundle(PartialFailureClient(), bundle)

    assert result.import_report.success_count == 1
    assert result.import_report.failure_count == 1
    assert result.import_report.failed[0].process_id == "p1"


def test_pipeline_rejects_missing_manifest_hash():
    bundle = ExportBundle(
        processes=[],
        manifest={"dataset_version": "test-v1"},
    )

    with pytest.raises(
        ValueError,
        match="Export manifest is missing its SHA-256 hash",
    ):
        import_export_bundle(FakeIPCClient(), bundle)


def test_pipeline_accepts_real_exporter_bundle():
    processes, exchanges, units, mappings = sample_data()

    bundle = build_export(
        "test-v1",
        processes,
        exchanges,
        units,
        mappings,
        [],
        allow_test_mappings=True,
    )

    client = FakeIPCClient()

    result = import_export_bundle(client, bundle)

    assert result.manifest_hash == bundle.manifest["sha256"]
    assert result.import_report.success_count == 1
    assert result.import_report.failure_count == 0
    assert client.calls == bundle.processes


def test_database_export_is_explicitly_connected_to_ipc_runner(
    monkeypatch: pytest.MonkeyPatch,
):
    connection = object()
    engine = object()
    bundle = make_bundle()
    calculation = object()
    captured: dict[str, object] = {}

    def fake_export(received_connection, label, mappings, *, required_status):
        captured["connection"] = received_connection
        captured["label"] = label
        captured["mappings"] = mappings
        captured["required_status"] = required_status
        return bundle

    def fake_run(received_engine, received_bundle, **kwargs):
        captured["engine"] = received_engine
        captured["bundle"] = received_bundle
        captured["calculation"] = kwargs
        return calculation

    monkeypatch.setattr(export_pipeline, "build_export_from_database", fake_export)
    monkeypatch.setattr(export_pipeline, "run_with_engine", fake_run)
    result = export_pipeline.export_and_calculate_from_database(
        connection,  # type: ignore[arg-type]
        "draft-v1",
        engine,  # type: ignore[arg-type]
        demand_flow_id="product-flow",
        demand_amount=1.0,
        functional_unit="1 item",
        impact_method_id="gwp-method",
        impact_method_name="Pinned GWP100",
        flow_mappings={"product": {"flow_id": "test", "mapping_scope": "test_only"}},
    )

    assert result.export_bundle is bundle
    assert result.calculation is calculation
    assert captured["connection"] is connection
    assert captured["engine"] is engine
    assert captured["bundle"] is bundle
