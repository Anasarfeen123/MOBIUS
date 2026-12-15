from __future__ import annotations

from uuid import uuid4

import pytest

from app.calc.fuel_boundary import compute_annual_use_phase_with_contract, grid_ef_series
from app.engine_adapter import SyntheticMatrixAdapter
from app.execution import (
    MobiusError,
    build_scientific_suitability,
    resolve_snapshot,
    scenario_limitations_with_codes,
)
from app.schemas import Scenario


def _base_snapshot(powertrain: str, grid_scenario: str, *, mode: str = "legacy_ttw") -> dict:
    contract = None
    if mode == "e0_full_chain_research":
        contract = {
            "mode": "e0_full_chain_research",
            "gasoline_wtt_kg_co2e_per_l": 0.45,
            "factory_fill_litres": 0.0,
        }
    return {
        "variant": {"powertrain_code": powertrain, "subcategory_code": "CAR_COMPACT_SUV"},
        "scenario": {
            "dataset_version": "mobius-canonical-candidate-v1",
            "validation_mode": "HACKATHON",
            "lifetime_km": 150000,
            "years": 15,
            "grid_scenario": grid_scenario,
            "blend": "E0",
            "full_chain": mode == "e0_full_chain_research",
            "occupancy": 1,
            "battery_replacement": 0,
            "cell_country": "IN",
            "user_assumptions": [],
        },
        "parameters": {
            "grid_ef": 0.675,
            "grid_non_co2_kg_co2e_per_kwh_gen": 0.01,
            "upstream_coal_supply_kg_co2e_per_kwh_gen": 0.02,
            "eta_batt": 8.0,
            "eta_chg": 0.87,
            "lambda_td": 0.1763,
            "fe_test": 17.44,
            "k_rw": 0.85,
            "ef_fuel": 69.3,
            "ncv": 44.3,
            "density": 0.7475,
            "uf_ev": 0.6,
            "h2_wtt_kg_co2e_per_kg": 1.5,
            "gasoline_wtt_g_co2e_per_mj": 17.3,
        },
        "fuel_boundary_contract": contract,
    }


def test_grid_ef_series_compounded_decline():
    s_const = grid_ef_series(0.675, "constant", 15)
    s_ren = grid_ef_series(0.675, "switch_to_renewables", 15)
    s_high = grid_ef_series(0.675, "high_ambition", 15)

    assert len(s_const) == 15
    assert s_const[0] == pytest.approx(0.675)
    assert s_const[14] == pytest.approx(0.675)
    assert s_ren[0] == pytest.approx(0.675)
    assert s_ren[1] == pytest.approx(0.675 * 0.97)
    assert s_ren[14] == pytest.approx(0.675 * (0.97 ** 14))
    assert s_high[0] == pytest.approx(0.675)
    assert s_high[1] == pytest.approx(0.675 * 0.94)
    assert s_high[14] == pytest.approx(0.675 * (0.94 ** 14))


@pytest.mark.parametrize("mode", ["legacy_ttw", "e0_full_chain_research"])
def test_bev_and_phev_follow_grid_trajectory_while_fuel_powertrains_stay_invariant(mode: str):
    bev_c, _ = compute_annual_use_phase_with_contract(_base_snapshot("BEV", "constant", mode=mode))
    bev_r, _ = compute_annual_use_phase_with_contract(
        _base_snapshot("BEV", "switch_to_renewables", mode=mode)
    )
    bev_h, _ = compute_annual_use_phase_with_contract(
        _base_snapshot("BEV", "high_ambition", mode=mode)
    )

    assert bev_r[0] == pytest.approx(bev_c[0])
    assert bev_r[1] == pytest.approx(bev_c[1] * 0.97)
    assert bev_h[1] == pytest.approx(bev_c[1] * 0.94)
    assert sum(bev_h) < sum(bev_r) < sum(bev_c)

    phev_c, _ = compute_annual_use_phase_with_contract(
        _base_snapshot("PHEV", "constant", mode=mode)
    )
    phev_r, _ = compute_annual_use_phase_with_contract(
        _base_snapshot("PHEV", "switch_to_renewables", mode=mode)
    )
    phev_h, _ = compute_annual_use_phase_with_contract(
        _base_snapshot("PHEV", "high_ambition", mode=mode)
    )

    # Year 0 equals constant; the fuel fraction reduces the subsequent decline.
    assert phev_r[0] == pytest.approx(phev_c[0])
    assert phev_h[1] < phev_r[1] < phev_c[1]
    assert (phev_r[1] / phev_c[1]) > 0.97

    for pt in ("ICE_PETROL", "ICE_DIESEL", "CNG", "HEV", "FCEV"):
        if pt in {"ICE_DIESEL", "CNG", "FCEV"} and mode == "e0_full_chain_research":
            continue
        c_ann, _ = compute_annual_use_phase_with_contract(_base_snapshot(pt, "constant", mode=mode))
        r_ann, _ = compute_annual_use_phase_with_contract(
            _base_snapshot(pt, "switch_to_renewables", mode=mode)
        )
        h_ann, _ = compute_annual_use_phase_with_contract(
            _base_snapshot(pt, "high_ambition", mode=mode)
        )
        assert r_ann == pytest.approx(c_ann)
        assert h_ann == pytest.approx(c_ann)


