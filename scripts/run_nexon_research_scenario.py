#!/usr/bin/env python3
"""Execute Tata Nexon Petrol vs EV 45 kWh research scenario through real Track 2/3 engine.

Requires `--allow-research-characterisation` explicitly so that this mixed-GWP,
non-redistributable research scenario can NEVER be mistaken for an official AR6 public run.
Does NOT alter `api/app/engine/characterisation.toml`.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.calc.breakeven import (
    breakeven as analytical_breakeven,
)
from app.calc.breakeven import (
    numerical_breakeven,
    retirement_credit_adjusted_comparison,
)
from app.calc.fuel_boundary import (
    ETHANOL_PATHWAYS,
    ETHANOL_STOICH_CO2_KG_PER_KG,
    ev_full_chain_gen_breakdown,
    gasoline_wtt_kg_per_l,
    load_ar6_gwp_factors,
)
from app.calc.research_scenarios import exploratory_e20_use_phase
from app.calc.use_phase import tailpipe_factor_kg_per_l, use_phase_ev
from app.engine.base import STAGES
from app.engine_adapter import ProductionNumpyAdapter
from app.execution import ExecutionService
from app.main import create_app
from app.production_model import (
    RESEARCH_METHOD_NAME,
    load_product_system,
)
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

# TERI 2026 Life Cycle Emission Report (SHA-256 2b95c18b..., PDF p.57 / printed p.44 Table 3):
# E20 Petrol WTT = 0.781 kg CO2e/L; E20 Petrol TTW = 2.127 kg CO2e/L (2.908 kg CO2e/L WTW).
# Note: PDF p.58 prose mentions 1.708 kg CO2e/L, which is SFC India's *pure ethanol* TTW
# (incl. biogenic CO2), NOT E20 blend TTW, and must never be added to 0.781 for E20.
TERI_2026_E20_WTT_KG_CO2E_PER_L = 0.781
TERI_2026_E20_TTW_KG_CO2E_PER_L = 2.127
SFC_PURE_ETHANOL_TTW_KG_CO2E_PER_L = 1.708

DEFAULT_DATASET_LABEL = "nexon-research-scenario-20261208-v3"
METHOD_NAME = RESEARCH_METHOD_NAME


def wait_run(
    client: TestClient, run_id: str, headers: dict[str, str] | None = None
) -> dict[str, Any]:
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        res = client.get(f"/api/v1/runs/{run_id}", headers=headers or {})
        assert res.status_code == 200, (
            f"GET /runs/{run_id} failed: {res.status_code} {res.text}"
        )
        data = res.json()
        if data["status"] in {"succeeded", "failed"}:
            return data
        time.sleep(0.05)
    raise TimeoutError(f"Run {run_id} did not finish")


def decimal_hand_check(result: dict[str, Any], powertrain: str) -> dict[str, Any]:
    """Independent Decimal hand-verification matching methodology equations (V14)."""
    ice_mass = {
        "steel": Decimal("690.00441000059") * Decimal("3.25"),
        "cast_iron": Decimal("23.38998000002") * Decimal("0.9"),
        "wrought_al": Decimal("58.47495000005") * Decimal("20.5"),
        "cast_al": Decimal("70.16994000006") * Decimal("0.5"),
        "copper": Decimal("35.08497000003") * Decimal("3.965"),
        "glass": Decimal("23.38998000002") * Decimal("1.36"),
        "plastic": Decimal("187.11984000016") * Decimal("3.61"),
        "rubber": Decimal("70.16994000006") * Decimal("3.3"),
        "other": Decimal("11.69499000001") * Decimal("3.0"),
        "initial_fuel": Decimal("29.601")
        * Decimal("44.3")
        / Decimal(1000000)
        * Decimal(17300),
        "initial_fluids": Decimal("15.0") * Decimal("1.34"),
    }
    bev_mass = {
        "steel": Decimal("792.6893018865") * Decimal("3.25"),
        "wrought_al": Decimal("38.35593396225") * Decimal("20.5"),
        "cast_al": Decimal("76.7118679245") * Decimal("0.5"),
        "copper": Decimal("51.141245283") * Decimal("3.965"),
        "glass": Decimal("38.35593396225") * Decimal("1.36"),
        "plastic": Decimal("191.77966981125") * Decimal("3.61"),
        "rubber": Decimal("76.7118679245") * Decimal("3.3"),
        "other": Decimal("12.78531132075") * Decimal("3.0"),
        "initial_fluids": Decimal("12.0") * Decimal("1.34"),
    }
    asm = Decimal("361.111111") * Decimal("0.675") + Decimal("0.000740") * Decimal(
        56100
    )
    tyres = Decimal(8) * Decimal("38.774070543374634")

    if powertrain == "ICE_PETROL":
        expected_stages = {
            "materials": sum(ice_mass.values()),
            "components": Decimal("13.958947368421052"),
            "assembly": asm,
            "distribution": Decimal("1.229") * Decimal(1000) * Decimal("0.0902"),
            "maintenance": tyres + Decimal("33.8") * Decimal("1.34"),
            "use": (
                Decimal(150000)
                / (Decimal("17.857143") * (Decimal(1) / Decimal("1.2")))
                * (
                    Decimal("69.3")
                    * Decimal("44.3")
                    * Decimal("0.7475")
                    / Decimal(1000)
                )
            ),
            "end_of_life": (
                (Decimal("690.00441") + Decimal("23.38998")) * Decimal("0.044092")
                + (Decimal("58.47495") + Decimal("70.16994")) * Decimal("0.044092")
                + Decimal("35.08497") * Decimal("0.198416")
                + Decimal("23.38998") * Decimal("0.022046")
                + Decimal("187.11984") * Decimal("0.022046")
                + Decimal("70.16994") * Decimal("0.110231")
            ),
        }
        expected_credit = -(
            Decimal("690.00441") * Decimal("0.918")
            + (Decimal("58.47495") + Decimal("70.16994")) * Decimal("6.12")
            + Decimal("35.08497") * Decimal("1.9125")
        )
    else:
        eta_batt = Decimal(str(362.5 / 45.0))
        expected_stages = {
            "materials": sum(bev_mass.values()),
            "components": Decimal("13.358333333333334")
            + Decimal(45) * Decimal("109.3"),
            "assembly": asm,
            "distribution": Decimal("1.585") * Decimal(1000) * Decimal("0.0902"),
            "maintenance": tyres + Decimal("4.5") * Decimal("1.34"),
            "use": (
                Decimal(150000)
                / eta_batt
                / Decimal("0.87")
                / (Decimal(1) - Decimal("0.1763"))
                * Decimal("0.675")
            ),
            "end_of_life": (
                Decimal("792.6893018865") * Decimal("0.044092")
                + (Decimal("38.35593396225") + Decimal("76.7118679245"))
                * Decimal("0.044092")
                + Decimal("51.141245283") * Decimal("0.198416")
                + Decimal("38.35593396225") * Decimal("0.022046")
                + Decimal("191.77966981125") * Decimal("0.022046")
                + Decimal("76.7118679245") * Decimal("0.110231")
            ),
        }
        expected_credit = -(
            Decimal("792.6893018865") * Decimal("0.918")
            + (Decimal("38.35593396225") + Decimal("76.7118679245")) * Decimal("6.12")
            + Decimal("51.141245283") * Decimal("1.9125")
        )

    expected_total = sum(expected_stages.values())
    actual_stages = {s["stage"]: Decimal(str(s["kg_co2e"])) for s in result["stages"]}
    diffs = {k: float(abs(actual_stages[k] - expected_stages[k])) for k in STAGES}
    total_diff = float(abs(Decimal(str(result["total_kg_co2e"])) - expected_total))
    credit_diff = float(
        abs(Decimal(str(result["eol_credit_kg_co2e"])) - expected_credit)
    )
    assert max(diffs.values()) < 1e-6, f"Stage mismatch for {powertrain}: {diffs}"
    assert total_diff < 1e-5, f"Total mismatch for {powertrain}: {total_diff}"
    assert credit_diff < 1e-6, f"Credit mismatch for {powertrain}: {credit_diff}"
    return {
        "powertrain": powertrain,
        "expected_stages": {k: float(v) for k, v in expected_stages.items()},
        "expected_total_kg_co2e": float(expected_total),
        "expected_credit_kg_co2e": float(expected_credit),
        "max_stage_diff": max(diffs.values()),
        "total_diff": total_diff,
        "credit_diff": credit_diff,
    }


def _default_output_path() -> str:
    private_dir = Path(
        os.environ.get("MOBIUS_PRIVATE_DIR") or (Path.home() / "mobius-private")
    )
    return str(private_dir / "NEXON_RESEARCH_SCENARIO_RESULTS.json")


def run_pinned_variant(
    adapter: ProductionNumpyAdapter,
    base_snapshot: dict[str, Any],
    *,
    scenario_patch: dict[str, Any] | None = None,
    param_patch: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Evaluate a deterministic sensitivity point via the real pinned adapter without mutating DB."""
    snap = json.loads(json.dumps(base_snapshot))
    if scenario_patch:
        snap["scenario"].update(scenario_patch)
    if param_patch:
        snap["parameters"].update(param_patch)
    calc = adapter.calculate(snap)
    return {
        "total_kg_co2e": calc.engine_result.total_kg_co2e,
        "stages": dict(calc.engine_result.stages),
        "eol_credit_kg_co2e": calc.engine_result.eol_credit_kg_co2e,
        "fixed_kg_co2e": calc.fixed_kg_co2e,
        "per_km_kg_co2e": calc.per_km_kg_co2e,
    }


