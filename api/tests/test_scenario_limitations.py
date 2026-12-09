"""Regression tests for dynamic scenario limitations and research-method opt-in guards."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

from app.engine_adapter import CalculationError, ProductionNumpyAdapter
from app.execution import scenario_limitations_with_codes
from app.production_model import RESEARCH_METHOD_NAME, load_research_characterisation
from app.provenance.snapshot import snapshot_hash
from tests.production_fixture import METHOD, TEST_FACTOR_SET
from tests.test_production_numpy_adapter import SNAPSHOT


def _clean_snapshot() -> dict[str, Any]:
    return {
        "synthetic": False,
        "disclosure_scope": "public",
        "characterisation": METHOD,
        "characterisation_set": deepcopy(TEST_FACTOR_SET),
        "variant": {"powertrain_code": "ICE_PETROL"},
        "scenario": {"full_chain": True, "blend": "E10"},
        "parameters": {"ef_wtt": 0.573},
        "specification_metadata": {
            "kerb_weight_kg": {
                "verification": "verified",
                "is_exact_oem_spec": True,
                "spec_grade": "exact_oem_declared",
            }
        },
        "product_system": {
            "processes": [
                {
                    "code": "steel",
                    "gas_basis": "co2e",
                    "gwp_set": "IPCC-AR6-GWP100",
                    "quality": {"origin": "india"},
                    "inputs": [],
                }
            ]
        },
        "process_inputs": [],
    }


def test_clean_published_snapshot_has_zero_limitations_and_validated_production() -> None:
    research, classification, codes, messages = scenario_limitations_with_codes(_clean_snapshot())
    assert research is False
    assert classification == "validated_production"
    assert codes == []
    assert messages == []


def test_synthetic_snapshot_classification() -> None:
    research, classification, codes, messages = scenario_limitations_with_codes({"synthetic": True})
    assert research is False
    assert classification == "illustrative_synthetic"
    assert codes == ["SYNTHETIC_ILLUSTRATIVE"]
    assert len(messages) == 1


def test_dynamic_limitation_codes_derived_from_snapshot_evidence() -> None:
    snap = _clean_snapshot()
    snap["disclosure_scope"] = "internal_educational"
    snap["characterisation"] = RESEARCH_METHOD_NAME
    snap["characterisation_set"] = load_research_characterisation()[RESEARCH_METHOD_NAME]
    snap["scenario"] = {"full_chain": False, "blend": "E0"}
    snap["parameters"] = {}
    snap["specification_metadata"] = {
        "kerb_weight_kg": {
            "verification": "unverified",
            "spec_grade": "model_family_range",
            "is_exact_oem_spec": False,
        },
        "arai_fuel_efficiency_kmpl": {
            "verification": "unverified",
            "spec_grade": "historical_literature_proxy",
            "is_exact_oem_spec": False,
        },
        "battery_pack_mass_kg": {
            "verification": "unverified",
            "spec_grade": "engineering_estimate",
            "is_exact_oem_spec": False,
        },
    }
    snap["product_system"]["processes"] = [
        {
            "code": "glider",
            "gas_basis": "co2e",
            "gwp_set": "EF 3.1 (IPCC 2021 / AR6)",
            "quality": {"origin": "foreign_or_generic"},
            "inputs": [{"flow": "missing-prov", "cutoff": True}],
        },
        {
            "code": "copper",
            "gas_basis": "co2e",
            "gwp_set": "EF 3.0 (IPCC 2013 / AR5)",
            "quality": {"origin": "foreign_or_generic"},
            "inputs": [],
        },
    ]

    research, classification, codes, messages = scenario_limitations_with_codes(snap)
    assert research is True
    assert classification == "internal_research_scenario"
    expected_codes = {
        "KERB_MASS_MIDPOINT",
        "HISTORICAL_FE_PROXY",
        "ESTIMATED_BATTERY_MASS",
        "MIXED_GWP_CHARACTERISATION",
        "MODEL_CUTOFFS",
        "FOREIGN_MATERIAL_PROVIDERS",
        "FUEL_CYCLE_BOUNDARY_ASYMMETRY",
        "E0_BASELINE_BENCHMARK",
        "INTERNAL_NON_REDISTRIBUTABLE",
    }
    assert expected_codes.issubset(set(codes))
    assert len(codes) == len(messages)


def test_research_characterisation_rejected_without_explicit_opt_in() -> None:
    research_set = load_research_characterisation()[RESEARCH_METHOD_NAME]
    assert research_set["research_only"] is True
    snap = deepcopy(SNAPSHOT)
    snap["characterisation"] = RESEARCH_METHOD_NAME
    snap["characterisation_set"] = research_set
    snap["characterisation_sha256"] = snapshot_hash(research_set)
    snap["disclosure_scope"] = "internal_educational"

    strict_adapter = ProductionNumpyAdapter(
        approved_factor_sets={METHOD: deepcopy(TEST_FACTOR_SET)}
    )
    with pytest.raises(CalculationError) as exc:
        strict_adapter.calculate(snap)
    assert exc.value.code == "VERSION_MISMATCH"
