from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from run_nexon_hybrid import ROOTS, _root_reference, _write_report, build_readiness_report


def resolved_fixture(powertrain: str, *, amount: float = 1.0) -> SimpleNamespace:
    """Build a synthetic resolver response for CLI validation tests only."""
    root = ROOTS[powertrain]
    root_name = "Tata Nexon.ev 45 kWh LFP" if powertrain == "BEV" else "Tata Nexon Petrol"
    ref_flow = "nexon-ev-vehicle" if powertrain == "BEV" else "nexon-petrol-vehicle"
    exchanges = [
        {
            "id": root["reference_exchange_id"],
            "process_id": root["process_id"],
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
            "process_id": root["process_id"],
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
            "process_id": root["process_id"],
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
            "process_id": root["process_id"],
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
            "label": "nexon-research-scenario-20261208-v3",
            "status": "draft",
            "is_synthetic": False,
        },
        root_process={"id": root["process_id"], "code": ref_flow, "name": root_name},
        processes=({"id": root["process_id"]},),
        exchanges=tuple(exchanges),
        units=(
            {"id": "item-unit", "symbol": "item"},
            {"id": "kg-unit", "symbol": "kg"},
        ),
        process_ids=(root["process_id"],),
        exchange_ids=tuple(row["id"] for row in exchanges),
    )


@pytest.mark.parametrize("powertrain", ["BEV", "ICE_PETROL"])
def test_root_demand_comes_from_the_database_reference_exchange(powertrain: str) -> None:
    resolved = resolved_fixture(powertrain)

    reference, blockers = _root_reference(resolved, powertrain)

    assert reference is not None
    assert reference["id"] == ROOTS[powertrain]["reference_exchange_id"]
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
    assert any("Physical CO2" in item for item in report["blockers"])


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
