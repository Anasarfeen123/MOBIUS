import copy
from uuid import UUID

import pytest

from app.provenance.run_export import (
    build_run_export,
    build_run_export_from_payload,
    run_export_json,
    run_export_json_from_payload,
)
from app.provenance.snapshot import snapshot_hash
from app.schemas import RunResult


@pytest.fixture
def run_and_result():
    run_id = UUID("00000000-0000-0000-0000-000000000001")
    variant_id = UUID("00000000-0000-0000-0000-000000000002")

    snapshot = {
        "synthetic": False,
        "disclosure_scope": "public",
        "scenario": {"lifetime_km": 150000},
        "parameters": {"grid_ef": 0.42},
    }
    digest = snapshot_hash(snapshot)

    run = {
        "id": str(run_id),
        "variant_id": str(variant_id),
        "dataset_version": "dataset-v1",
        "engine": "numpy-fallback",
        "status": "succeeded",
        "snapshot": snapshot,
        "snapshot_hash": digest,
    }

    quality_fields = {
        "source_type": {"government": 1.0},
        "verification": {"verified": 1.0},
        "origin": {"india": 1.0},
        "transformation": {"none": 1.0},
        "estimation_basis": {"measured": 1.0},
        "publication_status": {"published": 1.0},
    }

    result = RunResult.model_validate(
        {
            "run_id": str(run_id),
            "variant_id": str(variant_id),
            "snapshot_hash": digest,
            "dataset_version": "dataset-v1",
            "engine": "numpy-fallback",
            "mode": "live",
            "illustrative": False,
            "functional_unit": "vehicle_km",
            "lifetime_km": 150000,
            "total_kg_co2e": 125.5,
            "stages": [
                {"stage": "materials", "kg_co2e": 30.0},
                {"stage": "components", "kg_co2e": 25.0},
                {"stage": "assembly", "kg_co2e": 10.0},
                {"stage": "distribution", "kg_co2e": 5.0},
                {"stage": "use", "kg_co2e": 45.0},
                {"stage": "maintenance", "kg_co2e": 8.0},
                {"stage": "end_of_life", "kg_co2e": 2.5},
            ],
            "eol_credit_kg_co2e": 0.0,
            "fixed_kg_co2e": 80.5,
            "per_km_kg_co2e": 0.0003,
            "quality_shares": {
                "by_field": quality_fields,
                "proxy": 0.0,
                "adapted": 0.0,
                "estimated": 0.0,
                "user_assumption": 0.0,
            },
            "inputs": [],
            "annual_use_kg_co2e": [15.0, 15.0, 15.0],
            "scenario": {
                "dataset_version": "dataset-v1",
                "lifetime_km": 150000,
                "years": 3,
                "grid_scenario": "constant",
                "blend": "E0",
                "full_chain": True,
                "occupancy": 1.0,
                "battery_replacement": 0,
                "cell_country": "IN",
            },
            "versions": {
                "engine": "test",
                "dataset": "dataset-v1",
            },
        }
    )

    return run, result


def test_export_contains_snapshot_and_result(run_and_result):
    run, result = run_and_result

    export = build_run_export(run, result)

    assert export["schema"] == "mobius.calculation-run-export"
    assert export["schema_version"] == 1
    assert export["snapshot"]["content"] == run["snapshot"]
    assert export["result"]["content"] == result.model_dump(mode="json")
    assert export["snapshot"]["sha256"] == run["snapshot_hash"]


def test_export_hashes_are_independently_verifiable(run_and_result):
    run, result = run_and_result

    export = build_run_export(run, result)

    assert export["snapshot"]["sha256"] == snapshot_hash(export["snapshot"]["content"])
    assert export["result"]["sha256"] == snapshot_hash(export["result"]["content"])

    body = {key: value for key, value in export.items() if key != "artifact_sha256"}
    assert export["artifact_sha256"] == snapshot_hash(body)


def test_export_is_deterministic(run_and_result):
    run, result = run_and_result

    first = run_export_json(run, result)
    second = run_export_json(run, result)

    assert first == second


