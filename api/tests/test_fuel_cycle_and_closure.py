"""Focused regression tests for Track 3 final scientific closure & fuel-cycle fixes."""

from __future__ import annotations

import importlib.util
import sys
from math import isclose
from pathlib import Path

import pytest

from app.calc.fuel_boundary import (
    ETHANOL_PATHWAYS,
    compute_annual_use_phase_with_contract,
    ev_full_chain_gen_breakdown,
    load_ar6_gwp_factors,
    resolve_fuel_boundary_contract,
)
from app.engine_adapter import ProductionNumpyAdapter
from app.execution import scenario_limitations_with_codes
from app.production_model import (
    CHARACTERISATION_FILE,
    RESEARCH_METHOD_NAME,
    load_characterisation,
    load_research_characterisation,
    model_content_hash,
)
from app.provenance.snapshot import snapshot_hash
from app.schemas import Scenario

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"


def _load_script_module(name: str, filename: str):
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


bcv2 = _load_script_module("build_nexon_cutoff_v2", "build_nexon_cutoff_v2.py")
rnr = _load_script_module("run_nexon_research_scenario", "run_nexon_research_scenario.py")


def _full_chain_params(grid_coal_share: float = 0.6549290445079251) -> dict[str, dict[str, object]]:
    codes = {
        "grid_ef": 0.675,
        "eta_batt": 362.5 / 45.0,
        "eta_chg": 0.87,
        "lambda_td": 0.1763,
        "fe_test": 17.857143,
        "k_rw": 1.0 / 1.2,
        "ef_fuel": 69.3,
        "ncv": 44.3,
        "density": 0.7475,
        "coal_mining_ch4_per_mwh": 38.6,
        "coal_transport_per_mwh": 14.0,
        "grid_coal_share": grid_coal_share,
        "grid_ch4_per_kwh": 1.15,
        "grid_n2o_per_kwh": 16.72,
        "gasoline_wtt_g_co2e_per_mj": 17.3,
        "e20_ethanol_share": 0.2,
        "e20_fe_penalty_e20_tuned": 0.015,
        "e20_fe_penalty_e10_tuned": 0.065,
        "ethanol_wtt_g_co2e_per_mj": 28.0,
        "ethanol_lhv_mj_per_l": 21.1,
        "ethanol_density_kg_per_l": 0.789,
        "ethanol_iluc_kg_co2e_per_l": 0.0,
    }
    return {
        c: {
            "code": c,
            "base_value": v,
            "source_id": "00000000-0000-0000-0000-000000000001",
            "may_store_values": True,
            "may_transform_values": True,
        }
        for c, v in codes.items()
    }


