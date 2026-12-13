from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import run_nexon_hybrid
from run_nexon_hybrid import ROOT_CODES, _root_reference, _write_report, build_readiness_report


def resolved_fixture(powertrain: str, *, amount: float = 1.0) -> SimpleNamespace:
    """Build a synthetic resolver response for CLI validation tests only."""
    root_code = ROOT_CODES[powertrain]
    root_name = "Tata Nexon.ev 45 kWh LFP" if powertrain == "BEV" else "Tata Nexon Petrol"
    ref_flow = root_code
    exchanges = [
        {
            "id": "root-reference",
            "process_id": "root-process",
            "flow_code": ref_flow,
            "amount": amount,
            "unit_id": "item-unit",
            "direction": "output",
            "provider_id": None,
            "is_reference": True,
            "is_elementary": False,
            "is_cutoff": False,
        },
        {
            "id": "physical-co2",
            "process_id": "root-process",
            "flow_code": "co2_fossil_air",
            "amount": 12.5,
            "unit_id": "kg-unit",
            "direction": "output",
            "provider_id": None,
            "is_reference": False,
            "is_elementary": True,
            "is_cutoff": False,
        },
        {
            "id": "reported-co2e",
            "process_id": "root-process",
            "flow_code": "ghg_co2e_air",
            "amount": 7.0,
            "unit_id": "kg-unit",
            "direction": "output",
            "provider_id": None,
            "is_reference": False,
            "is_elementary": True,
            "is_cutoff": False,
        },
        {
            "id": "cutoff-flow",
            "process_id": "root-process",
            "flow_code": "unresolved-cutoff",
            "amount": 2.0,
            "unit_id": "kg-unit",
            "direction": "input",
            "provider_id": None,
            "is_reference": False,
            "is_elementary": False,
            "is_cutoff": True,
        },
    ]
    return SimpleNamespace(
        dataset_version={
            "id": "dataset-id",
            "label": "nexon-research-scenario-20261211-evidence-v2",
            "status": "draft",
            "is_synthetic": False,
        },
        root_process={"id": "root-process", "code": ref_flow, "name": root_name},
        processes=({"id": "root-process", "gas_basis": "co2", "gwp_set": None},),
        exchanges=tuple(exchanges),
        units=(
            {"id": "item-unit", "symbol": "item"},
            {"id": "kg-unit", "symbol": "kg"},
        ),
        process_ids=("root-process",),
        exchange_ids=tuple(row["id"] for row in exchanges),
    )


@pytest.mark.parametrize("powertrain", ["BEV", "ICE_PETROL"])
def test_root_demand_comes_from_the_database_reference_exchange(powertrain: str) -> None:
    resolved = resolved_fixture(powertrain)

    reference, blockers = _root_reference(resolved, powertrain)

    assert reference is not None
    assert reference["flow_code"] == ROOT_CODES[powertrain]
    assert reference["amount"] == 1.0
    assert blockers == []


@pytest.mark.parametrize("powertrain", ["BEV", "ICE_PETROL"])
def test_readiness_report_preserves_inventory_and_fails_closed(powertrain: str) -> None:
    report = build_readiness_report(
        resolved_fixture(powertrain),
        powertrain=powertrain,
        mappings={},
        mapping_file_sha256="mapping-hash",
        requested_method={
            "impact_method_id": None,
            "impact_method_name": None,
            "impact_category_id": None,
        },
    )

    assert report["status"] == "blocked"
    assert report["calculation_executed"] is False
    assert report["root"]["demand_amount"] == 1.0
    assert report["root"]["demand_unit"] == "item"
    assert report["inventory"]["exchange_count"] == 4
    assert report["inventory"]["cutoff_count_excluded_from_engines"] == 1
    assert report["inventory"]["aggregate_co2e_count_unharmonized"] == 1
    assert report["characterisation"]["numpy_ar6_factor_available"] is True
    assert report["characterisation"]["physical_flow_identity_verified"] is False
    assert report["engine_results"] == {
        "openlca": None,
        "numpy_ar6": None,
        "reconciliation": None,
    }
    assert any("structural product flows" in item for item in report["blockers"])
    assert any("Physical fossil CO2" in item for item in report["blockers"])
    # The errata method is a research recommendation, never recorded as approved or pinned.
    assert report["characterisation"]["approval_status"] == "research_recommendation"
    assert not any("pinned" in item.lower() for item in report["blockers"])


