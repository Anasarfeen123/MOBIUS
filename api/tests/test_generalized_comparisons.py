from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi import Response
from starlette.requests import Request

from app.errors import MobiusError
from app.routers.analysis import PairOfRuns, _pair, _supported_range, comparison, perturb_snapshots


def _make_run_tuple(
    powertrain: str, *, sub: str = "CAR_COMPACT_SUV", total: float = 18000.0, research: bool = False
):
    vid = uuid4()
    rid = uuid4()
    dv_id = uuid4()
    snap = {
        "dataset_version_id": str(dv_id),
        "variant_id": str(vid),
        "variant": {
            "powertrain_code": powertrain,
            "subcategory_code": sub,
            "functional_unit": "1_km_over_150000km",
        },
        "boundary": "cradle_to_grave",
        "characterisation": "IPCC-AR6-GWP100",
        "characterisation_sha256": "h" * 64,
        "characterisation_set": {"version": "v1"},
        "versions": {"engine": "numpy-fallback"},
        "applicable_parameter_codes": ["lifetime_km"],
        "parameters": {"lifetime_km": 150000.0},
        "scenario": {
            "lifetime_km": 150000.0,
            "years": 15,
            "grid_scenario": "constant",
            "full_chain": False,
            "occupancy": 1,
            "battery_replacement": 0,
        },
        "fuel_boundary_contract": {"mode": "legacy_ttw"},
    }
    run_row = {"id": str(rid), "variant_id": str(vid), "snapshot": snap}
    res_payload = {
        "run_id": str(rid),
        "variant_id": str(vid),
        "lifetime_km": 150000.0,
        "total_kg_co2e": total,
        "fixed_kg_co2e": 6000.0,
        "per_km_kg_co2e": (total - 6000.0) / 150000.0,
        "annual_use_kg_co2e": [(total - 6000.0 - 1500.0) / 15.0] * 15,
        "stages": [
            {"stage": "materials", "kg_co2e": 4000.0},
            {"stage": "components", "kg_co2e": 1500.0},
            {"stage": "assembly", "kg_co2e": 300.0},
            {"stage": "distribution", "kg_co2e": 200.0},
            {"stage": "use", "kg_co2e": total - 7500.0},
            {"stage": "maintenance", "kg_co2e": 1500.0},
            {"stage": "end_of_life", "kg_co2e": 0.0},
        ],
        "scenario": snap["scenario"],
        "illustrative": False,
        "research_scenario": research,
        "disclosure_scope": "internal_educational" if research else "public",
        "limitations": ["Internal research draft"] if research else [],
        "limitation_codes": ["MIXED_GWP_CHARACTERISATION"] if research else [],
        "inventory_completeness": {
            "status": "COMPLETE",
            "comparison_suitable": True,
            "breakeven_suitable": True,
        },
        "scientific_suitability": {
            "mathematical_comparable": True,
            "comparison_suitable": not research,
            "breakeven_suitable": not research,
            "publication_eligible": not research,
            "status": "RESEARCH_ONLY" if research else "SUITABLE",
            "reasons": ["Internal research draft"] if research else [],
        },
    }
    return run_row, res_payload


class _FakeDb:
    def execute(self, stmt, params=None):
        return SimpleNamespace(scalar_one=lambda: "1_km_over_150000km")