def _dummy_snapshots() -> tuple[ProductionNumpyAdapter, dict, dict, dict, dict]:
    res_sets = load_research_characterisation()
    char_set = res_sets[RESEARCH_METHOD_NAME]
    adapter = ProductionNumpyAdapter(research_factor_sets=res_sets)
    base_q = {
        "source_type": "team",
        "verification": "verified",
        "origin": "india",
        "transformation": "none",
        "estimation_basis": "measured",
        "publication_status": "draft",
    }
    indexed = _full_chain_params()
    eff = {k: float(v["base_value"]) for k, v in indexed.items()}
    ev_ps = {
        "root": "nexon-ev-vehicle",
        "processes": [
            {
                "code": "nexon-ev-vehicle",
                "name": "EV Test",
                "stage": None,
                "gas_basis": "co2e",
                "gwp_set": RESEARCH_METHOD_NAME,
                "source": {"citation_key": "test", "locator": "p.1"},
                "quality": base_q,
                "reference": {"flow": "nexon-ev-vehicle", "amount": 1.0, "unit": "item"},
                "inputs": [
                    {
                        "flow": "aluminium-primary-india",
                        "amount": 0.0767118679245,
                        "unit": "t",
                        "provider": "aluminium-primary-india",
                        "cutoff": False,
                    },
                    {
                        "flow": "aluminium-secondary-india",
                        "amount": 0.0,
                        "unit": "t",
                        "provider": "aluminium-secondary-india",
                        "cutoff": False,
                    },
                ],
                "elementary": [],
            },
            {
                "code": "aluminium-primary-india",
                "name": "Primary Al",
                "stage": "materials",
                "gas_basis": "co2e",
                "gwp_set": "as reported by NITI (tCO2e)",
                "source": {"citation_key": "test", "locator": "p.1"},
                "quality": base_q,
                "reference": {"flow": "aluminium-primary-india", "amount": 1.0, "unit": "t"},
                "inputs": [],
                "elementary": [
                    {"flow": "ghg_co2e_air", "direction": "output", "amount": 20500.0, "unit": "kg"}
                ],
            },
            {
                "code": "aluminium-secondary-india",
                "name": "Secondary Al",
                "stage": "materials",
                "gas_basis": "co2e",
                "gwp_set": "as reported by NITI (tCO2e)",
                "source": {"citation_key": "test", "locator": "p.1"},
                "quality": base_q,
                "reference": {"flow": "aluminium-secondary-india", "amount": 1.0, "unit": "t"},
                "inputs": [],
                "elementary": [
                    {"flow": "ghg_co2e_air", "direction": "output", "amount": 500.0, "unit": "kg"}
                ],
            },
        ],
    }
    ice_ps = {
        "root": "nexon-petrol-vehicle",
        "processes": [
            {
                "code": "nexon-petrol-vehicle",
                "name": "ICE Test",
                "stage": None,
                "gas_basis": "co2e",
                "gwp_set": RESEARCH_METHOD_NAME,
                "source": {"citation_key": "test", "locator": "p.1"},
                "quality": base_q,
                "reference": {"flow": "nexon-petrol-vehicle", "amount": 1.0, "unit": "item"},
                "inputs": [
                    {
                        "flow": "abdul-manan-india-gasoline-wtt",
                        "amount": 0.0013113242999999997,
                        "unit": "TJ",
                        "provider": "abdul-manan-india-gasoline-wtt",
                        "cutoff": False,
                    },
                    {
                        "flow": "aluminium-primary-india",
                        "amount": 0.07016994000006,
                        "unit": "t",
                        "provider": "aluminium-primary-india",
                        "cutoff": False,
                    },
                    {
                        "flow": "aluminium-secondary-india",
                        "amount": 0.0,
                        "unit": "t",
                        "provider": "aluminium-secondary-india",
                        "cutoff": False,
                    },
                ],
                "elementary": [],
            },
            {
                "code": "abdul-manan-india-gasoline-wtt",
                "name": "Gasoline WTT",
                "stage": "materials",
                "gas_basis": "co2e",
                "gwp_set": "study-reported-GWP100-method-unconfirmed",
                "source": {"citation_key": "test", "locator": "p.1"},
                "quality": base_q,
                "reference": {
                    "flow": "abdul-manan-india-gasoline-wtt",
                    "amount": 1.0,
                    "unit": "TJ",
                },
                "inputs": [],
                "elementary": [
                    {"flow": "ghg_co2e_air", "direction": "output", "amount": 17300.0, "unit": "kg"}
                ],
            },
            ev_ps["processes"][1],
            ev_ps["processes"][2],
        ],
    }
    ev_hash = model_content_hash(ev_ps)
    ev_ps["model_content_sha256"] = ev_hash
    ice_hash = model_content_hash(ice_ps)
    ice_ps["model_content_sha256"] = ice_hash
    char_hash = snapshot_hash(char_set)
    common = {
        "dataset_version_id": "00000000-0000-0000-0000-000000000002",
        "dataset_version": "nexon-research-scenario-20261210-cutoff-v2",
        "disclosure_scope": "internal_educational",
        "synthetic": False,
        "quality": base_q,
        "quality_by_stage": {"use": base_q, "materials": base_q},
        "source_refs": {},
        "versions": {"engine": adapter.version},
        "characterisation": RESEARCH_METHOD_NAME,
        "characterisation_sha256": char_hash,
        "characterisation_set": char_set,
        "scenario": {
            "lifetime_km": 150000.0,
            "years": 15,
            "grid_scenario": "constant",
            "blend": "E0",
            "full_chain": False,
            "user_assumptions": [],
        },
        "parameters": {**eff, "cast_al_recycled_share": 0.0},
    }
    ev_snap = {
        **common,
        "variant": {"powertrain_code": "BEV"},
        "product_system": ev_ps,
        "model_content_sha256": ev_hash,
        "material_composition_summary": {
            "wrought_aluminium_kg": 38.35593396225,
            "cast_aluminium_kg": 76.7118679245,
        },
    }
    ice_snap = {
        **common,
        "variant": {"powertrain_code": "ICE_PETROL"},
        "product_system": ice_ps,
        "model_content_sha256": ice_hash,
        "material_composition_summary": {
            "wrought_aluminium_kg": 58.47495000005,
            "cast_aluminium_kg": 70.16994000006,
        },
    }
    ev_c = adapter.calculate(ev_snap)
    ice_c = adapter.calculate(ice_snap)
    ev_res = {
        "total_kg_co2e": ev_c.engine_result.total_kg_co2e,
        "stages": [{"stage": k, "kg_co2e": v} for k, v in ev_c.engine_result.stages.items()],
    }
    ice_res = {
        "total_kg_co2e": ice_c.engine_result.total_kg_co2e,
        "stages": [{"stage": k, "kg_co2e": v} for k, v in ice_c.engine_result.stages.items()],
    }
    return adapter, ev_snap, ice_snap, ev_res, ice_res


