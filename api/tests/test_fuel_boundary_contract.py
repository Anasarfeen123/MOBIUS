"""Focused tests for versioned fuel-cycle boundary harmonization (Phase A)."""

from __future__ import annotations

from math import isclose

import pytest

from app.calc.fuel_boundary import (
    FUEL_BOUNDARY_CONTRACT_VERSION,
    build_comparative_boundary_audit,
    compute_annual_use_phase_with_contract,
    ev_full_chain_gen_breakdown,
    gasoline_wtt_kg_per_l,
    resolve_fuel_boundary_contract,
)
from app.calc.use_phase import tailpipe_factor_kg_per_l, use_phase_ev, use_phase_ice
from app.engine_adapter import annual_use_phase
from app.errors import MobiusError
from app.execution import scenario_limitations_with_codes
from app.schemas import Scenario


def _indexed_params() -> dict[str, dict[str, object]]:
    codes = {
        "grid_ef": 0.675,
        "eta_batt": 8.055555555555555,
        "eta_chg": 0.87,
        "lambda_td": 0.1763,
        "fe_test": 17.857143,
        "k_rw": 1.0 / 1.2,
        "ef_fuel": 69.3,
        "ncv": 44.3,
        "density": 0.7475,
        "coal_mining_ch4_per_mwh": 38.6,
        "coal_transport_per_mwh": 14.0,
        "grid_coal_share": 0.6964,
        "grid_ch4_per_kwh": 1.15,
        "grid_n2o_per_kwh": 16.72,
        "gasoline_wtt_g_co2e_per_mj": 17.3,
        "e20_ethanol_share": 0.2,
        "e20_fe_penalty_e20_tuned": 0.015,
        "ethanol_wtt_g_co2e_per_mj": 28.0,
        "ethanol_lhv_mj_per_l": 21.1,
        "ethanol_density_kg_per_l": 0.789,
        "ethanol_iluc_kg_co2e_per_l": 0.0,
    }
    return {
        code: {
            "code": code,
            "base_value": val,
            "source_id": "00000000-0000-0000-0000-000000000001",
            "may_store_values": True,
            "may_transform_values": True,
        }
        for code, val in codes.items()
    }


def _ice_product_system(factory_fill_tj: float = 0.0013113242999999997) -> dict[str, object]:
    return {
        "processes": [
            {
                "code": "nexon-petrol-vehicle",
                "stage": None,
                "inputs": [
                    {
                        "flow": "abdul-manan-india-gasoline-wtt",
                        "provider": "abdul-manan-india-gasoline-wtt",
                        "amount": factory_fill_tj,
                        "unit": "TJ",
                    }
                ],
            }
        ]
    }


