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

import tomllib
from collections.abc import Mapping, Sequence
from math import isfinite
from pathlib import Path
from typing import Any, Literal

from app.calc.research_scenarios import exploratory_e20_use_phase
from app.calc.use_phase import (
    even_distance,
    tailpipe_factor_kg_per_l,
    use_phase_cng,
    use_phase_ev,
    use_phase_fcev,
    use_phase_ice,
    use_phase_phev,
)
from app.errors import MobiusError

FUEL_BOUNDARY_CONTRACT_VERSION = "mobius.fuel_boundary.v1"

FuelBoundaryMode = Literal[
    "legacy_ttw",
    "e0_full_chain_research",
    "e20_full_chain_research",
]
Ar6Edition = Literal["2021", "errata_2025"]
GridCh4BoundaryMode = Literal["full_overlap_disclosed", "exclude_unverified_grid_ch4"]

CHARACTERISATION_TOML_PATH = (
    Path(__file__).resolve().parents[1] / "engine" / "characterisation.toml"
)
AR6_EDITION_METHOD_NAMES: dict[Ar6Edition, str] = {
    "2021": "IPCC-AR6-GWP100-2021",
    "errata_2025": "IPCC-AR6-GWP100-ERRATA-2025",
}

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
E0_FULL_CHAIN_DIESEL_PARAMS: tuple[str, ...] = ("research-canonical-diesel-wtt-co2e",)
E20_EXTRA_ICE_PARAMS: tuple[str, ...] = (
    "e20_ethanol_share",
    "e20_fe_penalty_e20_tuned",
    "ethanol_wtt_g_co2e_per_mj",
    "ethanol_lhv_mj_per_l",
    "ethanol_density_kg_per_l",
)
E20_OPTIONAL_ICE_PARAMS: tuple[str, ...] = ("ethanol_iluc_kg_co2e_per_l",)

# These are the only powertrains with complete, currently sourced internal-research WTW
# pathways. Other fuels need their own source-backed upstream factors and cannot reuse gasoline.
FULL_CHAIN_SUPPORTED_POWERTRAINS = frozenset(
    {"BEV", "ICE_PETROL", "ICE_DIESEL", "HEV", "FFV", "PHEV"}
)
E20_SUPPORTED_POWERTRAINS = frozenset({"BEV", "ICE_PETROL"})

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
        "is_representative_2026_india_mix": False,
        "feedstock_coverage_note": (
            "Molasses-only pathway; ESY 2025-26 India ethanol supply is ~2/3 grain "
            "(~45% maize), for which no sourced India grain ethanol LCA is registered."
        ),
    },
    "desnz_bioethanol_benchmark_2025": {
        "label": "UK DESNZ 2025 generic bioethanol WTT benchmark (sensitivity proxy)",
        "source_citation": "desnz-ghg-conversion-factors-2025",
        "wtt_g_co2e_per_mj": 28.909,
        "lhv_mj_per_l": 21.279,
        "biogenic_accounting": "Biogenic tailpipe CO2 disclosed separately; net-zero convention",
        "iluc_included_in_wtt": False,
        "is_representative_2026_india_mix": False,
        "feedstock_coverage_note": (
            "UK DESNZ 2025 bioethanol sensitivity benchmark; not Indian grain/molasses blend."
        ),
    },
}

DEFAULT_ETHANOL_PATHWAY = "sugarcane_molasses_agarwal_2025"