def test_ar6_editions_in_toml_and_fuel_boundary_switching() -> None:
    all_methods = load_characterisation(CHARACTERISATION_FILE, include_research=True)
    # Historical methods preserved immutably; proposed/research remain non-approved
    assert load_characterisation(CHARACTERISATION_FILE, include_research=False) == {}
    m2021 = all_methods["IPCC-AR6-GWP100-2021"]
    m2025 = all_methods["IPCC-AR6-GWP100-ERRATA-2025"]
    assert m2021["status"] == "proposed"
    assert m2025["status"] == "proposed"
    assert m2021["factors"]["ch4_fossil_air"]["value"] == pytest.approx(29.8)
    assert m2021["factors"]["ch4_nonfossil_air"]["value"] == pytest.approx(27.0)
    assert m2021["factors"]["ch4_generic_air"]["value"] == pytest.approx(27.9)
    assert m2021["factors"]["n2o_air"]["value"] == pytest.approx(273.0)
    assert m2025["factors"]["ch4_fossil_air"]["value"] == pytest.approx(28.1)
    assert m2025["factors"]["ch4_nonfossil_air"]["value"] == pytest.approx(25.3)
    assert m2025["factors"]["ch4_generic_air"]["value"] == pytest.approx(26.2)
    assert m2025["factors"]["n2o_air"]["value"] == pytest.approx(267.0)
    # Errata 2025 does NOT blindly accept unadjusted EF 3.1 aggregate EPDs
    assert "EF 3.1 (IPCC 2021 / AR6)" not in m2025["accepts_co2e_gwp_sets"]

    ch4_21, n2o_21, ed21 = load_ar6_gwp_factors("2021")
    ch4_25, n2o_25, ed25 = load_ar6_gwp_factors("errata_2025")
    assert (ch4_21, n2o_21, ed21) == (29.8, 273.0, "2021")
    assert (ch4_25, n2o_25, ed25) == (28.1, 267.0, "errata_2025")

    eff = {k: float(v["base_value"]) for k, v in _full_chain_params().items()}
    b21 = ev_full_chain_gen_breakdown(eff, ar6_edition="2021")
    b25 = ev_full_chain_gen_breakdown(eff, ar6_edition="errata_2025")
    assert b21["ch4_gwp100_used"] == pytest.approx(29.8)
    assert b25["ch4_gwp100_used"] == pytest.approx(28.1)
    assert b21["total_gen_kg_co2e_per_kwh_gen"] > b25["total_gen_kg_co2e_per_kwh_gen"]