def test_source_reviewed_fossil_co2_mapping_is_eligible_for_research_preflight() -> None:
    mapping = {
        "status": "verified",
        "mapping_scope": "research",
        "flow_id": "349b29d1-3e58-4c66-98b9-9d1a076efd2e",
        "flow_name": "Carbon dioxide, fossil",
        "flow_type": "elementary",
        "flow_category": "Elementary flows/Emission to air/unspecified",
        "flow_property_name": "Mass",
        "unit_name": "kg",
        "openlca_reference_unit": "kg",
        "flow_compartment": "Emission to air",
        "flow_subcompartment": "unspecified",
    }
    report = build_readiness_report(
        resolved_fixture("BEV"),
        powertrain="BEV",
        mappings={"co2_fossil_air": mapping},
        mapping_file_sha256="mapping-hash",
        requested_method={
            "impact_method_id": "method-id",
            "impact_method_name": "method-name",
            "impact_category_id": "category-id",
        },
    )

    assert report["characterisation"]["physical_flow_identity_verified"] is True
    assert not any("Physical fossil CO2" in item for item in report["blockers"])


def test_unconfirmed_reference_amount_is_rejected() -> None:
    _, blockers = _root_reference(resolved_fixture("BEV", amount=2.0), "BEV")

    assert "Root reference exchange does not confirm a demand of exactly 1 item." in blockers


def test_report_export_is_machine_readable_and_deterministic(tmp_path: Path) -> None:
    report = build_readiness_report(
        resolved_fixture("BEV"),
        powertrain="BEV",
        mappings={},
        mapping_file_sha256="mapping-hash",
        requested_method={
            "impact_method_id": None,
            "impact_method_name": None,
            "impact_category_id": None,
        },
    )
    output = tmp_path / "nexon-validation.json"

    _write_report(report, output)

    import json

    written = json.loads(output.read_text(encoding="utf-8"))
    assert written["provenance"]["manifest_sha256"] == report["provenance"]["manifest_sha256"]


def test_unsupported_dataset_is_refused_before_any_database_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_database(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the database must not be read for an unsupported dataset")

    monkeypatch.setattr(run_nexon_hybrid, "get_settings", no_database)
    monkeypatch.setattr(run_nexon_hybrid, "create_engine", no_database)
    output = tmp_path / "report.json"

    code = run_nexon_hybrid.main(
        ["--powertrain", "BEV", "--dataset-version", "some-other-version", "--output", str(output)]
    )

    assert code == 2
    report = json.loads(output.read_text())
    assert report["status"] == "blocked"
    assert report["calculation_executed"] is False
    assert report["blockers"] == [
        "Validation failed (ValueError); inspect the dataset and configuration."
    ]


@pytest.mark.parametrize("powertrain", ["ice", "bev"])
def test_committed_readiness_reports_record_a_research_recommendation_only(
    powertrain: str,
) -> None:
    path = (
        Path(__file__).resolve().parents[2]
        / "data/exports/validation"
        / f"nexon-supabase-evidence-v2-{powertrain}-readiness.json"
    )
    report = json.loads(path.read_text())
    assert report["status"] == "ready_for_engine_preflight"
    assert report["calculation_executed"] is False
    assert report["characterisation"]["approval_status"] == "research_recommendation"
    assert report["mapping_validation"]["unresolved_flow_codes"][
        "structural_product_flows"
    ] == []
    assert report["mapping_validation"]["unresolved_flow_codes"]["elementary_flows"] == [
        "ghg_co2e_air"
    ]
    assert report["inventory"]["aggregate_co2e_count_unharmonized"] > 0
    assert report["inventory"]["cutoff_count_excluded_from_engines"] > 0
    assert not any("pinned" in item.lower() for item in report["blockers"])
