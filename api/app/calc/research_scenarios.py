"""Explicit research scenario helpers: coupled BEV pack mass, ICE sensitivity, and exploratory E20.

These functions support documented internal educational sensitivity and exploratory blend analysis.
They preserve strict `E0` production baselines unchanged and never fabricate ARAI E20 certification
or treat analyst sensitivity ranges as empirical confidence intervals.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from app.calc.use_phase import tailpipe_factor_kg_per_l, use_phase_ice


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
    effective_fe_km_per_l: float
    litres_consumed: float
    fossil_tailpipe_kg_co2: float
    biogenic_ethanol_tailpipe_disclosed_kg_co2: float
    petrol_wtt_kg_co2e: float
    ethanol_wtt_kg_co2e: float
    ethanol_iluc_kg_co2e: float
    iluc_basis_note: str
    total_wtw_fossil_and_iluc_kg_co2e: float
    is_production_certified: bool


def exploratory_e20_use_phase(
    *,
    lifetime_km: float = 150000.0,
    base_e0_fe_km_per_l: float = 17.857143,
    fuel_economy_penalty_fraction: float = 0.05,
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

    Separates fossil petrol combustion, biogenic ethanol tailpipe disclosure, petrol WTT,
    regional sugarcane-juice ethanol WTT (`E20-PSA`), and explicit ILUC stress cases.
    """
    if not isfinite(ethanol_volume_fraction) or not 0.0 <= ethanol_volume_fraction <= 1.0:
        raise ValueError("ethanol_volume_fraction must be within [0, 1]")
    if (
        not isfinite(fuel_economy_penalty_fraction)
        or not 0.0 <= fuel_economy_penalty_fraction < 1.0
    ):
        raise ValueError("fuel_economy_penalty_fraction must be within [0, 1)")
    if not isfinite(ethanol_iluc_kg_co2e_per_l) or ethanol_iluc_kg_co2e_per_l < 0.0:
        raise ValueError("ethanol_iluc_kg_co2e_per_l must be finite and >= 0")

    petrol_share = 1.0 - ethanol_volume_fraction
    effective_fe = base_e0_fe_km_per_l / (1.0 + fuel_economy_penalty_fraction)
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
        effective_fe_km_per_l=effective_fe,
        litres_consumed=litres,
        fossil_tailpipe_kg_co2=fossil_tp,
        biogenic_ethanol_tailpipe_disclosed_kg_co2=biogenic_tp,
        petrol_wtt_kg_co2e=petrol_wtt,
        ethanol_wtt_kg_co2e=ethanol_wtt,
        ethanol_iluc_kg_co2e=ethanol_iluc,
        iluc_basis_note=iluc_note,
        total_wtw_fossil_and_iluc_kg_co2e=fossil_tp + petrol_wtt + ethanol_wtt + ethanol_iluc,
        is_production_certified=False,
    )