def compute_fuel_cycle_wtw_and_e20_section(
    adapter: ProductionNumpyAdapter,
    ev_snapshot: dict[str, Any],
    ice_snapshot: dict[str, Any],
    ev_base: dict[str, Any],
    ice_base: dict[str, Any],
) -> dict[str, Any]:
    """Compute comparable WTW fuel-cycle & E0/E20 + cast-Al matrix from pinned parameters."""
    ev_params = {k: float(v) for k, v in ev_snapshot["parameters"].items()}
    ice_params = {k: float(v) for k, v in ice_snapshot["parameters"].items()}
    lifetime_km = float(ev_snapshot["scenario"].get("lifetime_km", 150000.0))

    eta_batt = float(ev_params["eta_batt"])
    eta_chg = float(ev_params["eta_chg"])
    lambda_td = float(ev_params["lambda_td"])
    grid_ef = float(ev_params["grid_ef"])

    # Apply charging efficiency & T&D losses once (battery -> wall -> busbar generated kWh)
    ev_battery_kwh = lifetime_km / eta_batt
    ev_wall_kwh = ev_battery_kwh / eta_chg
    ev_busbar_gen_kwh = ev_wall_kwh / (1.0 - lambda_td)
    ev_base_ttw_grid_co2 = use_phase_ev(
        [lifetime_km], [grid_ef], eta_batt, eta_chg, lambda_td
    )

    ev_char_set = ev_snapshot.get("characterisation_set")
    ev_break_2021 = ev_full_chain_gen_breakdown(
        ev_params,
        ar6_edition="2021",
        characterisation_set=ev_char_set,
        grid_ch4_boundary_mode="full_overlap_disclosed",
    )
    ev_break_2021_no_ch4 = ev_full_chain_gen_breakdown(
        ev_params,
        ar6_edition="2021",
        characterisation_set=ev_char_set,
        grid_ch4_boundary_mode="exclude_unverified_grid_ch4",
    )
    ch4_err_gwp, n2o_err_gwp, _ = load_ar6_gwp_factors("errata_2025")
    ev_break_errata_2025 = ev_full_chain_gen_breakdown(
        ev_params,
        ar6_edition="errata_2025",
        ch4_gwp100=ch4_err_gwp,
        n2o_gwp100=n2o_err_gwp,
        grid_ch4_boundary_mode="full_overlap_disclosed",
    )

    ev_add_intensity_2021 = (
        ev_break_2021["stack_non_co2_kg_per_kwh_gen"]
        + ev_break_2021["upstream_coal_supply_kg_per_kwh_gen"]
    )
    ev_add_intensity_no_ch4 = (
        ev_break_2021_no_ch4["stack_non_co2_kg_per_kwh_gen"]
        + ev_break_2021_no_ch4["upstream_coal_supply_kg_per_kwh_gen"]
    )
    ev_add_intensity_errata = (
        ev_break_errata_2025["stack_non_co2_kg_per_kwh_gen"]
        + ev_break_errata_2025["upstream_coal_supply_kg_per_kwh_gen"]
    )

    ev_base_total = float(ev_base["total_kg_co2e"])
    ev_base_use = next(
        float(s["kg_co2e"]) for s in ev_base["stages"] if s["stage"] == "use"
    )
    ev_non_use_base = ev_base_total - ev_base_use

    ev_use_full_2021 = (
        ev_busbar_gen_kwh * ev_break_2021["total_gen_kg_co2e_per_kwh_gen"]
    )
    ev_use_no_ch4_2021 = (
        ev_busbar_gen_kwh * ev_break_2021_no_ch4["total_gen_kg_co2e_per_kwh_gen"]
    )
    ev_use_errata_2025 = (
        ev_busbar_gen_kwh * ev_break_errata_2025["total_gen_kg_co2e_per_kwh_gen"]
    )
    ev_wtw_total_2021 = ev_non_use_base + ev_use_full_2021
    ev_wtw_total_no_ch4 = ev_non_use_base + ev_use_no_ch4_2021
    ev_wtw_total_errata = ev_non_use_base + ev_use_errata_2025

    ice_base_total = float(ice_base["total_kg_co2e"])
    ice_base_use = next(
        float(s["kg_co2e"]) for s in ice_base["stages"] if s["stage"] == "use"
    )
    ice_non_use_base = ice_base_total - ice_base_use

    e0_onroad_fe = float(ice_params["fe_test"]) * float(ice_params["k_rw"])
    litres_ice_e0_life = lifetime_km / e0_onroad_fe
    ncv = float(ice_params.get("ncv", 44.3))
    density = float(ice_params.get("density", 0.7475))
    ef_fuel = float(ice_params.get("ef_fuel", 69.3))
    gas_wtt_mj = float(ice_params.get("gasoline_wtt_g_co2e_per_mj", 17.3))
    gas_wtt_l = gasoline_wtt_kg_per_l(gas_wtt_mj, ncv, density)

    # Factory-fill fuel already in materials stage (~39.6 L): deduct from billed WTT to avoid double count
    factory_fill_litres = 0.0
    for proc in (ice_snapshot.get("product_system") or {}).get("processes") or []:
        if proc.get("stage") is None:
            for item in proc.get("inputs") or []:
                if (
                    item.get("provider") == "abdul-manan-india-gasoline-wtt"
                    or item.get("flow") == "abdul-manan-india-gasoline-wtt"
                ):
                    amt_tj = float(item.get("amount") or 0.0)
                    factory_fill_litres = (amt_tj * 1_000_000.0) / (ncv * density)
    e0_billed_petrol_l = max(0.0, litres_ice_e0_life - factory_fill_litres)

    r_ice_e20_ttw_petrol_only = run_pinned_variant(
        adapter, ice_snapshot, scenario_patch={"blend": "E20"}
    )

    ice_e0_wtw_abdul = ice_non_use_base + ice_base_use + e0_billed_petrol_l * gas_wtt_l
    ice_e0_wtw_icct = ice_non_use_base + ice_base_use + e0_billed_petrol_l * 0.640

    # Independent TERI 2026 Table 3 (PDF p.57 / printed p.44) E20 literature benchmark (0.781 + 2.127 = 2.908 kg CO2e/L)
    teri_e20_combined_l = (
        TERI_2026_E20_WTT_KG_CO2E_PER_L + TERI_2026_E20_TTW_KG_CO2E_PER_L
    )
    ice_e20_wtw_teri_bench = ice_non_use_base + litres_ice_e0_life * teri_e20_combined_l

    etoh_vol_share = float(ice_params.get("e20_ethanol_share", 0.2))
    etoh_pathway = ETHANOL_PATHWAYS["sugarcane_molasses_agarwal_2025"]
    etoh_wtt_mj = float(
        ice_params.get("ethanol_wtt_g_co2e_per_mj", etoh_pathway["wtt_g_co2e_per_mj"])
    )
    etoh_lhv = float(
        ice_params.get("ethanol_lhv_mj_per_l", etoh_pathway["lhv_mj_per_l"])
    )
    etoh_wtt_l = (etoh_wtt_mj / 1000.0) * etoh_lhv
    etoh_dens = float(ice_params.get("ethanol_density_kg_per_l", 0.789))
    iluc_l = float(ice_params.get("ethanol_iluc_kg_co2e_per_l", 0.0))

    # Pre-evaluate cast_al_recycled_share non-use totals across 0% / 50% / 100% secondary
    cast_al_shares = (0.0, 0.5, 0.8, 1.0)
    ev_cast_non_use: dict[float, float] = {}
    ice_cast_non_use: dict[float, float] = {}
    for share in cast_al_shares:
        has_cast = (
            "cast_al_recycled_share" in ev_params
            and "cast_al_recycled_share" in ice_params
        )
        if has_cast:
            r_ev_c = run_pinned_variant(
                adapter, ev_snapshot, param_patch={"cast_al_recycled_share": share}
            )
            r_ice_c = run_pinned_variant(
                adapter, ice_snapshot, param_patch={"cast_al_recycled_share": share}
            )
            ev_cast_non_use[share] = float(r_ev_c["total_kg_co2e"]) - float(
                r_ev_c["stages"]["use"]
            )
            ice_cast_non_use[share] = float(r_ice_c["total_kg_co2e"]) - float(
                r_ice_c["stages"]["use"]
            )
        else:
            ev_cast_non_use[share] = ev_non_use_base
            ice_cast_non_use[share] = ice_non_use_base

    scenario_matrix: list[dict[str, Any]] = []
    penalty_configs: list[tuple[str, str, float]] = [
        ("E0", "e0_reference_base", 0.0),
        (
            "E20",
            "e20_calibrated_1_5pct",
            float(ice_params.get("e20_fe_penalty_e20_tuned", 0.015)),
        ),
        (
            "E20",
            "e10_uncalibrated_6_5pct",
            float(ice_params.get("e20_fe_penalty_e10_tuned", 0.065)),
        ),
    ]
    for cast_share in cast_al_shares:
        ev_fixed_s = ev_cast_non_use[cast_share]
        ice_fixed_s = ice_cast_non_use[cast_share]
        ev_total_s = ev_fixed_s + ev_use_full_2021
        ev_per_km_s = ev_use_full_2021 / lifetime_km
        ev_total_no_ch4_s = ev_fixed_s + ev_use_no_ch4_2021

        for blend_label, pen_label, pen_frac in penalty_configs:
            if blend_label == "E0":
                total_litres = litres_ice_e0_life
                petrol_litres = total_litres
                ethanol_litres = 0.0
                billed_petrol_l = max(0.0, petrol_litres - factory_fill_litres)
                tp_l = tailpipe_factor_kg_per_l(ef_fuel, ncv, density, 1.0)
                fossil_ttw = total_litres * tp_l
                biogenic_ttw = 0.0
                upstream_wtt = billed_petrol_l * gas_wtt_l
                fe_eff = e0_onroad_fe
                scen_lim = "Reference E0 baseline (non-2026 retail fuel); AR5 gasoline WTT + IPCC CO2."
            else:
                res_e20 = exploratory_e20_use_phase(
                    lifetime_km=lifetime_km,
                    base_e0_fe_km_per_l=e0_onroad_fe,
                    fuel_economy_penalty_fraction=pen_frac,
                    penalty_basis="economy_reduction_km_per_l",
                    ethanol_volume_fraction=etoh_vol_share,
                    petrol_density_kg_per_l=density,
                    petrol_ncv_mj_per_kg=ncv,
                    petrol_ef_kg_co2_per_gj=ef_fuel,
                    petrol_wtt_kg_co2e_per_l=gas_wtt_l,
                    ethanol_wtt_kg_co2e_per_l=etoh_wtt_l,
                    ethanol_iluc_kg_co2e_per_l=iluc_l,
                    ethanol_density_kg_per_l=etoh_dens,
                    ethanol_tailpipe_biogenic_kg_co2_per_kg=ETHANOL_STOICH_CO2_KG_PER_KG,
                )
                total_litres = res_e20.litres_consumed
                petrol_litres = total_litres * (1.0 - etoh_vol_share)
                ethanol_litres = total_litres * etoh_vol_share
                billed_petrol_l = max(0.0, petrol_litres - factory_fill_litres)
                fossil_ttw = res_e20.fossil_tailpipe_kg_co2
                biogenic_ttw = res_e20.biogenic_ethanol_tailpipe_disclosed_kg_co2
                upstream_wtt = (
                    billed_petrol_l * gas_wtt_l
                    + res_e20.ethanol_wtt_kg_co2e
                    + res_e20.ethanol_iluc_kg_co2e
                )
                fe_eff = res_e20.effective_fe_km_per_l
                scen_lim = (
                    "Method-limited E20 research scenario: molasses ethanol proxy only "
                    "(India ~2/3 grain/maize ESY 2025-26 mix unsourced); ILUC=0 explicit stress case; "
                    "Nexon E20 calibration unverified."
                )

            ice_use_s = fossil_ttw + upstream_wtt
            ice_total_s = ice_fixed_s + ice_use_s
            ice_per_km_s = ice_use_s / lifetime_km
            be = analytical_breakeven(
                ev_fixed_s,
                ev_per_km_s,
                ice_fixed_s,
                ice_per_km_s,
                lifetime_km=lifetime_km,
            )
            scenario_matrix.append(
                {
                    "cast_al_recycled_share": cast_share,
                    "cast_al_primary_share": 1.0 - cast_share,
                    "blend": blend_label,
                    "penalty_case": pen_label,
                    "fe_penalty_fraction": pen_frac,
                    "effective_fe_km_per_l": fe_eff,
                    "total_fuel_litres": total_litres,
                    "petrol_litres": petrol_litres,
                    "ethanol_litres": ethanol_litres,
                    "ice_fossil_ttw_kg_co2": fossil_ttw,
                    "ice_biogenic_co2_disclosed_kg": biogenic_ttw,
                    "ice_upstream_wtt_kg_co2e": upstream_wtt,
                    "ice_total_kg_co2e": ice_total_s,
                    "ev_electricity_wtw_overlap_disclosed_kg_co2e": ev_use_full_2021,
                    "ev_total_overlap_disclosed_kg_co2e": ev_total_s,
                    "ev_electricity_wtw_excl_grid_ch4_kg_co2e": ev_use_no_ch4_2021,
                    "ev_total_excl_grid_ch4_kg_co2e": ev_total_no_ch4_s,
                    "ev_minus_ice_overlap_disclosed_kg_co2e": ev_total_s - ice_total_s,
                    "ev_minus_ice_excl_grid_ch4_kg_co2e": ev_total_no_ch4_s
                    - ice_total_s,
                    "breakeven_outcome": str(be.outcome),
                    "breakeven_km": be.d_star_km,
                    "limitations": scen_lim,
                }
            )

    return {
        "e0_ttw_base": {
            "ice_total_kg_co2e": ice_base_total,
            "ev_total_kg_co2e": ev_base_total,
            "ev_minus_ice_kg_co2e": ev_base_total - ice_base_total,
        },
        "ev_electricity_boundary_derivation": {
            "battery_side_kwh": ev_battery_kwh,
            "wall_side_kwh": ev_wall_kwh,
            "busbar_generation_kwh": ev_busbar_gen_kwh,
            "ttw_grid_co2_only_kg": ev_base_ttw_grid_co2,
            "ar6_2021_full_overlap_disclosed": {
                **ev_break_2021,
                "additional_wtw_kg_co2e_per_kwh_gen": ev_add_intensity_2021,
                "additional_wtw_lifetime_kg_co2e": ev_busbar_gen_kwh
                * ev_add_intensity_2021,
                "ev_wtw_total_kg_co2e": ev_wtw_total_2021,
            },
            "ar6_2021_excl_unverified_grid_ch4": {
                **ev_break_2021_no_ch4,
                "additional_wtw_kg_co2e_per_kwh_gen": ev_add_intensity_no_ch4,
                "additional_wtw_lifetime_kg_co2e": ev_busbar_gen_kwh
                * ev_add_intensity_no_ch4,
                "ev_wtw_total_kg_co2e": ev_wtw_total_no_ch4,
            },
            "ar6_errata_2025_full_overlap_disclosed": {
                **ev_break_errata_2025,
                "additional_wtw_kg_co2e_per_kwh_gen": ev_add_intensity_errata,
                "additional_wtw_lifetime_kg_co2e": ev_busbar_gen_kwh
                * ev_add_intensity_errata,
                "ev_wtw_total_kg_co2e": ev_wtw_total_errata,
            },
            "provisional_grid_ch4_overlap_lifetime_kg_co2e": (
                ev_busbar_gen_kwh
                * ev_break_2021["provisional_grid_ch4_overlap_kg_per_kwh_gen"]
            ),
        },
        "e0_wtw_comparable_screening": {
            "ice_e0_wtw_abdul_manan_kg_co2e": ice_e0_wtw_abdul,
            "ice_e0_wtw_icct_2021_kg_co2e": ice_e0_wtw_icct,
            "ev_wtw_overlap_disclosed_kg_co2e": ev_wtw_total_2021,
            "ev_minus_ice_abdul_manan_kg_co2e": ev_wtw_total_2021 - ice_e0_wtw_abdul,
            "ev_minus_ice_icct_kg_co2e": ev_wtw_total_2021 - ice_e0_wtw_icct,
            "status": (
                "Derived dynamically from ev_full_chain_gen_breakdown() (no hardcoded 0.0838); "
                "grid CH4 / coal-mining overlap explicitly disclosed."
            ),
        },
        "e20_teri_2026_literature_benchmark": {
            "source_citation": "teri-2026-lca-rating (Table 3, PDF p.57 / printed p.44)",
            "teri_e20_wtt_kg_co2e_per_l": TERI_2026_E20_WTT_KG_CO2E_PER_L,
            "teri_e20_ttw_kg_co2e_per_l": TERI_2026_E20_TTW_KG_CO2E_PER_L,
            "teri_e20_wtw_kg_co2e_per_l": teri_e20_combined_l,
            "note_on_1_708": (
                f"TERI PDF p.58 prose cites {SFC_PURE_ETHANOL_TTW_KG_CO2E_PER_L} kg CO2e/L, "
                "which is SFC India pure-ethanol TTW (incl. biogenic CO2), NOT E20 blend TTW."
            ),
            "ice_e20_ttw_fossil_only_via_adapter_kg_co2e": r_ice_e20_ttw_petrol_only[
                "total_kg_co2e"
            ],
            "ice_e20_wtw_teri_benchmark_kg_co2e": ice_e20_wtw_teri_bench,
            "ev_wtw_overlap_disclosed_kg_co2e": ev_wtw_total_2021,
            "ev_minus_ice_teri_benchmark_kg_co2e": ev_wtw_total_2021
            - ice_e20_wtw_teri_bench,
            "status": (
                "Separate literature benchmark only (0.781 + 2.127 = 2.908 kg CO2e/L); "
                "MOBIUS internal fuel-cycle parameters remain unreplaced."
            ),
        },
        "e20_2026_scenario_matrix": scenario_matrix,
    }