def load_ar6_gwp_factors(
    ar6_edition: Ar6Edition = "2021",
    characterisation_set: Mapping[str, Any] | None = None,
    *,
    path: Path = CHARACTERISATION_TOML_PATH,
) -> tuple[float, float, Ar6Edition]:
    """Read CH4 (fossil) and N2O GWP100 factors from a pinned factor set or characterisation.toml.

    Preserves exact historical 2021 Table 7.15 behaviour (29.8 / 273) when pinned snapshots only
    contain co2_fossil_air/ghg_co2e_air, while supporting the 7 October 2025 errata edition
    (28.1 / 267) without hardcoding GWP multipliers in this module.
    """
    if characterisation_set is not None:
        factors = characterisation_set.get("factors")
        if isinstance(factors, Mapping):
            ch4_entry = factors.get("ch4_fossil_air")
            n2o_entry = factors.get("n2o_air")
            if isinstance(ch4_entry, Mapping) and isinstance(n2o_entry, Mapping):
                ch4_val = float(ch4_entry.get("value", ch4_entry.get("factor")))
                n2o_val = float(n2o_entry.get("value", n2o_entry.get("factor")))
                ver_str = str(characterisation_set.get("version") or "")
                inferred_ed: Ar6Edition = (
                    "errata_2025"
                    if "2025" in ver_str.lower() or "errata" in ver_str.lower()
                    else ar6_edition
                )
                return ch4_val, n2o_val, inferred_ed
        ver_str = str(characterisation_set.get("version") or "")
        if (
            "7 october 2025 errata" in ver_str.lower()
            or "errata-2025" in str(characterisation_set.get("method") or "").lower()
        ):
            ar6_edition = "errata_2025"

    if ar6_edition not in AR6_EDITION_METHOD_NAMES:
        raise ValueError(f"Unsupported ar6_edition: {ar6_edition!r}")
    method_name = AR6_EDITION_METHOD_NAMES[ar6_edition]
    cfg = tomllib.loads(path.read_text(encoding="utf-8"))
    method_cfg = cfg["methods"][method_name]
    toml_factors = method_cfg["factors"]
    return (
        float(toml_factors["ch4_fossil_air"]["factor"]),
        float(toml_factors["n2o_air"]["factor"]),
        ar6_edition,
    )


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
    *,
    powertrain_code: str = "ICE_PETROL",
) -> float:
    """Read initial factory-fill fuel energy (TJ) included in vehicle materials."""
    if powertrain_code == "ICE_DIESEL":
        factory_codes = {"abdul-manan-india-diesel-wtt"}
    elif powertrain_code in {"ICE_PETROL", "HEV", "FFV", "PHEV"}:
        factory_codes = {"abdul-manan-india-gasoline-wtt"}
    else:
        return 0.0
    if product_system:
        for proc in product_system.get("processes") or []:
            if proc.get("stage") is not None:
                continue
            for item in proc.get("inputs") or []:
                if (
                    item.get("provider") in factory_codes
                    or item.get("flow") in factory_codes
                ):
                    amt = float(item.get("amount") or 0.0)
                    unit = str(item.get("unit") or "TJ")
                    if unit == "TJ" and amt > 0:
                        return amt
                    if unit == "MJ" and amt > 0:
                        return amt / 1_000_000.0
    if process_inputs:
        for item in process_inputs:
            if (
                item.get("process_code") in factory_codes
                or item.get("flow_code") in factory_codes
            ):
                amt = float(item.get("amount") or 0.0)
                unit = str(item.get("unit") or "TJ")
                if unit == "TJ" and amt > 0:
                    return amt
                if unit == "MJ" and amt > 0:
                    return amt / 1_000_000.0
    return 0.0


