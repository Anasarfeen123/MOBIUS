"""Reference equations for the hand checks; not a replacement production engine."""

from collections.abc import Sequence
from math import isfinite


def _nonnegative(value: float, name: str) -> float:
    if isinstance(value, bool) or not isfinite(value) or value < 0:
        raise ValueError(f"{name} must be finite and nonnegative")
    return value


def _positive(value: float, name: str) -> float:
    if _nonnegative(value, name) == 0:
        raise ValueError(f"{name} must be positive")
    return value


def tailpipe_factor_kg_per_l(
    ef_kg_co2_per_gj: float,
    ncv_mj_per_kg: float,
    density_kg_per_l: float,
    petrol_volume_share: float = 1.0,
) -> float:
    """Fossil tailpipe CO2 per litre; density and NCV refer to fossil petrol."""
    ef = _nonnegative(ef_kg_co2_per_gj, "fuel factor")
    ncv = _positive(ncv_mj_per_kg, "net calorific value")
    density = _positive(density_kg_per_l, "fuel density")
    share = _nonnegative(petrol_volume_share, "petrol volume share")
    if share > 1:
        raise ValueError("petrol_volume_share must be within [0, 1]")
    return _nonnegative(ef * ncv * density * share / 1000.0, "tailpipe result")


def use_phase_ev(
    distance_by_year_km: Sequence[float],
    grid_factor_by_year: Sequence[float],
    eta_batt_km_per_kwh: float,
    eta_chg: float,
    lambda_td: float,
    k_rw: float = 1.0,
) -> float:
    """Equation (2); generation-side factors and battery-side efficiency.

    For measured real-world efficiency, the caller sets k_rw to 1. For wall-side
    efficiency or delivered-grid factors, callers must not add the same loss twice.
    """
    if len(distance_by_year_km) != len(grid_factor_by_year) or not len(distance_by_year_km):
        raise ValueError(
            "distance and grid-factor series must be nonempty and have the same length"
        )
    _positive(eta_batt_km_per_kwh, "battery efficiency")
    _positive(k_rw, "real-world efficiency ratio")
    _positive(eta_chg, "charging efficiency")
    _nonnegative(lambda_td, "transmission loss")
    if eta_chg > 1 or lambda_td >= 1:
        raise ValueError("efficiency or loss parameter out of range")
    denominator = _positive(eta_batt_km_per_kwh * k_rw, "adjusted efficiency")
    total = 0.0
    for l_y, ef_y in zip(distance_by_year_km, grid_factor_by_year, strict=True):
        battery_kwh = _nonnegative(l_y, "annual distance") / denominator
        generated_kwh = battery_kwh / eta_chg / (1.0 - lambda_td)
        total += generated_kwh * _nonnegative(ef_y, "grid factor")
    return _nonnegative(total, "use phase result")


def use_phase_ice(
    lifetime_km: float,
    fe_test_km_per_l: float,
    ef_tailpipe_kg_per_l: float,
    ef_wtt_kg_per_l: float = 0.0,
    k_rw: float = 1.0,
) -> float:
    """Equation (3); WTT must match the fuel blend and selected boundary."""
    distance = _nonnegative(lifetime_km, "lifetime distance")
    economy = _positive(fe_test_km_per_l, "fuel economy")
    adjustment = _positive(k_rw, "real-world efficiency ratio")
    tailpipe = _nonnegative(ef_tailpipe_kg_per_l, "tailpipe factor")
    wtt = _nonnegative(ef_wtt_kg_per_l, "WTT factor")
    adjusted = _positive(economy * adjustment, "adjusted fuel economy")
    return _nonnegative(distance / adjusted * (tailpipe + wtt), "use phase result")


def even_distance(lifetime_km: float, years: int) -> list[float]:
    """Split a nonnegative lifetime distance evenly across positive integer years."""
    distance = _nonnegative(lifetime_km, "lifetime distance")
    if isinstance(years, bool) or not isinstance(years, int) or years <= 0:
        raise ValueError("years must be a positive integer")
    return [distance / years] * years
