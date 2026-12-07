"""Source-neutral arithmetic checks; these inputs are illustrative, not production evidence."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from independent_acceptance import compare, compare_rerun


def illustrative_pair() -> tuple[dict, dict]:
    stages = (
        "materials",
        "components",
        "assembly",
        "distribution",
        "maintenance",
        "end_of_life",
    )
    reference = {
        "mode": "synthetic",
        "gwp_set": "IPCC-AR6-GWP100",
        "snapshot_sha256": "a" * 64,
        "product_system_sha256": "b" * 64,
        "lifetime_km": "100",
        "eol_credit_kg_co2e": "0",
        "inventory": [
            {
                "id": stage,
                "stage": stage,
                "quantity": "1",
                "factor": "1",
                "activity_unit": "item",
                "factor_denominator_unit": "item",
                "gwp_set": "IPCC-AR6-GWP100",
                "status": "resolved",
            }
            for stage in stages
        ],
        "use": {
            "kind": "BEV",
            "efficiency_km_per_kwh": "10",
            "real_world_efficiency_ratio": "1",
            "efficiency_basis": "test_cycle",
            "charging_efficiency": "1",
            "electricity_measurement": "battery",
            "years": [
                {
                    "year": 1,
                    "distance_km": "100",
                    "grid_basis": "delivered",
                    "td_loss": "0",
                    "grid_factor_kg_per_kwh": "0.5",
                }
            ],
        },
    }
    result = {
        "mode": "synthetic",
        "gwp_set": "IPCC-AR6-GWP100",
        "snapshot_sha256": "a" * 64,
        "product_system_sha256": "b" * 64,
        "engine_version": "illustrative-only",
        "stages": {**dict.fromkeys(stages, "1"), "use": "5"},
        "total_kg_co2e": "11",
        "eol_credit_kg_co2e": "0",
    }
    return reference, result


def test_independent_arithmetic_and_exact_rerun() -> None:
    reference, result = illustrative_pair()
    report = compare(reference, result)
    assert report["V10_arithmetic"] and report["V14_arithmetic"] and report["stage_closure"]
    assert compare_rerun(result, copy.deepcopy(result))
    result["engine_version"] = "changed"
    assert not compare_rerun(illustrative_pair()[1], result)


def test_missing_or_unresolved_stage_rejected() -> None:
    reference, result = illustrative_pair()
    reference["inventory"][0]["status"] = "pending"
    with pytest.raises(ValueError, match="unresolved"):
        compare(reference, result)
    reference, result = illustrative_pair()
    reference["inventory"].pop()
    with pytest.raises(ValueError, match="missing stage"):
        compare(reference, result)


def test_pinning_and_double_loss_rejected() -> None:
    reference, result = illustrative_pair()
    result["snapshot_sha256"] = "c" * 64
    with pytest.raises(ValueError, match="pinned inputs"):
        compare(reference, result)
    reference, result = illustrative_pair()
    reference["use"]["years"][0]["td_loss"] = "0.1"
    with pytest.raises(ValueError, match="double transmission loss"):
        compare(reference, result)


def test_production_candidate_requires_source_pin() -> None:
    reference, result = illustrative_pair()
    reference["mode"] = result["mode"] = "production_candidate"
    reference["dataset_version"] = "draft-example"
    with pytest.raises(ValueError, match="invalid SHA-256"):
        compare(reference, result)
