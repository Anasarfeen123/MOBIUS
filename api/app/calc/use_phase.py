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


SUPPORTED_SEGMENTS: tuple[str, ...] = ("2W", "3W", "BUS", "CAR", "LGV", "MHGV")
SUPPORTED_POWERTRAINS: tuple[str, ...] = (
    "BEV",
    "CNG",
    "FCEV",
    "FFV",
    "HEV",
    "ICE_DIESEL",
    "ICE_PETROL",
    "LPG",
    "PHEV",
)


def use_phase_phev(
    distance_by_year_km: Sequence[float],
    grid_factor_by_year: Sequence[float],
    eta_batt_km_per_kwh: float,
    eta_chg: float,
    lambda_td: float,
    fe_test_km_per_l: float,
    ef_tailpipe_kg_per_l: float,
    utility_factor_ev: float,
    ef_wtt_kg_per_l: float = 0.0,
    k_rw: float = 1.0,
) -> list[float]:
    """Annual PHEV use-phase CO2e combining electric utility-factor and liquid-fuel shares."""
    uf = _nonnegative(utility_factor_ev, "EV utility factor")
    if uf > 1.0:
        raise ValueError("utility_factor_ev must be within [0, 1]")
    if len(distance_by_year_km) != len(grid_factor_by_year) or not len(distance_by_year_km):
        raise ValueError(
            "distance and grid-factor series must be nonempty and have the same length"
        )
    annual: list[float] = []
    for km, ef_grid in zip(distance_by_year_km, grid_factor_by_year, strict=True):
        ev_part = (
            use_phase_ev([km * uf], [ef_grid], eta_batt_km_per_kwh, eta_chg, lambda_td)
            if uf > 0.0
            else 0.0
        )
        ice_part = (
            use_phase_ice(
                km * (1.0 - uf),
                fe_test_km_per_l,
                ef_tailpipe_kg_per_l,
                ef_wtt_kg_per_l=ef_wtt_kg_per_l,
                k_rw=k_rw,
            )
            if uf < 1.0
            else 0.0
        )
        annual.append(_nonnegative(ev_part + ice_part, "PHEV annual use phase"))
    return annual


def use_phase_fcev(
    lifetime_km: float,
    h2_fe_km_per_kg: float,
    h2_wtt_kg_co2e_per_kg: float | None = None,
    k_rw: float = 1.0,
) -> float:
    """FCEV use-phase CO2e from sourced hydrogen WTT intensity (no tailpipe CO2)."""
    distance = _nonnegative(lifetime_km, "lifetime distance")
    economy = _positive(h2_fe_km_per_kg, "hydrogen fuel economy")
    adjustment = _positive(k_rw, "real-world efficiency ratio")
    if h2_wtt_kg_co2e_per_kg is None:
        raise ValueError("FCEV requires a sourced hydrogen WTT factor in kg CO2e/kg H2")
    wtt = _nonnegative(h2_wtt_kg_co2e_per_kg, "hydrogen WTT factor")
    return _nonnegative(distance / (economy * adjustment) * wtt, "FCEV use phase result")


def use_phase_cng(
    lifetime_km: float,
    fuel_economy_km_per_kg: float,
    ef_fuel_kg_per_gj: float,
    ncv_mj_per_kg: float,
    k_rw: float = 1.0,
) -> float:
    """CNG combustion CO2 using mass-based fuel economy and NCV (no volume conversion)."""
    distance = _nonnegative(lifetime_km, "lifetime distance")
    economy = _positive(fuel_economy_km_per_kg, "CNG fuel economy")
    ef = _nonnegative(ef_fuel_kg_per_gj, "CNG fuel emission factor")
    ncv = _positive(ncv_mj_per_kg, "CNG net calorific value")
    adjustment = _positive(k_rw, "real-world efficiency ratio")
    fuel_kg = distance / (economy * adjustment)
    co2_kg_per_kg_fuel = ef * ncv / 1000.0
    return _nonnegative(fuel_kg * co2_kg_per_kg_fuel, "CNG use phase result")


def normalize_functional_unit_intensity(
    total_kg_co2e: float,
    lifetime_km: float,
    *,
    functional_unit: str = "vkm",
    load_factor: float = 1.0,
) -> float:
    """Convert total lifecycle kg CO2e to per-vkm, per-pkm, or per-tkm intensity."""
    total = _nonnegative(total_kg_co2e, "total kg CO2e")
    distance = _positive(lifetime_km, "lifetime distance")
    load = _positive(load_factor, "load factor")
    if functional_unit == "vkm":
        return total / distance
    if functional_unit in {"pkm", "tkm"}:
        return total / (distance * load)
    raise ValueError(f"Unsupported functional_unit: {functional_unit!r}")
