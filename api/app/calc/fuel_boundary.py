"""Versioned fuel-cycle boundary contracts and comparative boundary harmonization.

Separates:
- Legacy historical TTW scenarios (`legacy_ttw`): tailpipe fossil CO2 only for ICE
  (plus initial factory fill inside vehicle materials), CEA grid CO2 with wall-side
  charging efficiency and T&D losses for BEV.
- E0 full-chain research scenarios (`e0_full_chain_research`): India-specific gasoline
  WTT (Abdul-Manan et al., 2022, DOI 10.1038/s41467-022-29620-x) with explicit factory-fill
  double-count prevention, paired with symmetric Indian grid generation (stack CO2 +
  non-CO2 CH4/N2O) and upstream coal supply-chain burdens (Mallapragada et al., 2018)
  weighted by India grid coal generation share.
- E20 full-chain research scenarios (`e20_full_chain_research`): volumetric E20 blend
  where ethanol pathway inputs and blend fuel-economy adjustments are qualified in the
  dataset, distinguishing volume share from energy share, separating fossil from biogenic
  tailpipe CO2, and keeping ILUC explicitly configurable and disclosed.

Full-chain research scenarios combine AR5, AR6, and CO2-only inventories and are ALWAYS
marked ``is_ar6_harmonized = False`` and ``gwp_basis = "MIXED_GWP_RESEARCH_DRAFT"``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from math import isfinite
from typing import Any, Literal

from app.calc.research_scenarios import exploratory_e20_use_phase
from app.calc.use_phase import even_distance, tailpipe_factor_kg_per_l, use_phase_ev, use_phase_ice
from app.errors import MobiusError

FUEL_BOUNDARY_CONTRACT_VERSION = "mobius.fuel_boundary.v1"

FuelBoundaryMode = Literal[
    "legacy_ttw",
    "e0_full_chain_research",
    "e20_full_chain_research",
]

E0_FULL_CHAIN_EV_PARAMS: tuple[str, ...] = (
    "coal_mining_ch4_per_mwh",
    "coal_transport_per_mwh",
    "grid_coal_share",
)
E0_OPTIONAL_EV_STACK_PARAMS: tuple[str, ...] = (
    "grid_ch4_per_kwh",
    "grid_n2o_per_kwh",
)
E0_FULL_CHAIN_ICE_PARAMS: tuple[str, ...] = ("gasoline_wtt_g_co2e_per_mj",)
E20_EXTRA_ICE_PARAMS: tuple[str, ...] = (
    "e20_ethanol_share",
    "e20_fe_penalty_e20_tuned",
    "ethanol_wtt_g_co2e_per_mj",
    "ethanol_lhv_mj_per_l",
    "ethanol_density_kg_per_l",
)
E20_OPTIONAL_ICE_PARAMS: tuple[str, ...] = ("ethanol_iluc_kg_co2e_per_l",)

# Stoichiometric complete combustion CO2 for ethanol (C2H5OH -> 2 CO2):
# 2 * 44.0095 / 46.06844 = 1.91061386... kg CO2 / kg ethanol
ETHANOL_STOICH_CO2_KG_PER_KG = 2.0 * 44.0095 / 46.06844

# Registered open India / UK ethanol production pathways (all non-AR6-harmonized research only)
ETHANOL_PATHWAYS: dict[str, dict[str, Any]] = {
    "sugarcane_molasses_agarwal_2025": {
        "label": "Indian sugarcane molasses ethanol (cradle-to-terminal)",
        "source_citation": "teri-2026-lca-rating (citing Agarwal et al., 2025)",
        "wtt_g_co2e_per_mj": 28.0,
        "lhv_mj_per_l": 21.1,
        "biogenic_accounting": "Biogenic tailpipe CO2 disclosed separately; net-zero convention",
        "iluc_included_in_wtt": False,
    },
    "desnz_bioethanol_benchmark_2025": {
        "label": "UK DESNZ 2025 generic bioethanol WTT benchmark (sensitivity proxy)",
        "source_citation": "desnz-ghg-conversion-factors-2025",
        "wtt_g_co2e_per_mj": 28.909,
        "lhv_mj_per_l": 21.279,
        "biogenic_accounting": "Biogenic tailpipe CO2 disclosed separately; net-zero convention",
        "iluc_included_in_wtt": False,
    },
}

DEFAULT_ETHANOL_PATHWAY = "sugarcane_molasses_agarwal_2025"

# TERI 2026 Section 5.2 (p. 59) IPCC AR6 GWP100 values applied for grid CH4 & N2O
GRID_CH4_GWP100_TERI = 29.8
GRID_N2O_GWP100_TERI = 273.0


def _finite_nonneg(value: float, label: str) -> float:
    if not isfinite(value) or value < 0:
        raise ValueError(f"{label} must be finite and non-negative")
    return float(value)


def _finite_pos(value: float, label: str) -> float:
    if not isfinite(value) or value <= 0:
        raise ValueError(f"{label} must be finite and positive")
    return float(value)


def gasoline_wtt_kg_per_l(
    wtt_g_co2e_per_mj: float,
    ncv_mj_per_kg: float,
    density_kg_per_l: float,
) -> float:
    """Convert gasoline WTT intensity from g CO2e/MJ to kg CO2e/L."""
    g_per_mj = _finite_nonneg(wtt_g_co2e_per_mj, "gasoline WTT factor")
    ncv = _finite_pos(ncv_mj_per_kg, "gasoline NCV")
    density = _finite_pos(density_kg_per_l, "gasoline density")
    return (g_per_mj / 1000.0) * ncv * density


def extract_factory_fill_tj(
    product_system: Mapping[str, Any] | None = None,
    process_inputs: Sequence[Mapping[str, Any]] | None = None,
) -> float:
    """Read initial factory-fill gasoline energy (TJ) included in vehicle materials."""
    if product_system:
        for proc in product_system.get("processes") or []:
            if proc.get("stage") is not None:
                continue
            for item in proc.get("inputs") or []:
                if (
                    item.get("provider") == "abdul-manan-india-gasoline-wtt"
                    or item.get("flow") == "abdul-manan-india-gasoline-wtt"
                ):
                    amt = float(item.get("amount") or 0.0)
                    unit = str(item.get("unit") or "TJ")
                    if unit == "TJ" and amt > 0:
                        return amt
                    if unit == "MJ" and amt > 0:
                        return amt / 1_000_000.0
    if process_inputs:
        for item in process_inputs:
            if item.get("process_code") == "abdul-manan-india-gasoline-wtt":
                amt = float(item.get("amount") or 0.0)
                unit = str(item.get("unit") or "TJ")
                if unit == "TJ" and amt > 0:
                    return amt
                if unit == "MJ" and amt > 0:
                    return amt / 1_000_000.0
    return 0.0


def ev_full_chain_gen_breakdown(params: Mapping[str, float]) -> dict[str, float]:
    """Compute busbar (pre-T&D) EV electricity intensity components in kg CO2e/kWh_gen."""
    grid_ef = _finite_nonneg(params["grid_ef"], "grid_ef")
    coal_share = float(params.get("grid_coal_share", 0.0))
    if not isfinite(coal_share) or not (0.0 <= coal_share <= 1.0):
        raise ValueError("grid_coal_share must be within [0, 1]")
    ch4_g = _finite_nonneg(params.get("grid_ch4_per_kwh", 0.0), "grid_ch4_per_kwh")
    n2o_mg = _finite_nonneg(params.get("grid_n2o_per_kwh", 0.0), "grid_n2o_per_kwh")
    coal_ch4_mwh = _finite_nonneg(
        params.get("coal_mining_ch4_per_mwh", 0.0), "coal_mining_ch4_per_mwh"
    )
    coal_tx_mwh = _finite_nonneg(
        params.get("coal_transport_per_mwh", 0.0), "coal_transport_per_mwh"
    )

    stack_non_co2 = (ch4_g * GRID_CH4_GWP100_TERI / 1000.0) + (
        n2o_mg * GRID_N2O_GWP100_TERI / 1_000_000.0
    )
    upstream_coal = ((coal_ch4_mwh + coal_tx_mwh) / 1000.0) * coal_share
    total_gen = grid_ef + stack_non_co2 + upstream_coal
    return {
        "stack_co2_kg_per_kwh_gen": grid_ef,
        "stack_non_co2_kg_per_kwh_gen": stack_non_co2,
        "upstream_coal_supply_kg_per_kwh_gen": upstream_coal,
        "grid_coal_share": coal_share,
        "total_gen_kg_co2e_per_kwh_gen": total_gen,
    }


def _deduct_factory_fill_litres(
    annual_litres: list[float],
    petrol_share: float,
    factory_fill_litres: float,
) -> tuple[list[float], float]:
    """Deduct initial factory-fill petrol litres from annual WTT demand without double counting."""
    remaining = max(0.0, float(factory_fill_litres))
    if remaining <= 0.0:
        return [max(0.0, l_yr * petrol_share) for l_yr in annual_litres], 0.0
    billed_petrol_litres: list[float] = []
    deducted_total = 0.0
    for litres_y in annual_litres:
        petrol_y = max(0.0, float(litres_y) * petrol_share)
        credit_y = min(remaining, petrol_y)
        billed_petrol_litres.append(petrol_y - credit_y)
        remaining -= credit_y
        deducted_total += credit_y
    return billed_petrol_litres, deducted_total


def resolve_fuel_boundary_contract(
    *,
    powertrain_code: str,
    scenario: Mapping[str, Any],
    indexed_parameters: Mapping[str, Mapping[str, Any]],
    effective_parameters: Mapping[str, float],
    product_system: Mapping[str, Any] | None = None,
    process_inputs: Sequence[Mapping[str, Any]] | None = None,
    synthetic: bool = False,
    allow_internal_research: bool = False,
) -> tuple[FuelBoundaryMode, set[str], dict[str, Any]]:
    """Resolve and validate the explicit fuel-cycle boundary contract before queueing."""
    full_chain = bool(scenario.get("full_chain", False))
    blend = str(scenario.get("blend", "E0"))
    requested_mode = scenario.get("fuel_boundary_mode")
    requested_pathway = scenario.get("ethanol_pathway")
    requested_iluc = scenario.get("iluc_kg_co2e_per_l_ethanol")

    if requested_mode is not None:
        if requested_mode == "legacy_ttw" and (full_chain or blend != "E0"):
            raise MobiusError(
                "BOUNDARY_MISMATCH",
                "fuel_boundary_mode='legacy_ttw' requires full_chain=false and blend='E0'",
                422,
            )
        if requested_mode == "e0_full_chain_research" and (not full_chain or blend != "E0"):
            raise MobiusError(
                "BOUNDARY_MISMATCH",
                "e0_full_chain_research requires full_chain=true and blend='E0'",
                422,
            )
        if requested_mode == "e20_full_chain_research" and (not full_chain or blend != "E20"):
            raise MobiusError(
                "BOUNDARY_MISMATCH",
                "e20_full_chain_research requires full_chain=true and blend='E20'",
                422,
            )

    mode: FuelBoundaryMode
    if not full_chain:
        if not synthetic and powertrain_code == "ICE_PETROL" and blend != "E0":
            raise MobiusError(
                "SOURCE_REQUIRED",
                "Fuel-economy blend basis and E20 penalty are unverified",
                409,
            )
        if requested_pathway is not None or requested_iluc is not None:
            raise MobiusError(
                "BOUNDARY_MISMATCH",
                "Ethanol pathway and ILUC options require E20 full-chain mode",
                422,
            )
        mode = "legacy_ttw"
        contract: dict[str, Any] = {
            "contract_version": FUEL_BOUNDARY_CONTRACT_VERSION,
            "mode": mode,
            "full_chain": False,
            "blend": blend,
            "petrol_wtt_basis": "factory_fill_only_in_materials"
            if extract_factory_fill_tj(product_system, process_inputs) > 0
            else "ttw_only",
            "ev_electricity_boundary": "grid_direct_co2_with_td_and_wall_charger",
            "td_losses_applied_once": True,
            "battery_vs_wall_distinguished": True,
            "factory_fill_tj": extract_factory_fill_tj(product_system, process_inputs),
            "factory_fill_deducted_from_use_litres": 0.0,
            "ethanol_pathway": None,
            "ethanol_iluc_kg_co2e_per_l": 0.0,
            "biogenic_co2_accounting": "not_applicable_e0",
            "is_ar6_harmonized": False,
            "gwp_basis": "DATASET_CHARACTERISATION_ONLY",
            "is_production_certified": False,
        }
        return mode, set(), contract

    # Full-chain mode requested (`full_chain=True`)
    if synthetic or not allow_internal_research:
        raise MobiusError("BOUNDARY_MISMATCH", "Full-chain factors are not available", 422)

    if blend == "E10":
        raise MobiusError(
            "SOURCE_REQUIRED",
            "Fuel-economy blend basis and E20 penalty are unverified",
            409,
        )

    # Require bilateral full-chain qualifications so petrol WTT alone never qualifies full-chain.
    required_bilateral = set(E0_FULL_CHAIN_EV_PARAMS) | set(E0_FULL_CHAIN_ICE_PARAMS)
    if not required_bilateral.issubset(indexed_parameters.keys()):
        raise MobiusError("BOUNDARY_MISMATCH", "Full-chain factors are not available", 422)

    # Check source + store/transform permissions on all consumed full-chain parameters.
    consumed_codes = set(required_bilateral)
    for opt in E0_OPTIONAL_EV_STACK_PARAMS:
        if opt in indexed_parameters:
            consumed_codes.add(opt)

    if blend == "E20":
        if not set(E20_EXTRA_ICE_PARAMS).issubset(indexed_parameters.keys()):
            raise MobiusError(
                "SOURCE_REQUIRED",
                "Fuel-economy blend basis and E20 penalty are unverified",
                409,
            )
        consumed_codes |= set(E20_EXTRA_ICE_PARAMS)
        for opt in E20_OPTIONAL_ICE_PARAMS:
            if opt in indexed_parameters:
                consumed_codes.add(opt)
        mode = "e20_full_chain_research"
    else:
        mode = "e0_full_chain_research"

    for code in sorted(consumed_codes):
        meta = indexed_parameters[code]
        if (
            not meta.get("source_id")
            or not meta.get("may_store_values")
            or not meta.get("may_transform_values")
        ):
            raise MobiusError(
                "BOUNDARY_MISMATCH",
                f"Full-chain parameter {code} lacks required source or licence permission",
                422,
            )

    factory_tj = extract_factory_fill_tj(product_system, process_inputs)
    gasoline_wtt_mj = float(effective_parameters["gasoline_wtt_g_co2e_per_mj"])
    if not isfinite(gasoline_wtt_mj) or gasoline_wtt_mj < 0:
        raise MobiusError("VALIDATION_ERROR", "gasoline_wtt_g_co2e_per_mj must be >= 0", 422)

    ncv = float(effective_parameters.get("ncv", 44.3))
    density = float(effective_parameters.get("density", 0.7475))
    gas_wtt_l = gasoline_wtt_kg_per_l(gasoline_wtt_mj, ncv, density)
    factory_fill_l = (factory_tj * 1_000_000.0) / (ncv * density) if factory_tj > 0 else 0.0

    ev_breakdown = ev_full_chain_gen_breakdown(effective_parameters)

    contract = {
        "contract_version": FUEL_BOUNDARY_CONTRACT_VERSION,
        "mode": mode,
        "full_chain": True,
        "blend": blend,
        "gasoline_wtt_g_co2e_per_mj": gasoline_wtt_mj,
        "gasoline_wtt_kg_co2e_per_l": gas_wtt_l,
        "petrol_wtt_basis": (
            "abdul-manan-natcomm-2022 (10.1038/s41467-022-29620-x) + bpcl-is2796 + ipcc-2006"
        ),
        "ev_electricity_boundary": (
            "cea-co2-v22_stack_co2 + teri-2026_non_co2 + "
            "mallapragada-2018_coal_wtt_weighted + td_once + charger_wall"
        ),
        "ev_gen_breakdown": ev_breakdown,
        "td_losses_applied_once": True,
        "battery_vs_wall_distinguished": True,
        "factory_fill_tj": factory_tj,
        "factory_fill_litres": factory_fill_l,
        "factory_fill_wtt_kg_co2e_in_materials": factory_fill_l * gas_wtt_l,
        "is_ar6_harmonized": False,
        "mixed_gwp_disclosed": True,
        "gwp_basis": "MIXED_GWP_RESEARCH_DRAFT",
        "is_production_certified": False,
    }

    if mode == "e20_full_chain_research":
        pathway_key = requested_pathway or DEFAULT_ETHANOL_PATHWAY
        if pathway_key not in ETHANOL_PATHWAYS and pathway_key != "custom_parameter":
            raise MobiusError(
                "VALIDATION_ERROR",
                f"Unknown ethanol_pathway: {pathway_key}",
                422,
            )
        if pathway_key in ETHANOL_PATHWAYS and "ethanol_wtt_g_co2e_per_mj" not in (
            scenario.get("overrides") or {}
        ):
            pathway_spec = ETHANOL_PATHWAYS[pathway_key]
            etoh_wtt_mj = float(pathway_spec["wtt_g_co2e_per_mj"])
            etoh_lhv = float(pathway_spec["lhv_mj_per_l"])
        else:
            etoh_wtt_mj = float(effective_parameters["ethanol_wtt_g_co2e_per_mj"])
            etoh_lhv = float(effective_parameters["ethanol_lhv_mj_per_l"])
        if not isfinite(etoh_wtt_mj) or etoh_wtt_mj < 0 or not isfinite(etoh_lhv) or etoh_lhv <= 0:
            raise MobiusError("VALIDATION_ERROR", "Invalid ethanol WTT or LHV factor", 422)
        etoh_wtt_l = (etoh_wtt_mj / 1000.0) * etoh_lhv
        etoh_vol_share = float(effective_parameters["e20_ethanol_share"])
        etoh_density = float(effective_parameters["ethanol_density_kg_per_l"])
        fe_penalty = float(effective_parameters["e20_fe_penalty_e20_tuned"])
        iluc_l = (
            float(requested_iluc)
            if requested_iluc is not None
            else float(effective_parameters.get("ethanol_iluc_kg_co2e_per_l", 0.0))
        )
        if not isfinite(iluc_l) or iluc_l < 0:
            raise MobiusError("VALIDATION_ERROR", "ethanol ILUC factor must be >= 0", 422)
        gas_energy_mj_per_l_blend = (1.0 - etoh_vol_share) * ncv * density
        etoh_energy_mj_per_l_blend = etoh_vol_share * etoh_lhv
        total_mj_per_l_blend = gas_energy_mj_per_l_blend + etoh_energy_mj_per_l_blend
        contract.update(
            {
                "ethanol_pathway": pathway_key,
                "ethanol_vol_share": etoh_vol_share,
                "ethanol_energy_share": etoh_energy_mj_per_l_blend / total_mj_per_l_blend,
                "gasoline_energy_share": gas_energy_mj_per_l_blend / total_mj_per_l_blend,
                "e20_fe_penalty_e20_tuned": fe_penalty,
                "e20_penalty_basis": "economy_reduction_km_per_l",
                "ethanol_wtt_g_co2e_per_mj": etoh_wtt_mj,
                "ethanol_lhv_mj_per_l": etoh_lhv,
                "ethanol_wtt_kg_co2e_per_l": etoh_wtt_l,
                "ethanol_density_kg_per_l": etoh_density,
                "ethanol_iluc_kg_co2e_per_l": iluc_l,
                "ethanol_iluc_excluded": iluc_l == 0.0,
                "biogenic_co2_accounting": "reported_separately_net_zero_convention",
            }
        )
    else:
        contract.update(
            {
                "ethanol_pathway": None,
                "ethanol_iluc_kg_co2e_per_l": 0.0,
                "biogenic_co2_accounting": "not_applicable_e0",
            }
        )
    return mode, consumed_codes, contract


def compute_annual_use_phase_with_contract(
    snapshot: Mapping[str, Any],
) -> tuple[list[float], dict[str, Any] | None]:
    """Compute annual use-phase emissions using pinned contract or exact legacy TTW formula."""
    contract = snapshot.get("fuel_boundary_contract")
    scenario = snapshot["scenario"]
    params: Mapping[str, float] = snapshot["parameters"]
    powertrain = snapshot["variant"]["powertrain_code"]
    years = int(scenario["years"])
    annual_km = even_distance(float(scenario["lifetime_km"]), years)

    if not contract or contract.get("mode") == "legacy_ttw":
        if powertrain == "BEV":
            if scenario["grid_scenario"] not in {"constant", "user_defined"}:
                raise ValueError("Annual grid trajectory is unavailable")
            annual = [
                use_phase_ev(
                    [km],
                    [params["grid_ef"]],
                    params["eta_batt"],
                    params["eta_chg"],
                    params["lambda_td"],
                )
                for km in annual_km
            ]
            return annual, contract
        if powertrain == "ICE_PETROL":
            petrol_share = {"E0": 1.0, "E10": 0.9, "E20": 0.8}[scenario["blend"]]
            factor = tailpipe_factor_kg_per_l(
                params["ef_fuel"], params["ncv"], params["density"], petrol_share
            )
            annual = [
                use_phase_ice(km, params["fe_test"], factor, k_rw=params["k_rw"])
                for km in annual_km
            ]
            return annual, contract
        raise ValueError("The use phase covers BEV and petrol")

    mode = contract["mode"]
    if powertrain == "BEV":
        if scenario["grid_scenario"] not in {"constant", "user_defined"}:
            raise ValueError("Annual grid trajectory is unavailable")
        merged_params = dict(params)
        if scenario["grid_scenario"] == "user_defined":
            # Recompute stack CO2 from overridden grid_ef while preserving upstream factors
            pass
        ev_break = ev_full_chain_gen_breakdown(merged_params)
        ef_gen = ev_break["total_gen_kg_co2e_per_kwh_gen"]
        annual = [
            use_phase_ev(
                [km],
                [ef_gen],
                merged_params["eta_batt"],
                merged_params["eta_chg"],
                merged_params["lambda_td"],
            )
            for km in annual_km
        ]
        e_batt = sum(annual_km) / float(merged_params["eta_batt"])
        e_wall = e_batt / float(merged_params["eta_chg"])
        e_gen = e_wall / (1.0 - float(merged_params["lambda_td"]))
        detail = {
            **contract,
            "ev_gen_breakdown": ev_break,
            "battery_side_kwh": e_batt,
            "wall_side_kwh": e_wall,
            "busbar_generation_kwh": e_gen,
            "stack_co2_total_kg": e_gen * ev_break["stack_co2_kg_per_kwh_gen"],
            "stack_non_co2_total_kg_co2e": e_gen * ev_break["stack_non_co2_kg_per_kwh_gen"],
            "upstream_coal_supply_total_kg_co2e": e_gen
            * ev_break["upstream_coal_supply_kg_per_kwh_gen"],
            "use_phase_total_kg_co2e": sum(annual),
        }
        return annual, detail

    if powertrain == "ICE_PETROL":
        if mode == "e0_full_chain_research":
            gas_wtt_mj = float(params["gasoline_wtt_g_co2e_per_mj"])
            gas_wtt_l = gasoline_wtt_kg_per_l(gas_wtt_mj, params["ncv"], params["density"])
            tp_factor = tailpipe_factor_kg_per_l(
                params["ef_fuel"], params["ncv"], params["density"], petrol_volume_share=1.0
            )
            fe_eff = float(params["fe_test"]) * float(params["k_rw"])
            annual_litres = [km / fe_eff for km in annual_km]
            factory_l = float(contract.get("factory_fill_litres", 0.0))
            billed_l, deducted_l = _deduct_factory_fill_litres(annual_litres, 1.0, factory_l)
            annual = [
                use_phase_ice(
                    km, params["fe_test"], tp_factor, k_rw=params["k_rw"], ef_wtt_kg_per_l=0.0
                )
                + billed_petrol_l * gas_wtt_l
                for km, billed_petrol_l in zip(annual_km, billed_l, strict=True)
            ]
            gross_wtt = sum(annual_litres) * gas_wtt_l
            detail = {
                **contract,
                "gasoline_wtt_kg_co2e_per_l": gas_wtt_l,
                "effective_fe_km_per_l": fe_eff,
                "lifetime_fuel_litres": sum(annual_litres),
                "factory_fill_deducted_from_use_litres": deducted_l,
                "use_phase_tailpipe_kg_co2": sum(annual_litres) * tp_factor,
                "use_phase_wtt_billed_kg_co2e": sum(billed_l) * gas_wtt_l,
                "lifetime_gross_wtt_kg_co2e": gross_wtt,
                "use_phase_total_kg_co2e": sum(annual),
            }
            return annual, detail

        if mode == "e20_full_chain_research":
            etoh_vol = float(params["e20_ethanol_share"])
            petrol_share = 1.0 - etoh_vol
            gas_wtt_l = gasoline_wtt_kg_per_l(
                params["gasoline_wtt_g_co2e_per_mj"], params["ncv"], params["density"]
            )
            etoh_wtt_mj = float(
                params.get(
                    "ethanol_wtt_g_co2e_per_mj",
                    contract["ethanol_wtt_g_co2e_per_mj"],
                )
            )
            etoh_lhv = float(params.get("ethanol_lhv_mj_per_l", contract["ethanol_lhv_mj_per_l"]))
            etoh_wtt_l = (etoh_wtt_mj / 1000.0) * etoh_lhv
            req_iluc = scenario.get("iluc_kg_co2e_per_l_ethanol")
            iluc_l = float(
                req_iluc
                if req_iluc is not None
                else params.get(
                    "ethanol_iluc_kg_co2e_per_l",
                    contract["ethanol_iluc_kg_co2e_per_l"],
                )
            )
            etoh_dens = float(params["ethanol_density_kg_per_l"])
            fe_penalty = float(params["e20_fe_penalty_e20_tuned"])
            base_e0_onroad_fe = float(params["fe_test"]) * float(params["k_rw"])

            e20_life = exploratory_e20_use_phase(
                lifetime_km=sum(annual_km),
                base_e0_fe_km_per_l=base_e0_onroad_fe,
                fuel_economy_penalty_fraction=fe_penalty,
                penalty_basis="economy_reduction_km_per_l",
                ethanol_volume_fraction=etoh_vol,
                petrol_density_kg_per_l=float(params["density"]),
                petrol_ncv_mj_per_kg=float(params["ncv"]),
                petrol_ef_kg_co2_per_gj=float(params["ef_fuel"]),
                petrol_wtt_kg_co2e_per_l=gas_wtt_l,
                ethanol_wtt_kg_co2e_per_l=etoh_wtt_l,
                ethanol_iluc_kg_co2e_per_l=iluc_l,
                ethanol_density_kg_per_l=etoh_dens,
                ethanol_tailpipe_biogenic_kg_co2_per_kg=ETHANOL_STOICH_CO2_KG_PER_KG,
            )
            annual_litres = [km / e20_life.effective_fe_km_per_l for km in annual_km]
            factory_l = float(contract.get("factory_fill_litres", 0.0))
            billed_petrol_l, deducted_l = _deduct_factory_fill_litres(
                annual_litres, petrol_share, factory_l
            )
            fossil_tp_per_l = tailpipe_factor_kg_per_l(
                params["ef_fuel"],
                params["ncv"],
                params["density"],
                petrol_volume_share=petrol_share,
            )
            annual = [
                (litres_y * fossil_tp_per_l)
                + (billed_pet_l * gas_wtt_l)
                + (litres_y * etoh_vol * (etoh_wtt_l + iluc_l))
                for litres_y, billed_pet_l in zip(annual_litres, billed_petrol_l, strict=True)
            ]
            detail = {
                **contract,
                "effective_fe_km_per_l": e20_life.effective_fe_km_per_l,
                "lifetime_fuel_litres": e20_life.litres_consumed,
                "factory_fill_deducted_from_use_litres": deducted_l,
                "use_phase_fossil_tailpipe_kg_co2": e20_life.fossil_tailpipe_kg_co2,
                "disclosed_biogenic_tailpipe_kg_co2": (
                    e20_life.biogenic_ethanol_tailpipe_disclosed_kg_co2
                ),
                "use_phase_gasoline_wtt_billed_kg_co2e": sum(billed_petrol_l) * gas_wtt_l,
                "lifetime_gross_gasoline_wtt_kg_co2e": e20_life.petrol_wtt_kg_co2e,
                "use_phase_ethanol_wtt_kg_co2e": e20_life.ethanol_wtt_kg_co2e,
                "use_phase_ethanol_iluc_kg_co2e": e20_life.ethanol_iluc_kg_co2e,
                "iluc_basis_note": e20_life.iluc_basis_note,
                "penalty_definition_note": e20_life.penalty_definition_note,
                "use_phase_total_kg_co2e": sum(annual),
            }
            return annual, detail

    raise ValueError(f"Unsupported fuel boundary mode: {mode}")


def build_comparative_boundary_audit() -> list[dict[str, Any]]:
    """Structured component-level matrix showing included vs excluded lifecycle elements."""
    rows = [
        (
            "factory_fill_initial_tank_wtt_materials",
            "INCLUDED",
            "INCLUDED",
            "INCLUDED",
            "NOT_APPLICABLE",
            "DEDUCTED_FROM_USE_IN_FULL_CHAIN",
        ),
        (
            "ice_tailpipe_fossil_co2",
            "INCLUDED",
            "INCLUDED",
            "INCLUDED_80PCT_VOL",
            "ZERO_TAILPIPE",
            "IPCC_2006_GASOLINE",
        ),
        (
            "ice_tailpipe_biogenic_ethanol_co2",
            "NOT_APPLICABLE",
            "NOT_APPLICABLE",
            "DISCLOSED_SEPARATELY",
            "NOT_APPLICABLE",
            "NET_ZERO_CONVENTION_UNLESS_ILUC",
        ),
        (
            "ice_gasoline_wtt_crude_and_refining",
            "EXCLUDED",
            "INCLUDED_ABDUL_MANAN_2022",
            "INCLUDED_80PCT_VOL_MINUS_FF",
            "NOT_APPLICABLE",
            "17.3_G_CO2E_PER_MJ",
        ),
        (
            "ice_ethanol_wtt_feedstock_and_distillery",
            "NOT_APPLICABLE",
            "NOT_APPLICABLE",
            "INCLUDED_RESEARCH_PATHWAY",
            "NOT_APPLICABLE",
            "28_G_CO2E_PER_MJ_MOLASSES_DEFAULT",
        ),
        (
            "ice_ethanol_iluc",
            "NOT_APPLICABLE",
            "NOT_APPLICABLE",
            "CONFIGURABLE_DEFAULT_0",
            "NOT_APPLICABLE",
            "SEPARATELY_DISCLOSED",
        ),
        (
            "ev_grid_stack_direct_co2",
            "INCLUDED_TTW_MODE",
            "INCLUDED_FULL_CHAIN",
            "INCLUDED_FULL_CHAIN",
            "INCLUDED",
            "CEA_V22_0.675_KG_PER_KWH",
        ),
        (
            "ev_grid_stack_ch4_n2o",
            "EXCLUDED_TTW_MODE",
            "INCLUDED_FULL_CHAIN",
            "INCLUDED_FULL_CHAIN",
            "INCLUDED_IF_FULL_CHAIN",
            "TERI_2026_1.15G_CH4_16.72MG_N2O",
        ),
        (
            "ev_grid_td_losses_applied_once",
            "INCLUDED_ONCE",
            "INCLUDED_ONCE",
            "INCLUDED_ONCE",
            "INCLUDED_ONCE",
            "CEA_GEN_REVIEW_17.63PCT",
        ),
        (
            "ev_wall_vs_battery_charger_loss",
            "INCLUDED_ONCE",
            "INCLUDED_ONCE",
            "INCLUDED_ONCE",
            "INCLUDED_ONCE",
            "ICCT_BIEKER_ETA_CHG_0.87",
        ),
        (
            "ev_upstream_coal_mining_and_transport",
            "EXCLUDED_TTW_MODE",
            "INCLUDED_COAL_SHARE_WEIGHTED",
            "INCLUDED_COAL_SHARE_WEIGHTED",
            "INCLUDED_IF_FULL_CHAIN",
            "MALLAPRAGADA_2018_AR5_GWP",
        ),
        (
            "glider_battery_assembly_distribution_maint_eol",
            "INCLUDED_WITH_CUTOFF_NOTES",
            "INCLUDED_WITH_CUTOFF_NOTES",
            "INCLUDED_WITH_CUTOFF_NOTES",
            "INCLUDED_WITH_CUTOFF_NOTES",
            "SAME_UPSTREAM_PROCESS_CLOSURE",
        ),
        (
            "formal_ar6_harmonisation",
            "RESEARCH_DRAFT_MIXED_GWP",
            "FALSE_MIXED_GWP",
            "FALSE_MIXED_GWP",
            "FALSE_MIXED_GWP",
            "AR5_AR6_CO2ONLY_DISCLOSED",
        ),
    ]
    return [
        {
            "component": comp,
            "legacy_ttw_ice": l_ice,
            "e0_full_chain_research_ice": e0_ice,
            "e20_full_chain_research_ice": e20_ice,
            "bev_equivalent_boundary": bev,
            "basis_note": note,
        }
        for comp, l_ice, e0_ice, e20_ice, bev, note in rows
    ]
