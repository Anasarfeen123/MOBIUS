import copy

import olca_schema as schema
import pytest

from app.engine.export_bundle_transport import (
    ExportBundleTransportError,
    deserialize_export_bundle,
    serialize_export_bundle,
    verify_serialized_export_bundle,
)
from app.engine.exporter import ExportBundle


def _bundle():
    process = schema.Process(
        id="00000000-0000-0000-0000-000000000001",
        name="Transport test process",
    )
    return ExportBundle(
        processes=[process],
        manifest={
            "dataset_version": "transport-test",
            "processes": [
                {
                    "process_id": "00000000-0000-0000-0000-000000000001",
                    "stage": "materials",
                }
            ],
            "exchanges": [],
        },
    )


def test_export_bundle_round_trip_preserves_process_and_manifest():
    original = _bundle()

    payload = serialize_export_bundle(original)
    restored = deserialize_export_bundle(payload)

    assert len(restored.processes) == 1
    assert restored.processes[0].id == original.processes[0].id
    assert restored.processes[0].name == original.processes[0].name
    assert restored.manifest == original.manifest


def test_serialized_bundle_has_stable_digest():
    original = _bundle()

    first = serialize_export_bundle(original)
    second = serialize_export_bundle(original)

    assert first["sha256"] == second["sha256"]
    assert verify_serialized_export_bundle(first) == first["sha256"]


def test_payload_tampering_is_rejected():
    payload = serialize_export_bundle(_bundle())
    altered = copy.deepcopy(payload)
    altered["manifest"]["dataset_version"] = "tampered"

    with pytest.raises(
        ExportBundleTransportError,
        match="integrity check failed",
    ):
        deserialize_export_bundle(altered)


def test_unsupported_format_version_is_rejected():
    payload = serialize_export_bundle(_bundle())
    payload["format_version"] = 999

    with pytest.raises(
        ExportBundleTransportError,
        match="Unsupported export bundle format version",
    ):
        deserialize_export_bundle(payload)


def test_missing_payload_field_is_rejected():
    payload = serialize_export_bundle(_bundle())
    del payload["manifest"]

    with pytest.raises(
        ExportBundleTransportError,
        match="missing fields",
    ):
        deserialize_export_bundle(payload)


def test_empty_process_list_is_rejected():
    payload = serialize_export_bundle(_bundle())
    payload["processes"] = []

    with pytest.raises(
        ExportBundleTransportError,
        match="non-empty process list",
    ):
        deserialize_export_bundle(payload)


def test_non_schema_process_is_rejected():
    invalid = ExportBundle(
        processes=[{"id": "not-a-schema-process"}],
        manifest={},
    )

    with pytest.raises(
        ExportBundleTransportError,
        match=r"olca_schema\.Process",
    ):
        serialize_export_bundle(invalid)