def ev_full_chain_gen_breakdown(
    params: Mapping[str, float],
    *,
    ar6_edition: Ar6Edition = "2021",
    characterisation_set: Mapping[str, Any] | None = None,
    ch4_gwp100: float | None = None,
    n2o_gwp100: float | None = None,
    grid_ch4_boundary_mode: GridCh4BoundaryMode = "full_overlap_disclosed",
) -> dict[str, Any]:
    """Compute busbar (pre-T&D) EV electricity intensity components in kg CO2e/kWh_gen.

    Note on grid CH4 boundary: TERI (2026, PDF p.59) adapts 1.15 g CH4/kWh and 16.72 mg
    N2O/kWh from Shet & Moholkar (2025, GREET coal-supply + generation model). Combining
    this 1.15 g CH4/kWh directly with Mallapragada et al. (2018) ``coal_mining_ch4_per_mwh``
    introduces an unresolved coal-mining methane overlap of up to
    ``grid_ch4_per_kwh * ch4_gwp100 / 1000`` kg CO2e/kWh_gen. The default mode preserves and
    discloses that overlap explicitly without fabricating a stack-only CH4 factor; callers
    may also select ``grid_ch4_boundary_mode='exclude_unverified_grid_ch4'`` for sensitivity.
    """
    if grid_ch4_boundary_mode not in {"full_overlap_disclosed", "exclude_unverified_grid_ch4"}:
        raise ValueError(f"Unsupported grid_ch4_boundary_mode: {grid_ch4_boundary_mode!r}")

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

    toml_ch4_gwp, toml_n2o_gwp, resolved_edition = load_ar6_gwp_factors(
        ar6_edition=ar6_edition, characterisation_set=characterisation_set
    )
    ch4_gwp = _finite_nonneg(ch4_gwp100, "ch4_gwp100") if ch4_gwp100 is not None else toml_ch4_gwp
    n2o_gwp = _finite_nonneg(n2o_gwp100, "n2o_gwp100") if n2o_gwp100 is not None else toml_n2o_gwp

    overlap_detected = ch4_g > 0.0 and coal_ch4_mwh > 0.0 and coal_share > 0.0
    provisional_overlap_kg_per_kwh = (ch4_g * ch4_gwp / 1000.0) if overlap_detected else 0.0
    effective_ch4_g = 0.0 if grid_ch4_boundary_mode == "exclude_unverified_grid_ch4" else ch4_g

    stack_non_co2 = (effective_ch4_g * ch4_gwp / 1000.0) + (n2o_mg * n2o_gwp / 1_000_000.0)
    upstream_coal = ((coal_ch4_mwh + coal_tx_mwh) / 1000.0) * coal_share
    total_gen = grid_ef + stack_non_co2 + upstream_coal
    return {
        "stack_co2_kg_per_kwh_gen": grid_ef,
        "stack_non_co2_kg_per_kwh_gen": stack_non_co2,
        "upstream_coal_supply_kg_per_kwh_gen": upstream_coal,
        "grid_coal_share": coal_share,
        "total_gen_kg_co2e_per_kwh_gen": total_gen,
        "ar6_edition": resolved_edition,
        "ch4_gwp100_used": ch4_gwp,
        "n2o_gwp100_used": n2o_gwp,
        "grid_ch4_boundary_mode": grid_ch4_boundary_mode,
        "grid_ch4_excluded_due_to_overlap": grid_ch4_boundary_mode == "exclude_unverified_grid_ch4",
        "grid_ch4_coal_mining_overlap_unresolved": overlap_detected,
        "provisional_grid_ch4_overlap_kg_per_kwh_gen": provisional_overlap_kg_per_kwh,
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
    characterisation_set: Mapping[str, Any] | None = None,
    synthetic: bool = False,
    allow_internal_research: bool = False,
) -> tuple[FuelBoundaryMode, set[str], dict[str, Any]]:
    """Resolve and validate the explicit fuel-cycle boundary contract before queueing."""
    full_chain = bool(scenario.get("full_chain", False))
    blend = str(scenario.get("blend", "E0"))
    requested_mode = scenario.get("fuel_boundary_mode")
    requested_pathway = scenario.get("ethanol_pathway")
    requested_iluc = scenario.get("iluc_kg_co2e_per_l_ethanol")
    requested_ar6_edition: Ar6Edition = scenario.get("ar6_edition") or "2021"
    requested_grid_ch4_mode: GridCh4BoundaryMode = (
        scenario.get("grid_ch4_boundary_mode") or "full_overlap_disclosed"
    )
    requested_fe_penalty_basis = scenario.get("e20_fe_penalty_basis") or "e20_calibrated"

    if requested_ar6_edition not in AR6_EDITION_METHOD_NAMES:
        raise MobiusError(
            "VALIDATION_ERROR", f"Unsupported ar6_edition: {requested_ar6_edition!r}", 422
        )
    if requested_grid_ch4_mode not in {"full_overlap_disclosed", "exclude_unverified_grid_ch4"}:
        raise MobiusError(
            "VALIDATION_ERROR",
            f"Unsupported grid_ch4_boundary_mode: {requested_grid_ch4_mode!r}",
            422,
        )
    if requested_fe_penalty_basis not in {"e20_calibrated", "e10_uncalibrated"}:
        raise MobiusError(
            "VALIDATION_ERROR",
            f"Unsupported e20_fe_penalty_basis: {requested_fe_penalty_basis!r}",
            422,
        )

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
        if (
            not synthetic
            and powertrain_code in {"ICE_PETROL", "HEV", "FFV", "PHEV"}
            and blend != "E0"
        ):
            raise MobiusError(
                "SOURCE_REQUIRED",
                "Fuel-economy blend basis and E20 penalty are unverified for this powertrain",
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
            if extract_factory_fill_tj(
                product_system, process_inputs, powertrain_code=powertrain_code
            ) > 0
            else "ttw_only",
            "ev_electricity_boundary": "grid_direct_co2_with_td_and_wall_charger",
            "td_losses_applied_once": True,
            "battery_vs_wall_distinguished": True,
            "factory_fill_tj": extract_factory_fill_tj(
                product_system, process_inputs, powertrain_code=powertrain_code
            ),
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

    if powertrain_code not in FULL_CHAIN_SUPPORTED_POWERTRAINS:
        if powertrain_code == "CNG":
            msg = (
                "Full-chain upstream (WTT) factors for CNG (methane leakage, compression, and "
                "city-gas distribution) are not qualified separately from the ICCT 2024 WTW "
                "benchmark; turn off full chain to evaluate CNG tank-to-wheel."
            )
        elif powertrain_code == "FCEV":
            msg = (
                "Full-chain comparative mode is not applicable to FCEV (FCEV already models "
                "hydrogen WTT via h2_wtt_kg_co2e_per_kg with zero tailpipe CO2); turn off full "
                "chain and select a hydrogen pathway."
            )
        elif powertrain_code == "LPG":
            msg = (
                "Full-chain upstream (WTT) factors for LPG are not qualified in this dataset; "
                "turn off full chain to evaluate LPG tank-to-wheel."
            )
        else:
            msg = f"Full-chain upstream factors are not qualified for {powertrain_code}"
        raise MobiusError("SOURCE_REQUIRED", msg, 409)

    if blend == "E10":
        raise MobiusError(
            "SOURCE_REQUIRED",
            "Fuel-economy blend basis and E20 penalty are unverified",
            409,
        )

    if blend == "E20" and powertrain_code not in E20_SUPPORTED_POWERTRAINS:
        raise MobiusError(
            "SOURCE_REQUIRED",
            f"E20 full-chain use-phase factors are not qualified for {powertrain_code}",
            409,
        )

    # Require bilateral qualifications: fuel WTT alone never qualifies full-chain.
    fuel_wtt_params = (
        E0_FULL_CHAIN_DIESEL_PARAMS
        if powertrain_code == "ICE_DIESEL"
        else E0_FULL_CHAIN_ICE_PARAMS
    )
    required_bilateral = set(E0_FULL_CHAIN_EV_PARAMS) | set(fuel_wtt_params)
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
        if requested_fe_penalty_basis == "e10_uncalibrated":
            if "e20_fe_penalty_e10_tuned" not in indexed_parameters:
                raise MobiusError(
                    "SOURCE_REQUIRED",
                    "E10-calibrated E20 fuel-economy penalty parameter is missing",
                    409,
                )
            consumed_codes.add("e20_fe_penalty_e10_tuned")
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

    factory_tj = extract_factory_fill_tj(
        product_system, process_inputs, powertrain_code=powertrain_code
    )
    if powertrain_code == "ICE_DIESEL":
        diesel_wtt_tj = float(effective_parameters["research-canonical-diesel-wtt-co2e"])
        if not isfinite(diesel_wtt_tj) or diesel_wtt_tj < 0:
            raise MobiusError(
                "VALIDATION_ERROR", "research-canonical-diesel-wtt-co2e must be >= 0", 422
            )
        ncv = float(effective_parameters.get("ncv", 43.0))
        density = float(effective_parameters.get("density", 0.8275))
        diesel_wtt_l = (diesel_wtt_tj / 1_000_000.0) * ncv * density
        factory_fill_l = (factory_tj * 1_000_000.0) / (ncv * density) if factory_tj > 0 else 0.0
        gasoline_wtt_mj = 0.0
        gas_wtt_l = 0.0
        fuel_fill_wtt_total = factory_fill_l * diesel_wtt_l
    else:
        gasoline_wtt_mj = float(effective_parameters["gasoline_wtt_g_co2e_per_mj"])
        if not isfinite(gasoline_wtt_mj) or gasoline_wtt_mj < 0:
            raise MobiusError("VALIDATION_ERROR", "gasoline_wtt_g_co2e_per_mj must be >= 0", 422)
        ncv = float(effective_parameters.get("ncv", 44.3))
        density = float(effective_parameters.get("density", 0.7475))
        gas_wtt_l = gasoline_wtt_kg_per_l(gasoline_wtt_mj, ncv, density)
        factory_fill_l = (factory_tj * 1_000_000.0) / (ncv * density) if factory_tj > 0 else 0.0
        diesel_wtt_tj = 0.0
        diesel_wtt_l = 0.0
        fuel_fill_wtt_total = factory_fill_l * gas_wtt_l

    ev_breakdown = ev_full_chain_gen_breakdown(
        effective_parameters,
        ar6_edition=requested_ar6_edition,
        characterisation_set=characterisation_set,
        grid_ch4_boundary_mode=requested_grid_ch4_mode,
    )

    contract = {
        "contract_version": FUEL_BOUNDARY_CONTRACT_VERSION,
        "mode": mode,
        "full_chain": True,
        "blend": blend,
        "ar6_edition": ev_breakdown["ar6_edition"],
        "grid_ch4_boundary_mode": requested_grid_ch4_mode,
        "grid_ch4_coal_mining_overlap_unresolved": ev_breakdown[
            "grid_ch4_coal_mining_overlap_unresolved"
        ],
        "gasoline_wtt_g_co2e_per_mj": gasoline_wtt_mj,
        "gasoline_wtt_kg_co2e_per_l": gas_wtt_l,
        "diesel_wtt_kg_co2e_per_tj": diesel_wtt_tj,
        "diesel_wtt_kg_co2e_per_l": diesel_wtt_l,
        "fuel_wtt_basis": (
            "abdul-manan-natcomm-2022 (10.1038/s41467-022-29620-x) + hpcl-ms-hsd-bs6 + ghgpi-2016"
            if powertrain_code == "ICE_DIESEL"
            else "abdul-manan-natcomm-2022 (10.1038/s41467-022-29620-x) + bpcl-is2796 + ipcc-2006"
        ),
        "petrol_wtt_basis": (
            None
            if powertrain_code == "ICE_DIESEL"
            else "abdul-manan-natcomm-2022 (10.1038/s41467-022-29620-x) + bpcl-is2796 + ipcc-2006"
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
        "factory_fill_wtt_kg_co2e_in_materials": fuel_fill_wtt_total,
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
        overrides_map = scenario.get("overrides") or {}
        if (
            requested_fe_penalty_basis == "e10_uncalibrated"
            and "e20_fe_penalty_e20_tuned" not in overrides_map
        ):
            fe_penalty = float(effective_parameters["e20_fe_penalty_e10_tuned"])
        else:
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
        pathway_meta = ETHANOL_PATHWAYS.get(pathway_key) or {}
        contract.update(
            {
                "ethanol_pathway": pathway_key,
                "is_representative_2026_india_mix": bool(
                    pathway_meta.get("is_representative_2026_india_mix", False)
                ),
                "ethanol_vol_share": etoh_vol_share,
                "ethanol_energy_share": etoh_energy_mj_per_l_blend / total_mj_per_l_blend,
                "gasoline_energy_share": gas_energy_mj_per_l_blend / total_mj_per_l_blend,
                "e20_fe_penalty_e20_tuned": fe_penalty,
                "e20_fe_penalty_basis": requested_fe_penalty_basis,
                "e20_fe_penalty_applied": fe_penalty,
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


GRID_DECLINE_RATES: dict[str, float] = {
    "constant": 0.0,
    "switch_to_renewables": 0.03,
    "high_ambition": 0.06,
    "user_defined": 0.0,
}


GRID_TRAJECTORY_VERSION = "grid-trajectory-v1"


def _validated_grid_rate(grid_scenario: str, pinned_rate: float | None = None) -> float:
    if grid_scenario not in GRID_DECLINE_RATES:
        raise ValueError(f"Unsupported grid_scenario: {grid_scenario!r}")
    rate = GRID_DECLINE_RATES[grid_scenario] if pinned_rate is None else float(pinned_rate)
    if not isfinite(rate) or not 0 <= rate < 1:
        raise ValueError("Grid annual decline rate must be finite and in [0, 1)")
    if grid_scenario in {"constant", "user_defined"} and rate != 0:
        raise ValueError("Constant or user-defined grid cannot have an annual decline")
    return rate


def grid_trajectory_settings(snapshot: Mapping[str, Any]) -> tuple[str, float]:
    """Resolve a historical default or validate the immutable pinned trajectory."""
    scenario = snapshot["scenario"]
    grid = str(scenario.get("grid_scenario") or "constant")
    pin = snapshot.get("grid_trajectory")
    if pin is None:
        return grid, _validated_grid_rate(grid)
    if not isinstance(pin, Mapping) or pin.get("version") != GRID_TRAJECTORY_VERSION:
        raise ValueError("Unsupported pinned grid trajectory version")
    if pin.get("grid_scenario") != grid or "annual_decline_rate" not in pin:
        raise ValueError("Pinned grid trajectory does not match the scenario")
    rate = pin["annual_decline_rate"]
    if isinstance(rate, bool) or not isinstance(rate, (int, float)):
        raise ValueError("Pinned grid annual decline rate must be numeric")
    return grid, _validated_grid_rate(grid, float(rate))


def grid_ef_series(
    base_grid_ef: float,
    grid_scenario: str,
    years: int,
    *,
    pinned_rate: float | None = None,
) -> list[float]:
    """Compute annual grid emission factors using compounded annual decline."""
    rate = _validated_grid_rate(grid_scenario, pinned_rate)
    base = float(base_grid_ef)
    if not isfinite(base) or base < 0 or years < 1:
        raise ValueError("Grid emission factor and lifetime must be physically valid")
    return [base * ((1.0 - rate) ** year_idx) for year_idx in range(years)]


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
    grid_scenario, eff_rate = grid_trajectory_settings(snapshot)

    if not contract or contract.get("mode") == "legacy_ttw":
        if powertrain == "BEV":
            grid_series = grid_ef_series(
                params["grid_ef"], grid_scenario, years, pinned_rate=eff_rate
            )
            annual = [
                use_phase_ev(
                    [km],
                    [grid_ef_y],
                    params["eta_batt"],
                    params["eta_chg"],
                    params["lambda_td"],
                )
                for km, grid_ef_y in zip(annual_km, grid_series, strict=True)
            ]
            return annual, contract
        if powertrain in {"ICE_PETROL", "HEV", "FFV"}:
            petrol_share = {"E0": 1.0, "E10": 0.9, "E20": 0.8}[scenario["blend"]]
            factor = tailpipe_factor_kg_per_l(
                params["ef_fuel"], params["ncv"], params["density"], petrol_share
            )
            annual = [
                use_phase_ice(km, params["fe_test"], factor, k_rw=params["k_rw"])
                for km in annual_km
            ]
            return annual, contract
        if powertrain == "CNG":
            annual = [
                use_phase_cng(
                    km,
                    params["fe_test"],
                    params["ef_fuel"],
                    params["ncv"],
                    k_rw=params["k_rw"],
                )
                for km in annual_km
            ]
            return annual, contract
        if powertrain in {"ICE_DIESEL", "LPG"}:
            density = params["density"]
            factor = tailpipe_factor_kg_per_l(params["ef_fuel"], params["ncv"], density, 1.0)
            annual = [
                use_phase_ice(km, params["fe_test"], factor, k_rw=params["k_rw"])
                for km in annual_km
            ]
            return annual, contract
        if powertrain == "PHEV":
            grid_series = grid_ef_series(
                params["grid_ef"], grid_scenario, len(annual_km), pinned_rate=eff_rate
            )
            petrol_share = {"E0": 1.0, "E10": 0.9, "E20": 0.8}[scenario.get("blend", "E0")]
            factor = tailpipe_factor_kg_per_l(
                params["ef_fuel"], params["ncv"], params["density"], petrol_share
            )
            annual = use_phase_phev(
                annual_km,
                grid_series,
                params["eta_batt"],
                params["eta_chg"],
                params["lambda_td"],
                params["fe_test"],
                factor,
                params["uf_ev"],
                k_rw=params["k_rw"],
            )
            return annual, contract
        if powertrain == "FCEV":
            h2_wtt = params.get("h2_wtt_kg_co2e_per_kg")
            annual = [
                use_phase_fcev(km, params["fe_test"], h2_wtt, k_rw=params["k_rw"])
                for km in annual_km
            ]
            return annual, contract
        raise ValueError(f"Unsupported powertrain for use phase: {powertrain!r}")

    mode = contract["mode"]
    if powertrain == "BEV":
        merged_params = dict(params)
        if grid_scenario == "user_defined":
            # Recompute stack CO2 from overridden grid_ef while preserving upstream factors
            pass
        ev_break = ev_full_chain_gen_breakdown(
            merged_params,
            ar6_edition=contract.get("ar6_edition") or scenario.get("ar6_edition") or "2021",
            characterisation_set=snapshot.get("characterisation_set"),
            grid_ch4_boundary_mode=(
                contract.get("grid_ch4_boundary_mode")
                or scenario.get("grid_ch4_boundary_mode")
                or "full_overlap_disclosed"
            ),
        )
        ef_gen = ev_break["total_gen_kg_co2e_per_kwh_gen"]
        grid_series = grid_ef_series(
            ef_gen, grid_scenario, years, pinned_rate=eff_rate
        )
        annual = [
            use_phase_ev(
                [km],
                [ef_gen_y],
                merged_params["eta_batt"],
                merged_params["eta_chg"],
                merged_params["lambda_td"],
            )
            for km, ef_gen_y in zip(annual_km, grid_series, strict=True)
        ]
        e_batt = sum(annual_km) / float(merged_params["eta_batt"])
        e_wall = e_batt / float(merged_params["eta_chg"])
        e_gen = e_wall / (1.0 - float(merged_params["lambda_td"]))
        e_gen_by_year = [
            (km / float(merged_params["eta_batt"]))
            / float(merged_params["eta_chg"])
            / (1.0 - float(merged_params["lambda_td"]))
            for km in annual_km
        ]
        weighted_e_gen = sum(
            e_gen_y * ((1.0 - eff_rate) ** year_idx)
            for year_idx, e_gen_y in enumerate(e_gen_by_year)
        )
        detail = {
            **contract,
            "ev_gen_breakdown": ev_break,
            "grid_scenario": grid_scenario,
            "grid_annual_decline_rate": eff_rate,
            "battery_side_kwh": e_batt,
            "wall_side_kwh": e_wall,
            "busbar_generation_kwh": e_gen,
            "stack_co2_total_kg": weighted_e_gen * ev_break["stack_co2_kg_per_kwh_gen"],
            "stack_non_co2_total_kg_co2e": weighted_e_gen
            * ev_break["stack_non_co2_kg_per_kwh_gen"],
            "upstream_coal_supply_total_kg_co2e": weighted_e_gen
            * ev_break["upstream_coal_supply_kg_per_kwh_gen"],
            "use_phase_total_kg_co2e": sum(annual),
        }
        return annual, detail

    if powertrain == "PHEV" and mode == "e0_full_chain_research":
        utility_factor = float(params["uf_ev"])
        ev_break = ev_full_chain_gen_breakdown(
            params,
            ar6_edition=contract.get("ar6_edition") or scenario.get("ar6_edition") or "2021",
            characterisation_set=snapshot.get("characterisation_set"),
            grid_ch4_boundary_mode=(
                contract.get("grid_ch4_boundary_mode")
                or scenario.get("grid_ch4_boundary_mode")
                or "full_overlap_disclosed"
            ),
        )
        gas_wtt_l = float(contract["gasoline_wtt_kg_co2e_per_l"])
        tailpipe = tailpipe_factor_kg_per_l(
            params["ef_fuel"], params["ncv"], params["density"], petrol_volume_share=1.0
        )
        grid_series = grid_ef_series(
            ev_break["total_gen_kg_co2e_per_kwh_gen"],
            grid_scenario,
            len(annual_km),
            pinned_rate=eff_rate,
        )
        annual_ttw = use_phase_phev(
            annual_km,
            grid_series,
            params["eta_batt"],
            params["eta_chg"],
            params["lambda_td"],
            params["fe_test"],
            tailpipe,
            utility_factor,
            k_rw=params["k_rw"],
        )
        fuel_l_by_year = [
            (km * (1.0 - utility_factor)) / (params["fe_test"] * params["k_rw"]) for km in annual_km
        ]
        billed_l, deducted_l = _deduct_factory_fill_litres(
            fuel_l_by_year, 1.0, float(contract.get("factory_fill_litres", 0.0))
        )
        annual = [
            ttw + billed_l_y * gas_wtt_l
            for ttw, billed_l_y in zip(annual_ttw, billed_l, strict=True)
        ]
        electric_km = sum(annual_km) * utility_factor
        battery_kwh = electric_km / float(params["eta_batt"])
        wall_kwh = battery_kwh / float(params["eta_chg"])
        generation_kwh = wall_kwh / (1.0 - float(params["lambda_td"]))
        e_gen_by_year = [
            ((km * utility_factor) / float(params["eta_batt"]))
            / float(params["eta_chg"])
            / (1.0 - float(params["lambda_td"]))
            for km in annual_km
        ]
        weighted_e_gen = sum(
            e_gen_y * ((1.0 - eff_rate) ** year_idx)
            for year_idx, e_gen_y in enumerate(e_gen_by_year)
        )
        liquid_ttw_total = sum(
            fuel_l_y * tailpipe for fuel_l_y in fuel_l_by_year
        )
        detail = {
            **contract,
            "ev_gen_breakdown": ev_break,
            "grid_scenario": grid_scenario,
            "grid_annual_decline_rate": eff_rate,
            "utility_factor_ev": utility_factor,
            "electric_distance_km": electric_km,
            "liquid_fuel_distance_km": sum(annual_km) - electric_km,
            "battery_side_kwh": battery_kwh,
            "wall_side_kwh": wall_kwh,
            "busbar_generation_kwh": generation_kwh,
            "stack_co2_total_kg": weighted_e_gen * ev_break["stack_co2_kg_per_kwh_gen"],
            "stack_non_co2_total_kg_co2e": weighted_e_gen
            * ev_break["stack_non_co2_kg_per_kwh_gen"],
            "upstream_coal_supply_total_kg_co2e": weighted_e_gen
            * ev_break["upstream_coal_supply_kg_per_kwh_gen"],
            "gasoline_wtt_kg_co2e_per_l": gas_wtt_l,
            "lifetime_fuel_litres": sum(fuel_l_by_year),
            "factory_fill_deducted_from_use_litres": deducted_l,
            "use_phase_gasoline_ttw_kg_co2e": liquid_ttw_total,
            "use_phase_gasoline_wtt_billed_kg_co2e": sum(billed_l) * gas_wtt_l,
            "use_phase_total_kg_co2e": sum(annual),
        }
        return annual, detail

    if powertrain in {"ICE_PETROL", "HEV", "FFV"}:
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

        if mode == "e20_full_chain_research" and powertrain == "ICE_PETROL":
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
            overrides_map = scenario.get("overrides") or {}
            if "e20_fe_penalty_e20_tuned" in overrides_map:
                fe_penalty = float(params["e20_fe_penalty_e20_tuned"])
            elif contract.get("e20_fe_penalty_applied") is not None:
                fe_penalty = float(contract["e20_fe_penalty_applied"])
            elif (
                contract.get("e20_fe_penalty_basis") == "e10_uncalibrated"
                and "e20_fe_penalty_e10_tuned" in params
            ):
                fe_penalty = float(params["e20_fe_penalty_e10_tuned"])
            else:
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

    if powertrain == "ICE_DIESEL" and mode == "e0_full_chain_research":
        diesel_wtt_tj = float(params["research-canonical-diesel-wtt-co2e"])
        diesel_wtt_l = (
            (diesel_wtt_tj / 1_000_000.0) * float(params["ncv"]) * float(params["density"])
        )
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
            + billed_diesel_l * diesel_wtt_l
            for km, billed_diesel_l in zip(annual_km, billed_l, strict=True)
        ]
        detail = {
            **contract,
            "diesel_wtt_kg_co2e_per_l": diesel_wtt_l,
            "effective_fe_km_per_l": fe_eff,
            "lifetime_fuel_litres": sum(annual_litres),
            "factory_fill_deducted_from_use_litres": deducted_l,
            "use_phase_diesel_ttw_kg_co2e": sum(annual_litres) * tp_factor,
            "use_phase_diesel_wtt_billed_kg_co2e": sum(billed_l) * diesel_wtt_l,
            "lifetime_gross_diesel_wtt_kg_co2e": sum(annual_litres) * diesel_wtt_l,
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
