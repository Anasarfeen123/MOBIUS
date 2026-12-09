"""Explicit research scenario helpers: coupled BEV pack mass, ICE sensitivity, and exploratory E20.

These functions support documented internal educational sensitivity and exploratory blend analysis.
They preserve strict `E0` production baselines unchanged and never fabricate ARAI E20 certification
or treat analyst sensitivity ranges as empirical confidence intervals.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from math import isfinite
from typing import Literal

from app.calc.lfp_open_inventory import (
    compute_fuel_based_road_freight,
    compute_generic_india_ice_bom_sensitivity,
)
from app.calc.recycling import (
    MaterialRecyclingInput,
    RecyclingMethod,
    evaluate_integrated_vehicle_recycling,
)
from app.calc.use_phase import tailpipe_factor_kg_per_l, use_phase_ice


def _check_positive(name: str, val: float) -> float:
    if not isfinite(val) or val <= 0.0:
        raise ValueError(f"{name} must be finite and positive, got {val!r}")
    return float(val)


def _check_non_negative(name: str, val: float) -> float:
    if not isfinite(val) or val < 0.0:
        raise ValueError(f"{name} must be finite and >= 0, got {val!r}")
    return float(val)


def _check_unit_closed(name: str, val: float) -> float:
    if not isfinite(val) or not 0.0 <= val <= 1.0:
        raise ValueError(f"{name} must be finite and within [0, 1], got {val!r}")
    return float(val)


def _check_half_open(name: str, val: float) -> float:
    if not isfinite(val) or not 0.0 <= val < 1.0:
        raise ValueError(f"{name} must be finite and within [0, 1), got {val!r}")
    return float(val)


@dataclass(frozen=True)
class CoupledBatteryPackResult:
    capacity_kwh: float
    specific_energy_wh_kg: float
    derived_pack_mass_kg: float
    is_exact_oem_mass: bool


def coupled_bev_pack_mass_kg(
    capacity_kwh: float = 45.0,
    specific_energy_wh_kg: float = 159.0,
) -> CoupledBatteryPackResult:
    """Compute BEV pack mass deterministically from capacity and pack specific energy.

    Never sample pack mass independently of specific energy when holding kWh fixed.
    """
    if not isfinite(capacity_kwh) or capacity_kwh <= 0:
        raise ValueError("capacity_kwh must be finite and positive")
    if not isfinite(specific_energy_wh_kg) or specific_energy_wh_kg <= 0:
        raise ValueError("specific_energy_wh_kg must be finite and positive")
    mass_kg = (capacity_kwh * 1000.0) / specific_energy_wh_kg
    return CoupledBatteryPackResult(
        capacity_kwh=capacity_kwh,
        specific_energy_wh_kg=specific_energy_wh_kg,
        derived_pack_mass_kg=mass_kg,
        is_exact_oem_mass=False,
    )


@dataclass(frozen=True)
class ExploratoryE20UseResult:
    lifetime_km: float
    ethanol_volume_fraction: float
    penalty_basis: Literal["consumption_increase_l_per_km", "economy_reduction_km_per_l"]
    consumption_l_per_km_change_fraction: float
    km_per_l_change_fraction: float
    effective_fe_km_per_l: float
    litres_consumed: float
    fossil_tailpipe_kg_co2: float
    biogenic_ethanol_tailpipe_disclosed_kg_co2: float
    petrol_wtt_kg_co2e: float
    ethanol_wtt_kg_co2e: float
    ethanol_iluc_kg_co2e: float
    iluc_basis_note: str
    penalty_definition_note: str
    total_wtw_fossil_and_iluc_kg_co2e: float
    is_production_certified: bool


def exploratory_e20_use_phase(
    *,
    lifetime_km: float = 150000.0,
    base_e0_fe_km_per_l: float = 17.857143,
    fuel_economy_penalty_fraction: float = 0.05,
    penalty_basis: Literal[
        "consumption_increase_l_per_km", "economy_reduction_km_per_l"
    ] = "consumption_increase_l_per_km",
    ethanol_volume_fraction: float = 0.20,
    petrol_density_kg_per_l: float = 0.7475,
    petrol_ncv_mj_per_kg: float = 44.3,
    petrol_ef_kg_co2_per_gj: float = 69.3,
    petrol_wtt_kg_co2e_per_l: float = 0.425,
    ethanol_wtt_kg_co2e_per_l: float = 0.68,
    ethanol_iluc_kg_co2e_per_l: float = 0.5,
    ethanol_density_kg_per_l: float = 0.789,
    ethanol_tailpipe_biogenic_kg_co2_per_kg: float = 1.913,
) -> ExploratoryE20UseResult:
    """Exploratory volumetric E20 WTW evaluation; strictly non-certified and non-production.

    Explicitly separates a fractional increase in L/km (`effective_fe = base / (1 + p)`)
    from a fractional reduction in km/L (`effective_fe = base * (1 - q)`): a +5% increase in
    fuel consumption (L/km) is a -4.7619% reduction in km/L, not a -5% reduction in km/L.
    """
    lifetime_km = _check_positive("lifetime_km", lifetime_km)
    base_e0_fe_km_per_l = _check_positive("base_e0_fe_km_per_l", base_e0_fe_km_per_l)
    ethanol_volume_fraction = _check_unit_closed("ethanol_volume_fraction", ethanol_volume_fraction)
    fuel_economy_penalty_fraction = _check_half_open(
        "fuel_economy_penalty_fraction", fuel_economy_penalty_fraction
    )
    petrol_density_kg_per_l = _check_positive("petrol_density_kg_per_l", petrol_density_kg_per_l)
    petrol_ncv_mj_per_kg = _check_positive("petrol_ncv_mj_per_kg", petrol_ncv_mj_per_kg)
    petrol_ef_kg_co2_per_gj = _check_non_negative(
        "petrol_ef_kg_co2_per_gj", petrol_ef_kg_co2_per_gj
    )
    petrol_wtt_kg_co2e_per_l = _check_non_negative(
        "petrol_wtt_kg_co2e_per_l", petrol_wtt_kg_co2e_per_l
    )
    ethanol_wtt_kg_co2e_per_l = _check_non_negative(
        "ethanol_wtt_kg_co2e_per_l", ethanol_wtt_kg_co2e_per_l
    )
    ethanol_iluc_kg_co2e_per_l = _check_non_negative(
        "ethanol_iluc_kg_co2e_per_l", ethanol_iluc_kg_co2e_per_l
    )
    ethanol_density_kg_per_l = _check_positive("ethanol_density_kg_per_l", ethanol_density_kg_per_l)
    ethanol_tailpipe_biogenic_kg_co2_per_kg = _check_non_negative(
        "ethanol_tailpipe_biogenic_kg_co2_per_kg", ethanol_tailpipe_biogenic_kg_co2_per_kg
    )

    petrol_share = 1.0 - ethanol_volume_fraction
    if penalty_basis == "consumption_increase_l_per_km":
        effective_fe = base_e0_fe_km_per_l / (1.0 + fuel_economy_penalty_fraction)
        cons_change = fuel_economy_penalty_fraction
        fe_change = (effective_fe / base_e0_fe_km_per_l) - 1.0
        penalty_note = (
            f"+{fuel_economy_penalty_fraction * 100:.2f}% fuel consumption (L/km) "
            f"= {fe_change * 100:.4f}% fuel economy (km/L)"
        )
    elif penalty_basis == "economy_reduction_km_per_l":
        effective_fe = base_e0_fe_km_per_l * (1.0 - fuel_economy_penalty_fraction)
        fe_change = -fuel_economy_penalty_fraction
        cons_change = (1.0 / (1.0 - fuel_economy_penalty_fraction)) - 1.0
        penalty_note = (
            f"{fe_change * 100:.2f}% fuel economy (km/L) "
            f"= +{cons_change * 100:.4f}% fuel consumption (L/km)"
        )
    else:
        raise ValueError(f"Unsupported penalty_basis: {penalty_basis!r}")
    litres = lifetime_km / effective_fe

    fossil_tp_per_l = tailpipe_factor_kg_per_l(
        petrol_ef_kg_co2_per_gj,
        petrol_ncv_mj_per_kg,
        petrol_density_kg_per_l,
        petrol_volume_share=petrol_share,
    )
    fossil_tp = use_phase_ice(lifetime_km, effective_fe, fossil_tp_per_l, ef_wtt_kg_per_l=0.0)
    biogenic_tp = (
        litres
        * ethanol_volume_fraction
        * ethanol_density_kg_per_l
        * ethanol_tailpipe_biogenic_kg_co2_per_kg
    )
    petrol_wtt = litres * petrol_share * petrol_wtt_kg_co2e_per_l
    ethanol_wtt = litres * ethanol_volume_fraction * ethanol_wtt_kg_co2e_per_l
    ethanol_iluc = litres * ethanol_volume_fraction * ethanol_iluc_kg_co2e_per_l

    iluc_note = (
        "explicit_no_iluc_stress_case"
        if ethanol_iluc_kg_co2e_per_l == 0.0
        else "analyst_iluc_stress_case_not_empirical_bound"
    )
    return ExploratoryE20UseResult(
        lifetime_km=lifetime_km,
        ethanol_volume_fraction=ethanol_volume_fraction,
        penalty_basis=penalty_basis,
        consumption_l_per_km_change_fraction=cons_change,
        km_per_l_change_fraction=fe_change,
        effective_fe_km_per_l=effective_fe,
        litres_consumed=litres,
        fossil_tailpipe_kg_co2=fossil_tp,
        biogenic_ethanol_tailpipe_disclosed_kg_co2=biogenic_tp,
        petrol_wtt_kg_co2e=petrol_wtt,
        ethanol_wtt_kg_co2e=ethanol_wtt,
        ethanol_iluc_kg_co2e=ethanol_iluc,
        iluc_basis_note=iluc_note,
        penalty_definition_note=penalty_note,
        total_wtw_fossil_and_iluc_kg_co2e=fossil_tp + petrol_wtt + ethanol_wtt + ethanol_iluc,
        is_production_certified=False,
    )


@dataclass(frozen=True)
class ResearchAssumptionEvaluation:
    domain: str
    value: float
    unit: str
    low_bound: float
    high_bound: float
    is_manufacturer_certified: bool
    basis_note: str


@dataclass(frozen=True)
class FluidScheduleCalculation:
    fluid_name: str
    raw_pcf_kg_co2e_per_kg: float
    density_kg_per_l: float
    fill_litres: float
    service_interval_km: float
    lifetime_km: float
    replacement_events_excluding_initial_and_retirement: int
    replacement_mass_kg: float
    initial_fill_mass_kg: float
    factory_cradle_kg_co2e: float
    lifetime_replacement_kg_co2e: float
    is_manufacturer_certified: bool
    scope_note: str


def petrol_kerb_mass_scenario(kerb_weight_kg: float = 1229.0) -> ResearchAssumptionEvaluation:
    """Validate educational ICE kerb mass within family bounds (1180-1278 kg; never exact OEM)."""
    val = _check_positive("kerb_weight_kg", kerb_weight_kg)
    if val < 900.0 or val > 2500.0:
        raise ValueError(f"kerb_weight_kg {val} outside physical passenger-car range [900, 2500]")
    return ResearchAssumptionEvaluation(
        domain="petrol_kerb_mass",
        value=val,
        unit="kg",
        low_bound=1180.0,
        high_bound=1278.0,
        is_manufacturer_certified=False,
        basis_note="Nexon petrol family range 1180-1278 kg midpoint assumption (manual p.296).",
    )


def petrol_fuel_economy_scenario(
    fe_test_km_per_l: float = 17.857143,
) -> ResearchAssumptionEvaluation:
    """Validate educational ICE fuel economy without asserting ARAI/ICAT certification."""
    val = _check_positive("fe_test_km_per_l", fe_test_km_per_l)
    if val < 8.0 or val > 30.0:
        raise ValueError(f"fe_test_km_per_l {val} outside plausible India petrol range [8, 30]")
    return ResearchAssumptionEvaluation(
        domain="petrol_fuel_economy",
        value=val,
        unit="km/L",
        low_bound=14.0,
        high_bound=20.0,
        is_manufacturer_certified=False,
        basis_note=(
            "Historical 2020 cohort proxy 17.857143 km/L (Abdul-Manan 2022) and secondary "
            "17.44 km/L analyst sensitivity; NOT primary ARAI BS6 Phase-2 certificate."
        ),
    )


def material_composition_proxy_scenario(kerb_weight_kg: float = 1229.0) -> dict[str, float]:
    """Generic Indian ICE BOM proxy with complete mass closure & explicit 20% unknown residual."""
    val = _check_positive("kerb_weight_kg", kerb_weight_kg)
    masses = compute_generic_india_ice_bom_sensitivity(Decimal(str(val)))
    return {k: float(v) for k, v in masses.items()}


def maintenance_fluid_schedule_scenario(
    *,
    fluid_name: str,
    raw_pcf_kg_co2e_per_kg: float,
    density_kg_per_l: float,
    fill_litres: float,
    service_interval_km: float,
    lifetime_km: float = 150000.0,
) -> FluidScheduleCalculation:
    """Separate raw fluid PCF from derived service schedule (excludes retirement)."""
    pcf = _check_non_negative("raw_pcf_kg_co2e_per_kg", raw_pcf_kg_co2e_per_kg)
    dens = _check_positive("density_kg_per_l", density_kg_per_l)
    fill = _check_positive("fill_litres", fill_litres)
    interval = _check_positive("service_interval_km", service_interval_km)
    life = _check_positive("lifetime_km", lifetime_km)
    # Count only scheduled events strictly inside (0, lifetime_km), excluding initial/retirement.
    events = max(0, int((life - 1e-9) // interval))
    init_mass = fill * dens
    repl_mass = events * fill * dens
    return FluidScheduleCalculation(
        fluid_name=fluid_name,
        raw_pcf_kg_co2e_per_kg=pcf,
        density_kg_per_l=dens,
        fill_litres=fill,
        service_interval_km=interval,
        lifetime_km=life,
        replacement_events_excluding_initial_and_retirement=events,
        replacement_mass_kg=repl_mass,
        initial_fill_mass_kg=init_mass,
        factory_cradle_kg_co2e=init_mass * pcf,
        lifetime_replacement_kg_co2e=repl_mass * pcf,
        is_manufacturer_certified=False,
        scope_note=(
            "Raw cradle-to-gate European PCF multiplied by Tata manual schedule excluding "
            "initial fill and retirement event; Belgium->India freight & GWP horizon unresolved."
        ),
    )


def freight_fuel_based_scenario(
    *,
    vehicle_mass_tonnes: float,
    distance_km: float = 1000.0,
    payload_tonnes: float = 10.0,
    mileage_km_per_litre: float = 5.10,
) -> ResearchAssumptionEvaluation:
    """Fuel-based finished-vehicle road distribution emissions (GIZ/TERI + Abdul-Manan WTT)."""
    m_t = _check_positive("vehicle_mass_tonnes", vehicle_mass_tonnes)
    dist = _check_non_negative("distance_km", distance_km)
    res = compute_fuel_based_road_freight(
        payload_tonnes=Decimal(str(_check_positive("payload_tonnes", payload_tonnes))),
        mileage_km_per_litre=Decimal(
            str(_check_positive("mileage_km_per_litre", mileage_km_per_litre))
        ),
    )
    total = float(res.wtw_kg_co2e_per_tkm) * m_t * dist
    return ResearchAssumptionEvaluation(
        domain="distribution_freight_wtw",
        value=total,
        unit="kg CO2e",
        low_bound=total * 0.5,
        high_bound=total * 2.0,
        is_manufacturer_certified=False,
        basis_note=res.limitation,
    )


def recycling_net_scrap_scenario(
    materials: list[MaterialRecyclingInput] | tuple[MaterialRecyclingInput, ...],
) -> dict[str, float]:
    """Run integrated V17-validated Net-Scrap accounting for research sensitivity scenarios."""
    rep = evaluate_integrated_vehicle_recycling(
        materials, method=RecyclingMethod.NET_SCRAP, enforce_v17_guard=True
    )
    return {
        "gross_manufacturing_kg_co2e": rep.gross_manufacturing_kg_co2e,
        "gross_eol_handling_kg_co2e": rep.gross_eol_handling_kg_co2e,
        "avoided_product_credit_kg_co2e": rep.avoided_product_credit_kg_co2e,
        "net_credit_adjusted_kg_co2e": rep.net_credit_adjusted_kg_co2e,
    }