def test_illustrative_grid_trajectory_limitation_and_publication_ineligible():
    snap = _base_snapshot("BEV", "high_ambition")
    snap["disclosure_scope"] = "internal_educational"
    snap["limitations_context"] = {}
    is_research, classification, codes, lims = scenario_limitations_with_codes(snap)
    assert is_research is True
    assert classification == "internal_research_scenario"
    assert "ILLUSTRATIVE_GRID_TRAJECTORY" in codes
    assert any(
        "High ambition (-6%/yr)" in msg and "not a verified national grid forecast" in msg
        for msg in lims
    )

    suit = build_scientific_suitability(snap)
    assert suit["publication_eligible"] is False


def test_grid_trajectory_gating_respects_powertrain_and_validation_mode():
    class _FakeResult:
        def __init__(self, row=None, scalar=None):
            self._row = row
            self._scalar = scalar

        def mappings(self):
            return self

        def first(self):
            return self._row

        def all(self):
            return []

        def scalar_one_or_none(self):
            return self._scalar

        def scalar_one(self):
            return self._scalar

    class _FakeDb:
        def __init__(self, powertrain: str):
            self.powertrain = powertrain
            self.dv_id = uuid4()

        def execute(self, stmt, params=None):
            sql = str(stmt)
            if "FROM mobius.vehicle_variant v" in sql:
                return _FakeResult(
                    row={
                        "id": uuid4(),
                        "dataset_version_id": self.dv_id,
                        "label": "synthetic-test",
                        "status": "published",
                        "is_synthetic": True,
                        "research_reference_only": False,
                        "subcategory_code": "CAR_COMPACT_SUV",
                        "powertrain_code": self.powertrain,
                        "make": "Test",
                        "model": "Model",
                        "variant": "V1",
                        "sub_type": None,
                        "use_profile": "private_mixed",
                        "kerb_weight_kg": 1500.0,
                        "model_ref": "synthetic-seven-stage-v1",
                        "model_content_sha256": "a" * 64,
                        "boundary": "cradle_to_grave",
                        "characterisation": "IPCC-AR6-GWP100",
                        "engine": "numpy-fallback",
                        "engine_version": "synthetic-matrix-v1",
                        "model_synthetic": True,
                    }
                )
            if "FROM mobius.vehicle_composition c" in sql:
                return _FakeResult(scalar=False)
            if "boundary_violations" in sql:
                return _FakeResult(scalar=None)
            if "required_parameters" in sql:
                # Fails right after the grid_scenario check if allowed through
                return _FakeResult(scalar=None)
            return _FakeResult()

    for mode in ("RESEARCH", "PUBLICATION"):
        sc = Scenario(
            dataset_version="synthetic-test",
            validation_mode=mode,
            lifetime_km=150000,
            years=15,
            grid_scenario="switch_to_renewables",
            blend="E0",
            full_chain=False,
            occupancy=1,
            battery_replacement=0,
            cell_country="IN",
        )
        with pytest.raises(
            MobiusError, match="Evidence-backed annual grid trajectory is unavailable"
        ):
            resolve_snapshot(_FakeDb("BEV"), uuid4(), sc, SyntheticMatrixAdapter())

        # Non-grid-dependent powertrain is NOT blocked by grid_scenario in RESEARCH/PUBLICATION
        with pytest.raises(MobiusError, match="Category parameter profile is missing"):
            resolve_snapshot(_FakeDb("ICE_PETROL"), uuid4(), sc, SyntheticMatrixAdapter())


