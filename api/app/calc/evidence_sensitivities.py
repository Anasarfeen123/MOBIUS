"""Executable opt-in scientific sensitivity models (not baseline).

Covers:
1. R-134a physical refrigerant leakage/recharge under AR6 2021 (1526) vs
   AR6 7 October 2025 Errata Table 7.15 p.3 (1470 +- 560).
2. PVDF binder cell-level reference sensitivity (0.0646 kg/kWh * [52.8, 55.8, 59.1]).
3. Coal stack non-CO2 envelope (CH4 1 [0.3, 3], N2O 1.5 [0.5, 5] kg/TJ NCV)
   separating efficiency-only vs joint factor-and-efficiency bounds.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

AR6_2021_HFC134A_GWP100 = Decimal("1526")
AR6_ERRATA_2025_HFC134A_GWP100 = Decimal("1470")
AR5_HFC134A_GWP100 = Decimal("1300")


def icct_refrigerant_scenario(
    *,
    charge_kg: Decimal,
    edition: Literal["AR5", "AR6_2021", "AR6_ERRATA_2025"] = "AR6_ERRATA_2025",
    scale_by_charge: bool = True,
    years: int = 15,
) -> dict[str, Any]:
    """ICCT 15-year refrigerant physical flow model (0.48 kg base, 72/32 g/yr, 360 g EOL)."""
    gwp_map = {
        "AR5": AR5_HFC134A_GWP100,
        "AR6_2021": AR6_2021_HFC134A_GWP100,
        "AR6_ERRATA_2025": AR6_ERRATA_2025_HFC134A_GWP100,
    }
    gwp = gwp_map[edition]
    scale = (charge_kg / Decimal("0.48")) if scale_by_charge else Decimal("1")
    use_kg = Decimal("0.072") * Decimal(years) * scale
    maint_kg = Decimal("0.032") * Decimal(years) * scale
    eol_kg = Decimal("0.360") * scale
    total_kg = use_kg + maint_kg + eol_kg
    return {
        "edition": edition,
        "gwp100": str(gwp),
        "charge_kg": str(charge_kg),
        "scale_by_charge": scale_by_charge,
        "use_kg": str(use_kg),
        "maintenance_kg": str(maint_kg),
        "end_of_life_kg": str(eol_kg),
        "total_kg": str(total_kg),
        "use_co2e": str(use_kg * gwp),
        "maintenance_co2e": str(maint_kg * gwp),
        "end_of_life_co2e": str(eol_kg * gwp),
        "total_co2e": str(total_kg * gwp),
    }


def refrigerant_r134a_sensitivity(
    *,
    initial_charge_kg: Decimal,
    edition: Literal["2021", "errata_2025"] = "2021",
    annual_leak_low: Decimal = Decimal("0.10"),
    annual_leak_high: Decimal = Decimal("0.20"),
    lifetime_years: int = 15,
    initial_fill_loss_low: Decimal = Decimal("0"),
    initial_fill_loss_high: Decimal = Decimal("0"),
    eol_unrecovered_low: Decimal = Decimal("0"),
    eol_unrecovered_high: Decimal = Decimal("0"),
) -> dict[str, Any]:
    """Compute physical R-134a mass flows and GWP100 CO2e under maintained charge."""
    if initial_charge_kg < 0:
        raise ValueError("initial_charge_kg must be non-negative")
    gwp = AR6_2021_HFC134A_GWP100 if edition == "2021" else AR6_ERRATA_2025_HFC134A_GWP100
    yrs = Decimal(lifetime_years)
    op_mass_low = initial_charge_kg * annual_leak_low * yrs
    op_mass_high = initial_charge_kg * annual_leak_high * yrs
    total_mass_low = initial_fill_loss_low + op_mass_low + eol_unrecovered_low
    total_mass_high = initial_fill_loss_high + op_mass_high + eol_unrecovered_high
    return {
        "edition": edition,
        "gwp100": str(gwp),
        "initial_charge_kg": str(initial_charge_kg),
        "operational_leak_mass_kg": [str(op_mass_low), str(op_mass_high)],
        "total_emitted_mass_kg": [str(total_mass_low), str(total_mass_high)],
        "operational_co2e_kg": [str(op_mass_low * gwp), str(op_mass_high * gwp)],
        "total_co2e_kg": [str(total_mass_low * gwp), str(total_mass_high * gwp)],
        "maintained_charge_assumed": True,
        "production_lci_included": False,
    }


def pvdf_cell_sensitivity(
    *,
    cell_capacity_kwh: Decimal = Decimal("45"),
    pvdf_kg_per_kwh_cell: Decimal = Decimal("0.0646"),
) -> dict[str, Any]:
    """Conditional PVDF binder burden from ACS abstract (reference-only, not activated)."""
    gwp_low = Decimal("52.8")
    gwp_central = Decimal("55.8")
    gwp_high = Decimal("59.1")
    per_kwh = [pvdf_kg_per_kwh_cell * g for g in (gwp_low, gwp_central, gwp_high)]
    per_pack = [v * cell_capacity_kwh for v in per_kwh]
    return {
        "status": "CONDITIONAL_ABSTRACT_ONLY_NOT_ACTIVATED",
        "cell_capacity_kwh_assumed": str(cell_capacity_kwh),
        "pvdf_kg_per_kwh_cell": str(pvdf_kg_per_kwh_cell),
        "kg_co2e_per_kwh_cell": [str(v) for v in per_kwh],
        "kg_co2e_per_pack_assumed": [str(v) for v in per_pack],
    }


def coal_stack_nonco2_envelope(
    *,
    coal_share: Decimal,
    eff_low: Decimal = Decimal("0.32"),
    eff_high: Decimal = Decimal("0.38"),
) -> dict[str, Any]:
    """Compute CH4 & N2O stack kg/kWh with efficiency-only vs joint factor-efficiency bounds."""
    tj_per_kwh = Decimal("0.0000036")

    def _calc(ef_low: Decimal, ef_cen: Decimal, ef_high: Decimal) -> dict[str, Any]:
        cen_eff_low = coal_share * tj_per_kwh * ef_cen / eff_high
        cen_eff_high = coal_share * tj_per_kwh * ef_cen / eff_low
        joint_low = coal_share * tj_per_kwh * ef_low / eff_high
        joint_high = coal_share * tj_per_kwh * ef_high / eff_low
        return {
            "central_factor_efficiency_only_kg_per_kwh": [
                str(cen_eff_low),
                str(cen_eff_high),
            ],
            "joint_endpoint_envelope_kg_per_kwh": [
                str(joint_low),
                str(joint_high),
            ],
        }

    return {
        "coal_share": str(coal_share),
        "efficiency_range": [str(eff_low), str(eff_high)],
        "CH4": _calc(Decimal("0.3"), Decimal("1"), Decimal("3")),
        "N2O": _calc(Decimal("0.5"), Decimal("1.5"), Decimal("5")),
    }


def nexon_sensitivity_integration_summary(
    *,
    ice_charge_kg: Decimal = Decimal("0.500"),
    bev_charge_kg: Decimal = Decimal("0.560"),
    cast_al_recycled_share: float = 0.80,
    wrought_al_tonnes: float = 0.04,
    cast_al_tonnes: float = 0.08,
) -> dict[str, Any]:
    """Return a combined, non-baseline sensitivity summary for refrigerant, E20, and cast-Al."""
    if not 0.0 <= cast_al_recycled_share <= 1.0:
        raise ValueError("cast_al_recycled_share must be within [0, 1]")
    primary_al_tonnes = wrought_al_tonnes + (1.0 - cast_al_recycled_share) * cast_al_tonnes
    secondary_al_tonnes = cast_al_recycled_share * cast_al_tonnes
    return {
        "status": "RESEARCH_SENSITIVITY_ONLY",
        "refrigerant_r134a": {
            "ice_2021": refrigerant_r134a_sensitivity(
                initial_charge_kg=ice_charge_kg, edition="2021"
            ),
            "ice_errata_2025": refrigerant_r134a_sensitivity(
                initial_charge_kg=ice_charge_kg, edition="errata_2025"
            ),
            "bev_2021": refrigerant_r134a_sensitivity(
                initial_charge_kg=bev_charge_kg, edition="2021"
            ),
            "bev_errata_2025": refrigerant_r134a_sensitivity(
                initial_charge_kg=bev_charge_kg, edition="errata_2025"
            ),
            "icct_bev_errata_2025": icct_refrigerant_scenario(
                charge_kg=bev_charge_kg, edition="AR6_ERRATA_2025"
            ),
        },
        "e20_fuel_economy_penalties": {
            "e20_calibrated_penalty": 0.015,
            "e10_uncalibrated_penalty": 0.065,
        },
        "cast_aluminium": {
            "recycled_share": cast_al_recycled_share,
            "wrought_al_tonnes": wrought_al_tonnes,
            "cast_al_tonnes": cast_al_tonnes,
            "primary_al_tonnes": primary_al_tonnes,
            "secondary_al_tonnes": secondary_al_tonnes,
        },
    }