def test_export_does_not_mutate_inputs(run_and_result):
    run, result = run_and_result
    original_run = copy.deepcopy(run)
    original_result = result.model_dump(mode="python")

    build_run_export(run, result)

    assert run == original_run
    assert result.model_dump(mode="python") == original_result


def test_export_rejects_tampered_snapshot(run_and_result):
    run, result = run_and_result
    run["snapshot"]["scenario"]["lifetime_km"] = 200000

    with pytest.raises(ValueError, match="snapshot hash"):
        build_run_export(run, result)


def test_export_rejects_result_snapshot_mismatch(run_and_result):
    run, result = run_and_result
    result_data = result.model_dump(mode="json")
    result_data["snapshot_hash"] = "invalid"
    invalid_result = RunResult.model_validate(result_data)

    with pytest.raises(ValueError, match="Result snapshot hash"):
        build_run_export(run, invalid_result)


@pytest.mark.parametrize(
    "field,value",
    [
        ("run_id", "00000000-0000-0000-0000-000000000099"),
        ("variant_id", "00000000-0000-0000-0000-000000000099"),
        ("dataset_version", "different-dataset"),
        ("engine", "openlca-ipc"),
    ],
)
def test_export_rejects_result_metadata_mismatch(run_and_result, field, value):
    run, result = run_and_result
    result_data = result.model_dump(mode="json")
    result_data[field] = value
    mismatched_result = RunResult.model_validate(result_data)

    with pytest.raises(ValueError, match=field):
        build_run_export(run, mismatched_result)


def test_export_rejects_missing_run_metadata(run_and_result):
    run, result = run_and_result
    run["variant_id"] = ""

    with pytest.raises(ValueError, match="required run metadata"):
        build_run_export(run, result)


def test_export_rejects_unvalidated_result_mapping(run_and_result):
    run, result = run_and_result

    with pytest.raises(TypeError, match="validated RunResult"):
        build_run_export(run, result.model_dump(mode="json"))


@pytest.mark.parametrize("status", ["queued", "running", "failed", "unknown", None])
def test_export_rejects_non_succeeded_run(run_and_result, status):
    run, result = run_and_result
    run["status"] = status

    with pytest.raises(ValueError, match="succeeded run"):
        build_run_export(run, result)


def test_export_accepts_succeeded_run(run_and_result):
    run, result = run_and_result
    run["status"] = "succeeded"

    export = build_run_export(run, result)

    assert export["run"]["status"] == "succeeded"


def test_payload_adapter_validates_and_builds_export(run_and_result):
    run, result = run_and_result
    payload = result.model_dump(mode="json")

    export = build_run_export_from_payload(run, payload)

    assert export["result"]["content"] == payload
    assert export["artifact_sha256"] == snapshot_hash(
        {key: value for key, value in export.items() if key != "artifact_sha256"}
    )


def test_payload_adapter_rejects_invalid_payload(run_and_result):
    run, result = run_and_result
    payload = result.model_dump(mode="json")
    payload["total_kg_co2e"] = "invalid"

    with pytest.raises(ValueError, match="contract validation"):
        build_run_export_from_payload(run, payload)


def test_payload_adapter_rejects_non_mapping(run_and_result):
    run, _ = run_and_result

    with pytest.raises(TypeError, match="must be a mapping"):
        build_run_export_from_payload(run, None)


def test_payload_json_is_deterministic(run_and_result):
    run, result = run_and_result
    payload = result.model_dump(mode="json")

    first = run_export_json_from_payload(run, payload)
    second = run_export_json_from_payload(run, payload)

    assert first == second
    assert first == run_export_json(run, result)


@pytest.mark.parametrize("scope", ["internal_educational", None])
def test_export_requires_authorization_for_private_or_unscoped_snapshot(run_and_result, scope):
    run, result = run_and_result
    run["snapshot"]["disclosure_scope"] = scope
    run["snapshot_hash"] = snapshot_hash(run["snapshot"])
    result = result.model_copy(update={"snapshot_hash": run["snapshot_hash"]})

    with pytest.raises(ValueError, match="authorized internal disclosure"):
        run_export_json(run, result)

    assert (
        build_run_export(run, result, allow_internal_educational_use=True)["snapshot"]["content"]
        == run["snapshot"]
    )
