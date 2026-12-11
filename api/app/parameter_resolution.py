"""Track 1 parameter names and units mapped to calculation inputs."""

from collections.abc import Mapping
from math import floor, isfinite, log10
from typing import Any

ALIASES = {
    "charging_efficiency": "eta_chg",
    "td_loss_share": "lambda_td",
    "petrol_density": "density",
    "petrol_ncv": "ncv",
    "petrol_co2_ef": "ef_fuel",
}

EXPECTED_UNITS = {
    "eta_chg": "fraction",
    "lambda_td": "fraction",
    "density": "kg/L",
    "ncv": "MJ/kg",
    "ef_fuel": "kg CO2/GJ",
    "grid_ef": "kg CO2/kWh",
    "uf_ev": "fraction",
}

_EXPECTED_FUEL_ECONOMY_UNITS = {
    "ICE_PETROL": "km/L",
    "ICE_DIESEL": "km/L",
    "HEV": "km/L",
    "FFV": "km/L",
    "LPG": "km/L",
    "CNG": "km/kg",
    "FCEV": "km/kg",
    "PHEV": "km/L",
}


def validate_powertrain_parameter_units(
    powertrain_code: str, parameters: Mapping[str, Mapping[str, Any]]
) -> None:
    """Check fuel-economy and hydrogen upstream parameters against fuel-mass dimensions."""
    expected_fe_unit = _EXPECTED_FUEL_ECONOMY_UNITS.get(powertrain_code)
    fe = parameters.get("fe_test")
    if expected_fe_unit is not None and fe is not None:
        actual = "".join(str(fe.get("unit_symbol", "")).split()).casefold()
        expected = "".join(expected_fe_unit.split()).casefold()
        if actual != expected:
            raise ValueError(
                f"{powertrain_code} fe_test must use {expected_fe_unit}; received "
                f"{fe.get('unit_symbol')}"
            )

    hydrogen = parameters.get("h2_wtt_kg_co2e_per_kg")
    if hydrogen is not None:
        actual = str(hydrogen.get("unit_symbol", "")).replace("₂", "2").replace("ₑ", "e")
        actual = "".join(actual.split()).casefold().replace("co2eq", "co2e")
        if actual != "kgco2e/kgh2":
            raise ValueError(
                "h2_wtt_kg_co2e_per_kg must use kg CO2e/kg H2; "
                f"received {hydrogen.get('unit_symbol')}"
            )


def canonical_parameter(row: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize only documented, dimensionally equivalent source units."""
    item = dict(row)
    original = str(item["code"])
    code = ALIASES.get(original, original)
    unit = str(item["unit_symbol"])
    conversions = {
        ("density", "kg/m3"): 0.001,
        ("ef_fuel", "kg CO2/TJ"): 0.001,
        ("grid_ef", "tCO2/MWh"): 1.0,
    }
    expected = EXPECTED_UNITS.get(code)
    if expected is not None and unit != expected:
        factor = conversions.get((code, unit))
        if factor is None:
            raise ValueError(f"unsupported unit {unit} for {original}")
        for key in ("base_value", "low_value", "high_value"):
            if item.get(key) is not None:
                item[key] = float(item[key]) * factor
        item["unit_symbol"] = expected
    item["code"] = code
    item["original_code"] = original
    return item


def slider_step(low: float | None, high: float | None) -> float:
    """A power-of-ten step giving about 100 positions across a sourced range; 0 without one."""
    if low is None or high is None or not (isfinite(low) and isfinite(high)) or high <= low:
        return 0
    return float(10 ** floor(log10((high - low) / 100)))