def test_abdul_manan_gasoline_wtt_formula_and_zero_and_invalid() -> None:
    kg_per_l = gasoline_wtt_kg_per_l(17.3, 44.3, 0.7475)
    assert isclose(kg_per_l, 0.572876525, rel_tol=0.0, abs_tol=1e-12)
    assert gasoline_wtt_kg_per_l(0.0, 44.3, 0.7475) == 0.0
    for bad in (-0.1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            gasoline_wtt_kg_per_l(bad, 44.3, 0.7475)


def test_e0_full_chain_ice_deducts_factory_fill_without_double_count() -> None:
    indexed = _indexed_params()
    eff = {k: float(v["base_value"]) for k, v in indexed.items()}
    scenario = {
        "dataset_version": "closure-v3",
        "lifetime_km": 150000.0,
        "years": 15,
        "grid_scenario": "constant",
        "blend": "E0",
        "full_chain": True,
        "occupancy": 1.0,
        "battery_replacement": 0,
        "cell_country": "IN",
    }
    mode, _, contract = resolve_fuel_boundary_contract(
        powertrain_code="ICE_PETROL",
        scenario=scenario,
        indexed_parameters=indexed,
        effective_parameters=eff,
        product_system=_ice_product_system(),
        synthetic=False,
        allow_internal_research=True,
    )
    assert mode == "e0_full_chain_research"
    assert contract["contract_version"] == FUEL_BOUNDARY_CONTRACT_VERSION
    assert contract["is_ar6_harmonized"] is False
    assert contract["gwp_basis"] == "MIXED_GWP_RESEARCH_DRAFT"
    assert isclose(contract["factory_fill_litres"], 39.6, rel_tol=0.0, abs_tol=1e-9)

    snapshot = {
        "variant": {"powertrain_code": "ICE_PETROL"},
        "scenario": scenario,
        "parameters": eff,
        "fuel_boundary_contract": contract,
        "disclosure_scope": "internal_educational",
        "characterisation": "RESEARCH-SCENARIO-MIXED-GWP100",
        "characterisation_set": {"name": "RESEARCH-SCENARIO-MIXED-GWP100", "research_only": True},
        "specifications": {},
        "process_inputs": [],
    }
    annual, detail = compute_annual_use_phase_with_contract(snapshot)
    assert len(annual) == 15
    assert detail is not None

    # Compare lifetime gross WTT vs (materials factory fill + use billed WTT)
    tp = tailpipe_factor_kg_per_l(69.3, 44.3, 0.7475, 1.0)
    gross_use_ttw = use_phase_ice(150000.0, 17.857143, tp, k_rw=1.0 / 1.2, ef_wtt_kg_per_l=0.0)
    gross_use_wtw = use_phase_ice(
        150000.0, 17.857143, tp, k_rw=1.0 / 1.2, ef_wtt_kg_per_l=0.572876525
    )
    materials_ff_wtt = contract["factory_fill_wtt_kg_co2e_in_materials"]
    assert isclose(gross_use_wtw - gross_use_ttw, 5774.59528538, rel_tol=1e-7)
    assert isclose(
        sum(annual) + materials_ff_wtt,
        gross_use_wtw,
        rel_tol=1e-9,
    )
    assert annual[0] < annual[1]  # Year 1 deducts 39.6 L factory fill
    _, _, codes, _ = scenario_limitations_with_codes(snapshot)
    assert "FUEL_CYCLE_BOUNDARY_ASYMMETRY" not in codes
    assert "MIXED_GWP_CHARACTERISATION" in codes
    assert "FULL_CHAIN_RESEARCH_SCENARIO" in codes


def test_ev_full_chain_electricity_boundary_avoids_double_td() -> None:
    indexed = _indexed_params()
    eff = {k: float(v["base_value"]) for k, v in indexed.items()}
    ev_break = ev_full_chain_gen_breakdown(eff)
    expected_non_co2 = 1.15 * 29.8 / 1000.0 + 16.72 * 273.0 / 1_000_000.0
    expected_upstream_coal = ((38.6 + 14.0) / 1000.0) * 0.6964
    expected_gen = 0.675 + expected_non_co2 + expected_upstream_coal
    assert isclose(ev_break["total_gen_kg_co2e_per_kwh_gen"], expected_gen, rel_tol=1e-12)

    scenario = {
        "dataset_version": "closure-v3",
        "lifetime_km": 150000.0,
        "years": 15,
        "grid_scenario": "constant",
        "blend": "E0",
        "full_chain": True,
        "occupancy": 1.0,
        "battery_replacement": 0,
        "cell_country": "IN",
    }
    mode, _, contract = resolve_fuel_boundary_contract(
        powertrain_code="BEV",
        scenario=scenario,
        indexed_parameters=indexed,
        effective_parameters=eff,
        synthetic=False,
        allow_internal_research=True,
    )
    assert mode == "e0_full_chain_research"
    assert contract["td_losses_applied_once"] is True
    assert contract["battery_vs_wall_distinguished"] is True

    annual, detail = compute_annual_use_phase_with_contract(
        {
            "variant": {"powertrain_code": "BEV"},
            "scenario": scenario,
            "parameters": eff,
            "fuel_boundary_contract": contract,
        }
    )
    assert detail is not None
    expected_ev_total = use_phase_ev(
        [150000.0], [expected_gen], eff["eta_batt"], eff["eta_chg"], eff["lambda_td"]
    )
    assert isclose(sum(annual), expected_ev_total, rel_tol=1e-9)
    # Wall electricity > Battery electricity; Busbar gen > Wall electricity
    assert detail["busbar_generation_kwh"] > detail["wall_side_kwh"] > detail["battery_side_kwh"]


def test_e20_volume_vs_energy_share_biogenic_and_iluc_configurable() -> None:
    indexed = _indexed_params()
    eff = {k: float(v["base_value"]) for k, v in indexed.items()}
    base_scen = {
        "dataset_version": "closure-v3",
        "lifetime_km": 150000.0,
        "years": 15,
        "grid_scenario": "constant",
        "blend": "E20",
        "full_chain": True,
        "fuel_boundary_mode": "e20_full_chain_research",
        "occupancy": 1.0,
        "battery_replacement": 0,
        "cell_country": "IN",
    }
    mode0, _, c0 = resolve_fuel_boundary_contract(
        powertrain_code="ICE_PETROL",
        scenario=base_scen,
        indexed_parameters=indexed,
        effective_parameters=eff,
        product_system=_ice_product_system(),
        synthetic=False,
        allow_internal_research=True,
    )
    assert mode0 == "e20_full_chain_research"
    # 20% volume ethanol != 20% energy ethanol (~13.74% energy)
    assert isclose(c0["ethanol_vol_share"], 0.20)
    assert 0.13 < c0["ethanol_energy_share"] < 0.145
    assert c0["ethanol_iluc_excluded"] is True
    assert c0["is_production_certified"] is False
    assert c0["is_ar6_harmonized"] is False

    annual0, detail0 = compute_annual_use_phase_with_contract(
        {
            "variant": {"powertrain_code": "ICE_PETROL"},
            "scenario": base_scen,
            "parameters": eff,
            "fuel_boundary_contract": c0,
        }
    )
    assert detail0 is not None
    assert detail0["disclosed_biogenic_tailpipe_kg_co2"] > 0
    assert detail0["use_phase_ethanol_iluc_kg_co2e"] == 0.0

    # With non-zero ILUC stress factor
    scen_iluc = {**base_scen, "iluc_kg_co2e_per_l_ethanol": 0.40}
    _, _, c_iluc = resolve_fuel_boundary_contract(
        powertrain_code="ICE_PETROL",
        scenario=scen_iluc,
        indexed_parameters=indexed,
        effective_parameters=eff,
        product_system=_ice_product_system(),
        synthetic=False,
        allow_internal_research=True,
    )
    annual_iluc, detail_iluc = compute_annual_use_phase_with_contract(
        {
            "variant": {"powertrain_code": "ICE_PETROL"},
            "scenario": scen_iluc,
            "parameters": eff,
            "fuel_boundary_contract": c_iluc,
        }
    )
    assert detail_iluc is not None
    assert isclose(
        sum(annual_iluc) - sum(annual0),
        detail_iluc["lifetime_fuel_litres"] * 0.20 * 0.40,
        rel_tol=1e-9,
    )


def test_refuses_petrol_wtt_alone_and_preserves_legacy_rerun() -> None:
    indexed = _indexed_params()
    # Refuse claiming full-chain when EV upstream parameters are absent (petrol WTT alone)
    del indexed["grid_coal_share"]
    eff = {k: float(v["base_value"]) for k, v in indexed.items()}
    with pytest.raises(MobiusError) as exc:
        resolve_fuel_boundary_contract(
            powertrain_code="ICE_PETROL",
            scenario={"blend": "E0", "full_chain": True},
            indexed_parameters=indexed,
            effective_parameters=eff,
            synthetic=False,
            allow_internal_research=True,
        )
    assert exc.value.code == "BOUNDARY_MISMATCH"

    # Historical snapshot without fuel_boundary_contract reproduces legacy TTW identically
    legacy_snapshot = {
        "variant": {"powertrain_code": "ICE_PETROL"},
        "scenario": {"years": 15, "lifetime_km": 150000.0, "blend": "E0", "full_chain": False},
        "parameters": {
            "fe_test": 17.857143,
            "k_rw": 1.0 / 1.2,
            "ef_fuel": 69.3,
            "ncv": 44.3,
            "density": 0.7475,
        },
    }
    legacy_annual = annual_use_phase(legacy_snapshot)
    tp = tailpipe_factor_kg_per_l(69.3, 44.3, 0.7475, 1.0)
    expected_legacy = use_phase_ice(150000.0, 17.857143, tp, k_rw=1.0 / 1.2)
    assert isclose(sum(legacy_annual), expected_legacy, rel_tol=1e-12)

    # Scenario schema rejects inconsistent mode vs full_chain
    s = Scenario(
        dataset_version="closure-v3",
        lifetime_km=150000,
        years=15,
        grid_scenario="constant",
        blend="E0",
        full_chain=False,
        occupancy=1,
        battery_replacement=0,
        cell_country="IN",
    )
    assert s.fuel_boundary_mode is None

    # Comparative matrix covers all modes cleanly
    matrix = build_comparative_boundary_audit()
    assert len(matrix) >= 10
    assert any(row["component"] == "ice_gasoline_wtt_crude_and_refining" for row in matrix)


def test_diesel_full_chain_wtw_with_factory_fill_deduction_and_cng_fcev_lpg_refusals() -> None:
    indexed = _indexed_params()
    indexed["research-canonical-diesel-wtt-co2e"] = {
        "code": "research-canonical-diesel-wtt-co2e",
        "base_value": 16400.0,
        "low_value": 16400.0,
        "high_value": 16400.0,
        "unit_symbol": "kg CO2e/TJ",
        "source_id": "src-diesel-wtt",
        "may_store_values": True,
        "may_transform_values": True,
    }
    indexed["ncv"] = {**indexed["ncv"], "base_value": 43.0}
    indexed["density"] = {**indexed["density"], "base_value": 0.8275}
    indexed["ef_fuel"] = {**indexed["ef_fuel"], "base_value": 74.1}
    eff = {k: float(v["base_value"]) for k, v in indexed.items()}

    mode, consumed, contract = resolve_fuel_boundary_contract(
        powertrain_code="ICE_DIESEL",
        scenario={"blend": "E0", "full_chain": True},
        indexed_parameters=indexed,
        effective_parameters=eff,
        synthetic=False,
        allow_internal_research=True,
        process_inputs=[{"flow_code": "abdul-manan-india-diesel-wtt", "amount": 0.001}],
    )
    assert mode == "e0_full_chain_research"
    assert "research-canonical-diesel-wtt-co2e" in consumed
    assert contract["diesel_wtt_kg_co2e_per_l"] == pytest.approx(0.0164 * 43.0 * 0.8275, rel=1e-9)
    assert contract["factory_fill_litres"] > 0

    snap = {
        "variant": {"powertrain_code": "ICE_DIESEL"},
        "scenario": {
            "years": 15,
            "lifetime_km": 150000.0,
            "grid_scenario": "constant",
            "blend": "E0",
            "full_chain": True,
        },
        "parameters": {**eff, "fe_test": 18.0, "k_rw": 0.85},
        "fuel_boundary_contract": contract,
    }
    annual, detail = compute_annual_use_phase_with_contract(snap)
    assert detail is not None
    assert detail["factory_fill_deducted_from_use_litres"] == pytest.approx(
        contract["factory_fill_litres"], rel=1e-9
    )
    assert sum(annual) == pytest.approx(detail["use_phase_total_kg_co2e"], rel=1e-9)
    assert sum(annual) == pytest.approx(
        detail["use_phase_diesel_ttw_kg_co2e"] + detail["use_phase_diesel_wtt_billed_kg_co2e"]
    )
    assert contract["petrol_wtt_basis"] is None
    assert "hpcl" in contract["fuel_wtt_basis"]

    # CNG, FCEV, LPG must expose precise missing dependencies instead of using gasoline WTT
    for pt, expected_frag in [
        ("CNG", "methane leakage"),
        ("FCEV", "h2_wtt_kg_co2e_per_kg"),
        ("LPG", "LPG"),
    ]:
        with pytest.raises(MobiusError) as exc:
            resolve_fuel_boundary_contract(
                powertrain_code=pt,
                scenario={"blend": "E0", "full_chain": True},
                indexed_parameters=indexed,
                effective_parameters=eff,
                synthetic=False,
                allow_internal_research=True,
            )
        assert exc.value.code == "SOURCE_REQUIRED"
        assert expected_frag in exc.value.message