@pytest.mark.parametrize(
    ("pt_a", "pt_b"),
    [
        ("ICE_PETROL", "ICE_PETROL"),
        ("BEV", "BEV"),
        ("ICE_DIESEL", "ICE_DIESEL"),
        ("CNG", "BEV"),
        ("HEV", "ICE_PETROL"),
        ("BEV", "ICE_PETROL"),
    ],
)
def test_generalized_pair_allows_compatible_powertrains_and_returns_exploratory_difference(
    pt_a: str, pt_b: str
):
    r1 = _make_run_tuple(pt_a, total=15000.0, research=True)
    r2 = _make_run_tuple(pt_b, total=21000.0, research=True)
    # Align dataset_version_id
    r2[0]["snapshot"]["dataset_version_id"] = r1[0]["snapshot"]["dataset_version_id"]

    req = Request({"type": "http", "headers": [], "client": ("127.0.0.1", 12345)})
    resp = Response()
    exec_svc = SimpleNamespace(
        db=lambda: nullcontext(_FakeDb()),
        adapter=SimpleNamespace(synthetic=False),
    )

    with (
        patch("app.routers.analysis.stored_result", side_effect=[r1, r2]),
        patch("app.routers.analysis.enforce_internal_auth_state", return_value=(True, False)),
    ):
        out = comparison(
            PairOfRuns(run_ids=(r1[0]["id"], r2[0]["id"])),
            req,
            resp,
            exec_svc,
        )

    assert out["comparable"] is True
    assert out["scientific_suitability"]["mathematical_comparable"] is True
    assert out["scientific_suitability"]["comparison_suitable"] is False
    assert out["breakeven_definitive"] is False
    assert out["difference_kg_co2e"] == pytest.approx(
        (r2[1]["total_kg_co2e"] - r1[1]["total_kg_co2e"])
        if (pt_b == "BEV" and pt_a != "BEV")
        else (r1[1]["total_kg_co2e"] - r2[1]["total_kg_co2e"])
    )


def test_pair_rejects_identical_run_ids_and_mismatched_subcategory():
    r1 = _make_run_tuple("ICE_PETROL")
    r2 = _make_run_tuple("ICE_PETROL", sub="CAR_SUV")
    r2[0]["snapshot"]["dataset_version_id"] = r1[0]["snapshot"]["dataset_version_id"]
    exec_svc = SimpleNamespace(adapter=SimpleNamespace(synthetic=False))

    with (
        patch("app.routers.analysis.stored_result", side_effect=[r1, r1]),
        pytest.raises(MobiusError, match="Runs cannot be compared"),
    ):
        _pair(
            _FakeDb(), (r1[0]["id"], r1[0]["id"]), exec_svc, allow_internal_educational_use=True
        )

    with (
        patch("app.routers.analysis.stored_result", side_effect=[r1, r2]),
        pytest.raises(MobiusError, match="Runs cannot be compared"),
    ):
        _pair(
            _FakeDb(), (r1[0]["id"], r2[0]["id"]), exec_svc, allow_internal_educational_use=True
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [("grid_scenario", "high_ambition"), ("battery_replacement", 1), ("cell_country", "CN")],
)
def test_controlled_ev_pair_rejects_mismatched_scenario(field, value):
    r1 = _make_run_tuple("BEV")
    r2 = _make_run_tuple("BEV")
    r2[0]["snapshot"]["dataset_version_id"] = r1[0]["snapshot"]["dataset_version_id"]
    r2[0]["snapshot"]["scenario"][field] = value
    exec_svc = SimpleNamespace(adapter=SimpleNamespace(synthetic=False))
    with (
        patch("app.routers.analysis.stored_result", side_effect=[r1, r2]),
        pytest.raises(MobiusError, match="Runs cannot be compared"),
    ):
        _pair(_FakeDb(), (r1[0]["id"], r2[0]["id"]), exec_svc)


def test_same_powertrain_efficiency_is_not_shared_sensitivity():
    a = {"synthetic": False, "parameters": {"fe_test": 40.0}}
    b = {"synthetic": False, "parameters": {"fe_test": 60.0}}
    definition, reason = _supported_range("fe_test", a, b)
    assert definition is None
    assert reason == "Vehicle-specific input requires independent perturbation"
    with pytest.raises(MobiusError, match="independent ranges"):
        perturb_snapshots(a, b, "fe_test", 50.0)
    assert a["parameters"]["fe_test"] == 40.0
    assert b["parameters"]["fe_test"] == 60.0
