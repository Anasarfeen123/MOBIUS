"""ICE path checks for the existing independent checker; fictional values only."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from independent_acceptance import compare


def pair():
    stages = ("materials", "components", "assembly", "distribution", "maintenance", "end_of_life")
    shared = {
        "mode": "synthetic",
        "gwp_set": "IPCC-AR6-GWP100",
        "snapshot_sha256": "a" * 64,
        "product_system_sha256": "b" * 64,
        "eol_credit_kg_co2e": "0",
    }
    ref = {
        **shared,
        "lifetime_km": "1200",
        "inventory": [
            {
                "id": s,
                "stage": s,
                "quantity": "1",
                "factor": "1",
                "activity_unit": "item",
                "factor_denominator_unit": "item",
                "gwp_set": "IPCC-AR6-GWP100",
                "status": "resolved",
            }
            for s in stages
        ],
        "use": {
            "kind": "ICE_PETROL",
            "fuel_economy_km_per_litre": "15",
            "real_world_efficiency_ratio": "0.8",
            "efficiency_basis": "test_cycle",
            "fossil_petrol_volume_share": "0.8",
            "petrol_density_kg_per_litre": "0.75",
            "ncv_mj_per_kg": "40",
            "ef_kg_co2_per_gj": "70",
            "wtt_kg_co2e_per_litre": "0.3",
            "other_tailpipe_kg_co2e_per_litre": "0.02",
        },
    }
    # 100 litres x (1.68 fossil tailpipe + .30 WTT + .02 other tailpipe) = 200.
    result = {
        **shared,
        "engine_version": "fictional",
        "stages": {**dict.fromkeys(stages, "1"), "use": "200"},
        "total_kg_co2e": "206",
    }
    return ref, result


def test_petrol_independent_arithmetic():
    report = compare(*pair())
    assert report["V10_arithmetic"] and report["V14_arithmetic"] and report["stage_closure"]


def test_petrol_wrong_engine_use_detected():
    ref, result = pair()
    result["stages"]["use"] = "201"
    result["total_kg_co2e"] = "207"
    assert not compare(ref, result)["V10_arithmetic"]


@pytest.mark.parametrize(
    "patch",
    [
        {"fossil_petrol_volume_share": "1.1"},
        {"efficiency_basis": "measured_real_world"},
        {"wtt_kg_co2e_per_litre": "-1"},
    ],
)
def test_invalid_petrol_assumptions(patch):
    ref, result = pair()
    ref["use"].update(patch)
    with pytest.raises(ValueError):
        compare(ref, result)