def test_grid_ch4_boundary_overlap_disclosure_and_no_fabricated_stack_ch4() -> None:
    indexed = _full_chain_params()
    eff = {k: float(v["base_value"]) for k, v in indexed.items()}
    b_full = ev_full_chain_gen_breakdown(eff, grid_ch4_boundary_mode="full_overlap_disclosed")
    b_excl = ev_full_chain_gen_breakdown(eff, grid_ch4_boundary_mode="exclude_unverified_grid_ch4")
    assert b_full["grid_ch4_coal_mining_overlap_unresolved"] is True
    assert b_full["grid_ch4_excluded_due_to_overlap"] is False
    assert b_full["provisional_grid_ch4_overlap_kg_per_kwh_gen"] == pytest.approx(
        1.15 * 29.8 / 1000.0
    )
    assert b_excl["grid_ch4_excluded_due_to_overlap"] is True
    # Only N2O (16.72 * 273 / 1e6) remains in stack_non_co2; no fabricated stack-only CH4 added
    assert b_excl["stack_non_co2_kg_per_kwh_gen"] == pytest.approx(16.72 * 273.0 / 1_000_000.0)
    assert b_excl["upstream_coal_supply_kg_per_kwh_gen"] == pytest.approx(
        ((38.6 + 14.0) / 1000.0) * 0.6549290445079251
    )

    scen = {
        "dataset_version": "cutoff-v2",
        "lifetime_km": 150000.0,
        "years": 15,
        "grid_scenario": "constant",
        "blend": "E0",
        "full_chain": True,
    }
    _, _, contract = resolve_fuel_boundary_contract(
        powertrain_code="BEV",
        scenario=scen,
        indexed_parameters=indexed,
        effective_parameters=eff,
        synthetic=False,
        allow_internal_research=True,
    )
    snap = {
        "variant": {"powertrain_code": "BEV"},
        "scenario": {**scen, "user_assumptions": []},
        "parameters": eff,
        "fuel_boundary_contract": contract,
        "disclosure_scope": "internal_educational",
        "characterisation": RESEARCH_METHOD_NAME,
        "characterisation_set": {"method": RESEARCH_METHOD_NAME, "research_only": True},
        "specifications": {},
        "process_inputs": [],
    }
    _, _, codes, _ = scenario_limitations_with_codes(snap)
    assert "GRID_CH4_COAL_MINING_OVERLAP_UNRESOLVED" in codes


def test_teri_e20_benchmark_and_no_0_0838_hardcoding_and_e20_matrix() -> None:
    adapter, ev_snap, ice_snap, ev_res, ice_res = _dummy_snapshots()
    sec10 = rnr.compute_fuel_cycle_wtw_and_e20_section(adapter, ev_snap, ice_snap, ev_res, ice_res)

    # 1. TERI Table 3 (PDF p.57): 0.781 + 2.127 = 2.908, never 0.781 + 1.708 = 2.489
    teri = sec10["e20_teri_2026_literature_benchmark"]
    assert teri["teri_e20_wtt_kg_co2e_per_l"] == pytest.approx(0.781)
    assert teri["teri_e20_ttw_kg_co2e_per_l"] == pytest.approx(2.127)
    assert teri["teri_e20_wtw_kg_co2e_per_l"] == pytest.approx(2.908)
    assert "1.708" in teri["note_on_1_708"]

    # 2. EV intensity derived directly from ev_full_chain_gen_breakdown & single T&D/chg losses
    ev_drv = sec10["ev_electricity_boundary_derivation"]
    add_2021 = ev_drv["ar6_2021_full_overlap_disclosed"]["additional_wtw_kg_co2e_per_kwh_gen"]
    expected_add = (1.15 * 29.8 / 1000.0 + 16.72 * 273.0 / 1e6) + (
        52.6 / 1000.0
    ) * 0.6549290445079251
    assert add_2021 == pytest.approx(expected_add, rel=1e-12)
    assert not isclose(add_2021, 0.0838, abs_tol=1e-3)
    assert ev_drv["busbar_generation_kwh"] > ev_drv["wall_side_kwh"] > ev_drv["battery_side_kwh"]

    # Perturbing grid_coal_share updates dynamic calculation automatically
    ev_snap2 = {**ev_snap, "parameters": {**ev_snap["parameters"], "grid_coal_share": 0.50}}
    sec10_p = rnr.compute_fuel_cycle_wtw_and_e20_section(
        adapter, ev_snap2, ice_snap, ev_res, ice_res
    )
    add_p = sec10_p["ev_electricity_boundary_derivation"]["ar6_2021_full_overlap_disclosed"][
        "additional_wtw_kg_co2e_per_kwh_gen"
    ]
    assert add_p < add_2021

    # 3. E20 matrix includes the conditional 80% auto-sector cast-Al proxy.
    matrix = sec10["e20_2026_scenario_matrix"]
    assert len(matrix) == 12
    assert {r["cast_al_recycled_share"] for r in matrix} == {0.0, 0.5, 0.8, 1.0}
    assert not ETHANOL_PATHWAYS["sugarcane_molasses_agarwal_2025"][
        "is_representative_2026_india_mix"
    ]
    base_e0 = next(
        r
        for r in matrix
        if r["cast_al_recycled_share"] == 0.0 and r["penalty_case"] == "e0_reference_base"
    )
    sec100_e0 = next(
        r
        for r in matrix
        if r["cast_al_recycled_share"] == 1.0 and r["penalty_case"] == "e0_reference_base"
    )
    assert sec100_e0["ice_total_kg_co2e"] < base_e0["ice_total_kg_co2e"]
    assert (
        sec100_e0["ev_total_overlap_disclosed_kg_co2e"]
        < base_e0["ev_total_overlap_disclosed_kg_co2e"]
    )
    e20_15 = next(
        r
        for r in matrix
        if r["cast_al_recycled_share"] == 0.0 and r["penalty_case"] == "e20_calibrated_1_5pct"
    )
    e20_65 = next(
        r
        for r in matrix
        if r["cast_al_recycled_share"] == 0.0 and r["penalty_case"] == "e10_uncalibrated_6_5pct"
    )
    assert e20_15["effective_fe_km_per_l"] == pytest.approx(
        base_e0["effective_fe_km_per_l"] * (1.0 - 0.015)
    )
    assert e20_65["effective_fe_km_per_l"] == pytest.approx(
        base_e0["effective_fe_km_per_l"] * (1.0 - 0.065)
    )
    assert e20_65["ice_total_kg_co2e"] > e20_15["ice_total_kg_co2e"]
    assert e20_15["ice_biogenic_co2_disclosed_kg"] > 0.0