@pytest.mark.parametrize("grid", ["constant", "switch_to_renewables", "high_ambition"])
def test_full_chain_bev_and_phev_component_totals_reconcile_to_use_phase_total(grid: str):
    bev_ann, bev_detail = compute_annual_use_phase_with_contract(
        _base_snapshot("BEV", grid, mode="e0_full_chain_research")
    )
    assert bev_detail is not None
    bev_component_sum = (
        bev_detail["stack_co2_total_kg"]
        + bev_detail["stack_non_co2_total_kg_co2e"]
        + bev_detail["upstream_coal_supply_total_kg_co2e"]
    )
    assert bev_component_sum == pytest.approx(sum(bev_ann), rel=1e-9, abs=1e-9)
    assert bev_detail["use_phase_total_kg_co2e"] == pytest.approx(sum(bev_ann), rel=1e-9, abs=1e-9)

    phev_ann, phev_detail = compute_annual_use_phase_with_contract(
        _base_snapshot("PHEV", grid, mode="e0_full_chain_research")
    )
    assert phev_detail is not None
    phev_component_sum = (
        phev_detail["stack_co2_total_kg"]
        + phev_detail["stack_non_co2_total_kg_co2e"]
        + phev_detail["upstream_coal_supply_total_kg_co2e"]
        + phev_detail["use_phase_gasoline_ttw_kg_co2e"]
        + phev_detail["use_phase_gasoline_wtt_billed_kg_co2e"]
    )
    assert phev_component_sum == pytest.approx(sum(phev_ann), rel=1e-9, abs=1e-9)
    assert phev_detail["use_phase_total_kg_co2e"] == pytest.approx(
        sum(phev_ann), rel=1e-9, abs=1e-9
    )


def test_pinned_grid_trajectory_rate_is_honored_for_deterministic_replay():
    snap = _base_snapshot("BEV", "switch_to_renewables", mode="legacy_ttw")
    snap["grid_trajectory"] = {
        "version": "grid-trajectory-v1",
        "grid_scenario": "switch_to_renewables",
        "annual_decline_rate": 0.045,
        "illustrative": True,
        "applies_to_powertrain": True,
    }
    ann, _ = compute_annual_use_phase_with_contract(snap)
    assert ann[1] == pytest.approx(ann[0] * (1.0 - 0.045), rel=1e-9)


@pytest.mark.parametrize("powertrain", ["BEV", "PHEV"])
@pytest.mark.parametrize("mode", ["legacy_ttw", "e0_full_chain_research"])
def test_historical_snapshot_without_grid_scenario_matches_constant(powertrain, mode):
    snap = _base_snapshot(powertrain, "constant", mode=mode)
    expected = compute_annual_use_phase_with_contract(snap)
    del snap["scenario"]["grid_scenario"]
    assert compute_annual_use_phase_with_contract(snap) == expected


@pytest.mark.parametrize("rate", [float("nan"), float("inf"), -0.01, 1.0, True, "0.03"])
def test_invalid_pinned_grid_rate_rejected(rate):
    snap = _base_snapshot("BEV", "switch_to_renewables")
    snap["grid_trajectory"] = {
        "version": "grid-trajectory-v1",
        "grid_scenario": "switch_to_renewables",
        "annual_decline_rate": rate,
    }
    with pytest.raises(ValueError, match="decline rate"):
        compute_annual_use_phase_with_contract(snap)


def test_unknown_pinned_grid_version_rejected():
    snap = _base_snapshot("BEV", "constant")
    snap["grid_trajectory"] = {
        "version": "unknown",
        "grid_scenario": "constant",
        "annual_decline_rate": 0,
    }
    with pytest.raises(ValueError, match="version"):
        compute_annual_use_phase_with_contract(snap)