def compute_10_factor_sensitivities(
    adapter: ProductionNumpyAdapter,
    ev_snapshot: dict[str, Any],
    ice_snapshot: dict[str, Any],
    ev_base: dict[str, Any],
    ice_base: dict[str, Any],
) -> dict[str, Any]:
    """Compute all 10 required Track 3 scientific sensitivities against pinned models."""
    out: dict[str, Any] = {}
    ice_base_total = ice_base["total_kg_co2e"]
    ev_base_total = ev_base["total_kg_co2e"]

    # 1. Grid emission factor (kg CO2/kWh)
    ev_grid = {}
    for label, gef in (
        ("fy2025_26_base", 0.675),
        ("minus_0_10", 0.575),
        ("mid_0_50", 0.50),
        ("target_0_45", 0.45),
        ("upper_0_80", 0.80),
    ):
        r = run_pinned_variant(adapter, ev_snapshot, param_patch={"grid_ef": gef})
        ev_grid[label] = {
            "grid_ef": gef,
            "ev_total_kg_co2e": r["total_kg_co2e"],
            "delta_vs_ev_base_kg_co2e": r["total_kg_co2e"] - ev_base_total,
            "ev_minus_ice_kg_co2e": r["total_kg_co2e"] - ice_base_total,
        }
    out["1_grid_ef_kg_per_kwh"] = ev_grid

    # 2. Petrol kerb weight (1180..1278 kg model-family range): scales manufacturing materials proportionally
    ice_base_mat = next(
        s["kg_co2e"] for s in ice_base["stages"] if s["stage"] == "materials"
    )
    ice_base_dist = next(
        s["kg_co2e"] for s in ice_base["stages"] if s["stage"] == "distribution"
    )
    ice_base_eol = next(
        s["kg_co2e"] for s in ice_base["stages"] if s["stage"] == "end_of_life"
    )
    mass_cases = {}
    for m_label, mass_kg in (
        ("family_min", 1180.0),
        ("family_midpoint_base", 1229.0),
        ("family_max", 1278.0),
    ):
        ratio = mass_kg / 1229.0
        delta = (ice_base_mat + ice_base_dist + ice_base_eol) * (ratio - 1.0)
        tot = ice_base_total + delta
        mass_cases[m_label] = {
            "kerb_mass_kg": mass_kg,
            "ice_total_kg_co2e": tot,
            "ev_minus_ice_kg_co2e": ev_base_total - tot,
        }
    out["2_petrol_kerb_mass_kg"] = mass_cases

    # 3. Petrol fuel efficiency (fe_test km/L)
    fe_cases = {}
    for fe_label, fe in (
        ("conservative_14_0", 14.0),
        ("mid_16_0", 16.0),
        ("secondary_lead_17_44", 17.44),
        ("proxy_base_17_857143", 17.857143),
    ):
        r = run_pinned_variant(adapter, ice_snapshot, param_patch={"fe_test": fe})
        fe_cases[fe_label] = {
            "fe_test_kmpl": fe,
            "ice_total_kg_co2e": r["total_kg_co2e"],
            "ev_minus_ice_kg_co2e": ev_base_total - r["total_kg_co2e"],
        }
    out["3_petrol_fuel_efficiency_kmpl"] = fe_cases

    # 4. EV battery pack mass & LFP specific energy bounds (130..170 Wh/kg)
    ev_pack_cases = {}
    for pk_label, wh_per_kg in (
        ("low_energy_density_130", 130.0),
        ("derived_base_159", 159.0),
        ("high_energy_density_170", 170.0),
    ):
        pack_mass = 45000.0 / wh_per_kg
        delta_dist = (pack_mass - 283.018868) / 1000.0 * 1000.0 * 0.0902
        tot = ev_base_total + delta_dist
        ev_pack_cases[pk_label] = {
            "specific_energy_wh_kg": wh_per_kg,
            "derived_pack_mass_kg": pack_mass,
            "transport_only_delta_kg_co2e": delta_dist,
            "ev_total_transport_only_kg_co2e": tot,
        }
    out["4_ev_battery_pack_mass_bounds"] = ev_pack_cases

    # 5. Battery manufacturing EF (explicitly boundary-labeled)
    bat_cases = {}
    for b_label, factor, boundary_note in (
        (
            "low_carbon_cell_to_pack_60",
            60.0,
            "Screening low-carbon regional electricity LFP CTP boundary",
        ),
        (
            "base_literature_109_3",
            109.3,
            "Pinned research model process nexonev battery pack EF (kg CO2e/kWh)",
        ),
        (
            "upper_coal_heavy_140",
            140.0,
            "High-carbon grid cell-to-pack upper screening bound",
        ),
    ):
        delta = 45.0 * (factor - 109.3)
        tot = ev_base_total + delta
        bat_cases[b_label] = {
            "battery_ef_kg_per_kwh": factor,
            "boundary": boundary_note,
            "ev_total_kg_co2e": tot,
            "ev_minus_ice_kg_co2e": tot - ice_base_total,
        }
    out["5_battery_manufacturing_ef_kg_per_kwh"] = bat_cases

    # 6. EV charging efficiency (eta_chg)
    chg_cases = {}
    for ce_label, ce in (
        ("low_0_80", 0.80),
        ("mid_0_85", 0.85),
        ("base_0_87", 0.87),
        ("high_0_92", 0.92),
    ):
        r = run_pinned_variant(adapter, ev_snapshot, param_patch={"eta_chg": ce})
        chg_cases[ce_label] = {
            "eta_chg": ce,
            "ev_total_kg_co2e": r["total_kg_co2e"],
            "ev_minus_ice_kg_co2e": r["total_kg_co2e"] - ice_base_total,
        }
    out["6_ev_charging_efficiency"] = chg_cases

    # 7. Real-world degradation factor k_rw (applies to ICE fuel consumption; EV uses C75 eta_batt directly)
    krw_cases = {}
    for kr_label, kr in (
        ("severe_0_70", 0.70),
        ("base_1_div_1_2", 1.0 / 1.2),
        ("mild_0_90", 0.90),
    ):
        r_ice = run_pinned_variant(adapter, ice_snapshot, param_patch={"k_rw": kr})
        krw_cases[kr_label] = {
            "k_rw": kr,
            "ev_total_kg_co2e": ev_base_total,
            "ice_total_kg_co2e": r_ice["total_kg_co2e"],
            "ev_minus_ice_kg_co2e": ev_base_total - r_ice["total_kg_co2e"],
        }
    out["7_real_world_k_rw"] = krw_cases

    # 8. Tyre replacement sets (2 vs 3 sets) & Pure+ 195/60 R16 tyre mass proxy
    tyre_16_factor = 38.774070543374634
    out["8_tyre_accounting_and_size"] = {
        "mobius_2_replacements_8_tyres_base": {
            "replacement_tyres": 8,
            "maintenance_tyre_kg_co2e": 8.0 * tyre_16_factor,
            "diff_vs_base": 0.0,
        },
        "teri_literal_3_replacements_12_tyres": {
            "replacement_tyres": 12,
            "maintenance_tyre_kg_co2e": 12.0 * tyre_16_factor,
            "both_vehicles_delta_kg_co2e": 4.0 * tyre_16_factor,
            "ev_minus_ice_unchanged": True,
        },
        "ice_pure_plus_195_60R16_vs_215_60R16_mass_ratio": {
            "note": "Both Pure+ 195/60 R16 and EV 215/60 R16 use 9.6 kg 16-inch tyre proxy in base build; if Pure+ tyre mass is ~8.7 kg (-9.4%), ICE 8 replacement tyres change by -29.1 kg CO2e."
        },
    }

    # 9. Vehicle lifetime km
    lt_cases = {}
    for lt_km, yrs in ((100000, 10), (150000, 15), (200000, 20), (250000, 25)):
        r_ev = run_pinned_variant(
            adapter, ev_snapshot, scenario_patch={"lifetime_km": lt_km, "years": yrs}
        )
        r_ice = run_pinned_variant(
            adapter, ice_snapshot, scenario_patch={"lifetime_km": lt_km, "years": yrs}
        )
        lt_cases[f"{lt_km}_km"] = {
            "lifetime_km": lt_km,
            "ev_total_kg_co2e": r_ev["total_kg_co2e"],
            "ice_total_kg_co2e": r_ice["total_kg_co2e"],
            "ev_minus_ice_kg_co2e": r_ev["total_kg_co2e"] - r_ice["total_kg_co2e"],
        }
    out["9_vehicle_lifetime_km"] = lt_cases

    # 10. Comparable WTW & E0 vs E20 fuel blends (derived dynamically; no hardcoded 0.0838 or 1.708 E20 bug)
    out["10_fuel_cycle_wtw_and_e20_blend"] = compute_fuel_cycle_wtw_and_e20_section(
        adapter, ev_snapshot, ice_snapshot, ev_base, ice_base
    )
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url", default=os.environ.get("MOBIUS_DATABASE_URL", "")
    )
    parser.add_argument(
        "--dataset-version",
        default=os.environ.get("MOBIUS_DATASET_VERSION", DEFAULT_DATASET_LABEL),
    )
    parser.add_argument("--allow-research-characterisation", action="store_true")
    parser.add_argument(
        "--output",
        default=_default_output_path(),
    )
    args = parser.parse_args()
    dataset_label = args.dataset_version
    if not args.database_url:
        raise SystemExit("Provide --database-url or set MOBIUS_DATABASE_URL.")
    if not args.allow_research_characterisation:
        raise SystemExit(
            "Refusing to execute research mixed-GWP scenario without --allow-research-characterisation."
        )

    sa_url = (
        args.database_url
        if "+" in args.database_url.split("://")[0]
        else args.database_url.replace("postgresql://", "postgresql+psycopg://")
    )
    engine = create_engine(sa_url)
    with engine.connect() as db:
        vid = db.execute(
            text("SELECT id FROM mobius.dataset_version WHERE label = :l"),
            {"l": dataset_label},
        ).scalar_one()
        rows = db.execute(
            text(
                "SELECT id, powertrain_code, variant FROM mobius.vehicle_variant WHERE dataset_version_id = :v"
            ),
            {"v": vid},
        ).fetchall()
        variants = {pt: {"id": str(r_id), "variant": vname} for r_id, pt, vname in rows}

        gwp_matrix: dict[str, list[dict[str, Any]]] = {}
        for root_code in ("nexon-petrol-vehicle", "nexon-ev-vehicle"):
            ps = load_product_system(db, vid, root_code)
            gwp_matrix[root_code] = sorted(
                [
                    {
                        "process": p["code"],
                        "stage": p["stage"],
                        "gas_basis": p["gas_basis"],
                        "gwp_set": p["gwp_set"],
                        "origin": p["quality"]["origin"],
                    }
                    for p in ps["processes"]
                    if p["elementary"]
                ],
                key=lambda x: (str(x["stage"]), x["process"]),
            )

    internal_token = os.environ.get("MOBIUS_INTERNAL_ACCESS_TOKEN") or None
    auth_headers = {"X-Mobius-Internal-Token": internal_token} if internal_token else {}
    service = ExecutionService.production(
        sa_url,
        timeout_s=30,
        engine_kind="numpy",
        allow_internal_educational_use=True,
        allow_research_characterisation=True,
        internal_access_token=internal_token,
    )
    service.poll_s = 0.02

    scenario_payload = {
        "dataset_version": dataset_label,
        "lifetime_km": 150000,
        "years": 15,
        "grid_scenario": "constant",
        "blend": "E0",
        "full_chain": False,
        "occupancy": 1,
        "battery_replacement": 0,
        "cell_country": "IN",
        "overrides": {},
        "user_assumptions": [],
    }

    with TestClient(create_app(service)) as client:
        health = client.get("/health", headers=auth_headers).json()

        run_results: dict[str, Any] = {}
        hand_checks: dict[str, Any] = {}
        for pt in ("BEV", "ICE_PETROL"):
            resp = client.post(
                "/api/v1/runs",
                json={"variant_id": variants[pt]["id"], "scenario": scenario_payload},
                headers=auth_headers,
            )
            assert resp.status_code == 202, resp.text
            run_id = resp.json()["id"]
            done = wait_run(client, run_id, auth_headers)
            assert done["status"] == "succeeded", done
            res = client.get(
                f"/api/v1/runs/{run_id}/results", headers=auth_headers
            ).json()
            assert res["disclosure_scope"] == "internal_educational"
            assert res["research_scenario"] is True
            assert res["scenario_classification"] == "internal_research_scenario"
            run_results[pt] = res
            hand_checks[pt] = decimal_hand_check(res, pt)

        ev_id = run_results["BEV"]["run_id"]
        ice_id = run_results["ICE_PETROL"]["run_id"]

        # Pair comparison & analytical breakeven
        comp = client.post(
            "/api/v1/comparisons",
            json={"run_ids": [ev_id, ice_id]},
            headers=auth_headers,
        )
        assert comp.status_code == 200, comp.text
        comp_json = comp.json()

        # Tornado sensitivity
        torn = client.post(
            "/api/v1/sensitivity/tornado",
            json={"run_ids": [ev_id, ice_id]},
            headers=auth_headers,
        )
        assert torn.status_code == 200, torn.text
        torn_json = torn.json()

        # Immutable rerun verification
        rerun_resp = client.post(f"/api/v1/runs/{ev_id}/rerun", headers=auth_headers)
        assert rerun_resp.status_code == 202, rerun_resp.text
        rerun_done = wait_run(client, rerun_resp.json()["id"], auth_headers)
        assert rerun_done["status"] == "succeeded", rerun_done
        rerun_res = client.get(
            f"/api/v1/runs/{rerun_done['id']}/results", headers=auth_headers
        ).json()
        assert (
            abs(rerun_res["total_kg_co2e"] - run_results["BEV"]["total_kg_co2e"]) < 1e-9
        )

    # Strict public client check: must refuse internal_educational disclosure (409)
    strict_service = ExecutionService.production(
        sa_url,
        timeout_s=30,
        engine_kind="numpy",
        allow_internal_educational_use=False,
        allow_research_characterisation=False,
    )
    strict_service.poll_s = 0.02
    with TestClient(create_app(strict_service)) as strict_client:
        strict_res = strict_client.get(f"/api/v1/runs/{ev_id}/results")
        strict_post = strict_client.post(
            "/api/v1/runs",
            json={"variant_id": variants["BEV"]["id"], "scenario": scenario_payload},
        )
        public_guard_check = {
            "strict_get_results_status": strict_res.status_code,
            "strict_post_run_status": strict_post.status_code,
        }
        assert strict_res.status_code == 409, strict_res.text
        assert strict_post.status_code == 409, strict_post.text

    # Load immutable snapshots for 10-factor sensitivity verification
    with engine.connect() as db:
        ev_snap_raw = db.execute(
            text("SELECT snapshot FROM mobius.calc_run WHERE id = :id"),
            {"id": ev_id},
        ).scalar_one()
        ice_snap_raw = db.execute(
            text("SELECT snapshot FROM mobius.calc_run WHERE id = :id"),
            {"id": ice_id},
        ).scalar_one()
    ev_snap = ev_snap_raw if isinstance(ev_snap_raw, dict) else json.loads(ev_snap_raw)
    ice_snap = (
        ice_snap_raw if isinstance(ice_snap_raw, dict) else json.loads(ice_snap_raw)
    )
    sens_adapter = service.adapter
    assert isinstance(sens_adapter, ProductionNumpyAdapter)
    sensitivity_10_factors = compute_10_factor_sensitivities(
        sens_adapter, ev_snap, ice_snap, run_results["BEV"], run_results["ICE_PETROL"]
    )

    # Retirement-step EOL credit sensitivity (credits applied ONLY at d = lifetime_km, never at t=0)
    retirement_credit_view = retirement_credit_adjusted_comparison(
        ev_fixed_kg_co2e=run_results["BEV"]["fixed_kg_co2e"],
        ev_per_km_kg_co2e=run_results["BEV"]["per_km_kg_co2e"],
        ev_eol_credit_kg_co2e=run_results["BEV"]["eol_credit_kg_co2e"],
        ice_fixed_kg_co2e=run_results["ICE_PETROL"]["fixed_kg_co2e"],
        ice_per_km_kg_co2e=run_results["ICE_PETROL"]["per_km_kg_co2e"],
        ice_eol_credit_kg_co2e=run_results["ICE_PETROL"]["eol_credit_kg_co2e"],
        lifetime_km=150000.0,
    )

    # Numerical breakeven exercise with linearly decarbonizing grid (0.675 -> 0.45 kg CO2/kWh over 15 years)
    ev_ann_declining = []
    for yr in range(15):
        grid_y = 0.675 - (0.675 - 0.45) * (yr / 14.0)
        # Battery-side 10,000 km/yr / (362.5/45) / 0.87 / (1 - 0.1763) * grid_y + maint/yr
        km_yr = 10000.0
        use_y = km_yr / (362.5 / 45.0) / 0.87 / (1.0 - 0.1763) * grid_y
        ev_ann_declining.append(
            use_y + run_results["BEV"]["stages"][5]["kg_co2e"] / 15.0
        )
    ev_cum = [(0.0, run_results["BEV"]["fixed_kg_co2e"])]
    ice_ann_run = run_results["ICE_PETROL"]["per_km_kg_co2e"] * 10000.0
    ice_cum = [(0.0, run_results["ICE_PETROL"]["fixed_kg_co2e"])]
    acc_ev = run_results["BEV"]["fixed_kg_co2e"]
    acc_ice = run_results["ICE_PETROL"]["fixed_kg_co2e"]
    for yr in range(1, 16):
        acc_ev += ev_ann_declining[yr - 1]
        acc_ice += ice_ann_run
        ev_cum.append((yr * 10000.0, acc_ev))
        ice_cum.append((yr * 10000.0, acc_ice))
    num_be = numerical_breakeven(ev_cum, ice_cum)

    report = {
        "dataset_version": dataset_label,
        "characterisation": METHOD_NAME,
        "health": health,
        "public_guard_check": public_guard_check,
        "gwp_compatibility_matrix": gwp_matrix,
        "runs": run_results,
        "rerun_bev_id": rerun_res["run_id"],
        "rerun_total_diff": abs(
            rerun_res["total_kg_co2e"] - run_results["BEV"]["total_kg_co2e"]
        ),
        "hand_checks": hand_checks,
        "comparison": comp_json,
        "retirement_credit_adjusted_comparison": retirement_credit_view,
        "numerical_breakeven_decarbonizing_grid": {
            "outcome": str(num_be.outcome),
            "d_star_km": num_be.d_star_km,
            "within_lifetime": num_be.within_lifetime,
            "crossovers_km": list(num_be.crossovers_km),
        },
        "sensitivity": torn_json,
        "sensitivity_10_factors": sensitivity_10_factors,
    }
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(
        f"EV 45 kWh total_kg_co2e (gross): {run_results['BEV']['total_kg_co2e']:.3f}, eol_credit: {run_results['BEV']['eol_credit_kg_co2e']:.3f}, fixed: {run_results['BEV']['fixed_kg_co2e']:.3f}, per_km: {run_results['BEV']['per_km_kg_co2e']:.6f}"
    )
    print(
        f"ICE Petrol total_kg_co2e (gross): {run_results['ICE_PETROL']['total_kg_co2e']:.3f}, eol_credit: {run_results['ICE_PETROL']['eol_credit_kg_co2e']:.3f}, fixed: {run_results['ICE_PETROL']['fixed_kg_co2e']:.3f}, per_km: {run_results['ICE_PETROL']['per_km_kg_co2e']:.6f}"
    )
    print(
        f"Comparison diff (EV - ICE, gross): {comp_json['difference_kg_co2e']:.3f} kg CO2e | "
        f"Breakeven (gross cutoff): {comp_json['breakeven']} | "
        f"Credit-adjusted lifetime diff (stepped at 150000 km): "
        f"{retirement_credit_view['lifetime_credit_adjusted_totals']['difference_kg_co2e']:.3f} kg CO2e "
        f"(step={retirement_credit_view['retirement_step']}) | "
        f"Numerical (grid->0.45): d*={num_be.d_star_km:.1f}"
    )
    print(f"Tornado bars: {len(torn_json['bars'])} | excluded: {torn_json['excluded']}")
    print(
        f"Hand check max diffs: EV={hand_checks['BEV']['max_stage_diff']:.2e}, ICE={hand_checks['ICE_PETROL']['max_stage_diff']:.2e}"
    )
    print(
        f"Rerun diff: {report['rerun_total_diff']:.2e} | Public guard statuses: {public_guard_check}"
    )
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