def test_e20_scenario_e10_penalty_contract_and_cast_al_wording() -> None:
    indexed = _full_chain_params()
    eff = {k: float(v["base_value"]) for k, v in indexed.items()}
    s_req = Scenario(
        dataset_version="cutoff-v2",
        lifetime_km=150000.0,
        years=15,
        grid_scenario="constant",
        blend="E20",
        full_chain=True,
        occupancy=1.0,
        battery_replacement=0,
        cell_country="IN",
        e20_fe_penalty_basis="e10_uncalibrated",
        ar6_edition="errata_2025",
        grid_ch4_boundary_mode="exclude_unverified_grid_ch4",
    )
    _, _, contract = resolve_fuel_boundary_contract(
        powertrain_code="ICE_PETROL",
        scenario=s_req.model_dump(mode="json", exclude_none=True),
        indexed_parameters=indexed,
        effective_parameters=eff,
        synthetic=False,
        allow_internal_research=True,
    )
    assert contract["e20_fe_penalty_e20_tuned"] == pytest.approx(0.065)
    assert contract["ar6_edition"] == "errata_2025"

    snap = {
        "variant": {"powertrain_code": "ICE_PETROL"},
        "scenario": {**s_req.model_dump(mode="json", exclude_none=True), "user_assumptions": []},
        "parameters": {**eff, "cast_al_recycled_share": 0.0},
        "fuel_boundary_contract": contract,
        "disclosure_scope": "internal_educational",
        "characterisation": RESEARCH_METHOD_NAME,
        "characterisation_set": {"method": RESEARCH_METHOD_NAME, "research_only": True},
        "specifications": {},
        "process_inputs": [],
    }
    _, detail = compute_annual_use_phase_with_contract(snap)
    assert detail is not None
    expected_fe = (17.857143 / 1.2) * (1.0 - 0.065)
    assert detail["effective_fe_km_per_l"] == pytest.approx(expected_fe)

    _, _, _, msgs = scenario_limitations_with_codes(snap)
    cast_msg = next(m for m in msgs if "Cast-aluminium" in m)
    assert (
        "0% secondary (100% primary)" in cast_msg
        or "secondary (recycled) share is set to 0% (100% primary" in cast_msg
    )
    assert "0% primary default" not in cast_msg


def test_cutoff_v2_builder_safety_gates_and_cea_coal_only_share() -> None:
    assert pytest.approx(0.6549290445, rel=1e-9) == bcv2.CEA_V22_COAL_ONLY_SHARE
    with pytest.raises(RuntimeError, match="Connection port mismatch"):
        bcv2.build_cutoff_v2(
            "postgresql+psycopg://mobius:mobius@localhost:5432/mobius",
            "mobius",
            expected_port=55441,
        )
    with pytest.raises(RuntimeError, match="Refusing non-loopback target"):
        bcv2.build_cutoff_v2(
            "postgresql+psycopg://user:pw@remote.example.com:55441/mobius",
            "mobius",
            expected_port=55441,
        )
    for sys_db in ("postgres", "template0", "template1"):
        with pytest.raises(RuntimeError, match="Refusing system database"):
            bcv2.build_cutoff_v2(
                f"postgresql+psycopg://mobius:mobius@localhost:55441/{sys_db}",
                sys_db,
                expected_port=55441,
            )
