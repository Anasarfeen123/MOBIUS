"""Track 1 parameter names, units, and scoped vehicle/fuel resolution."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from math import floor, isfinite, log10
from typing import Any

# The published economy is for the XLE. The canonical India pilot uses it
# conditionally because an India-specific measurement is unavailable.
_MIRAI_PROXY_IDENTITIES = {
    ("Toyota", "Mirai", "XLE"),
    ("Toyota", "Mirai", "Hydrogen FCEV (India Pilot)"),
}

ALIASES = {
    "charging_efficiency": "eta_chg",
    "td_loss_share": "lambda_td",
    "petrol_density": "density",
    "petrol_ncv": "ncv",
    "petrol_co2_ef": "ef_fuel",
    "h2_fe": "fe_test",
    "h2_ef": "h2_wtt_kg_co2e_per_kg",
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

_PETROL_FAMILY_POWERTRAINS = frozenset({"ICE_PETROL", "HEV", "FFV", "PHEV"})

_UNIT_CONVERSIONS: dict[tuple[str, str], tuple[float, str]] = {
    ("density", "kg/m3"): (0.001, "value * 0.001 (kg/m3 -> kg/L)"),
    ("ef_fuel", "kg CO2/TJ"): (0.001, "value * 0.001 (kg CO2/TJ -> kg CO2/GJ)"),
    ("grid_ef", "tCO2/MWh"): (1.0, "value * 1.0 (tCO2/MWh -> kg CO2/kWh)"),
}


def normalize_required_parameters(
    required: Sequence[str], powertrain_code: str, *, synthetic: bool
) -> list[str]:
    """Use the production solver's hydrogen input names in execution and coverage."""
    if not synthetic and powertrain_code == "FCEV" and set(required) == {"h2_ef", "h2_fe", "k_rw"}:
        return ["fe_test", "k_rw", "h2_wtt_kg_co2e_per_kg"]
    return list(required)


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


def canonical_parameter(
    row: Mapping[str, Any], *, target_code: str | None = None
) -> dict[str, Any]:
    """Normalize only documented, dimensionally equivalent source units."""
    item = dict(row)
    original = str(item["code"])
    code = target_code or ALIASES.get(original, original)
    unit = str(item["unit_symbol"])
    item["original_unit_symbol"] = unit
    item["conversion_expression"] = None
    expected = EXPECTED_UNITS.get(code)
    if expected is not None and unit != expected:
        conv = _UNIT_CONVERSIONS.get((code, unit))
        if conv is None:
            raise ValueError(f"unsupported unit {unit} for {original}")
        factor, expr = conv
        for key in ("base_value", "low_value", "high_value"):
            if item.get(key) is not None:
                item[key] = float(item[key]) * factor
        item["unit_symbol"] = expected
        item["conversion_expression"] = expr
    item["code"] = code
    item["original_code"] = original
    return item


def cohort_for_variant(subcategory_code: str, powertrain_code: str) -> str | None:
    """Map subcategory + powertrain to the CEEW-2025 conditional cohort key."""
    if subcategory_code.startswith("2W_"):
        return "2w"
    if subcategory_code == "3W_GOODS":
        return "3w-g"
    if subcategory_code == "3W_PASSENGER":
        return "3w-p"
    if subcategory_code in {"CAR_SUV", "CAR_COMPACT_SUV"}:
        return "suv"
    if subcategory_code.startswith("CAR_") and powertrain_code != "FCEV":
        return "4w"
    if subcategory_code.startswith("BUS_"):
        return "bus"
    if subcategory_code.startswith("LGV_"):
        return "lgv"
    if subcategory_code.startswith("MHGV_"):
        return "hgv"
    return None


_H2_PATHWAY_CODES: dict[str, dict[str, str]] = {
    "passenger": {
        "blue": "research-canonical-h2-india-icct2021-passenger-blue",
        "green": "research-canonical-h2-india-icct2021-passenger-green",
        "grey": "research-canonical-h2-india-icct2021-passenger-grey",
    },
    "hdv": {
        "green": "research-canonical-h2-india-icct2024-hdv-green",
        "grey": "research-canonical-h2-india-icct2024-hdv-grey",
    },
}


def hydrogen_segment_for_subcategory(subcategory_code: str) -> str | None:
    """Map vehicle subcategory to registered India hydrogen WTT pathway segment."""
    if subcategory_code.startswith("CAR_"):
        return "passenger"
    if subcategory_code.startswith(("BUS_", "MHGV_")):
        return "hdv"
    return None


def _is_permitted_param(
    row: Mapping[str, Any], *, allow_internal: bool, allow_zero: bool = False
) -> bool:
    if row.get("source_id") is None:
        return False
    if row.get("may_store_values") is not True or row.get("may_transform_values") is not True:
        return False
    if not allow_internal and row.get("may_redistribute_values") is not True:
        return False
    val = row.get("base_value")
    if val is None or not isfinite(float(val)):
        return False
    return float(val) >= 0 if allow_zero else float(val) > 0


def _spec_eligible(
    spec: Mapping[str, Any],
    *,
    expected_unit: str,
    validation_mode: str,
    allow_internal: bool,
) -> bool:
    if spec.get("source_id") is None or not str(spec.get("locator") or "").strip():
        return False
    if spec.get("may_store_values") is not True or spec.get("may_transform_values") is not True:
        return False
    if str(spec.get("unit_symbol") or "").strip().casefold() != expected_unit.casefold():
        return False
    val = spec.get("value")
    if val is None or not isfinite(float(val)) or float(val) <= 0:
        return False
    if validation_mode == "PUBLICATION":
        return (
            bool(spec.get("is_exact_oem_verified")) and spec.get("may_redistribute_values") is True
        )
    if not allow_internal and spec.get("may_redistribute_values") is not True:
        return False
    return bool(spec.get("is_exact_oem_verified") or spec.get("is_internal_permitted"))


def should_use_scoped_resolution(
    raw_parameters: Sequence[Any],
    *,
    canonical_enabled: bool,
    synthetic: bool,
) -> bool:
    """Use scoped resolution in canonical mode or when mixed fuel/cohort parameters exist."""
    if synthetic:
        return False
    if canonical_enabled:
        return True
    codes = {str(r["code"]) for r in raw_parameters}
    mixed_markers = {
        "diesel_density",
        "diesel_ncv_india_ghgpi",
        "cng_ncv_india_ghgpi",
        "research-canonical-diesel-combustion-co2",
        "research-canonical-cng-combustion-co2",
    }
    if codes & mixed_markers or any(c.startswith("research-ceew-2025-") for c in codes):
        return True
    return "fe_test" not in codes and ("petrol_density" in codes and "density" in codes)


def resolve_scoped_parameters(
    *,
    raw_parameters: Sequence[Any],
    variant_specs: Sequence[Any],
    powertrain_code: str,
    subcategory_code: str,
    validation_mode: str,
    allow_internal_educational_use: bool,
    user_assumptions: Collection[str] | Mapping[str, Any],
    hydrogen_pathway: str | None = None,
    vehicle_identity: tuple[str, str, str] | None = None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Resolve vehicle-specific and fuel-specific parameters deterministically."""
    by_code: dict[str, dict[str, Any]] = {str(r["code"]): dict(r) for r in raw_parameters}
    spec_by_code: dict[str, dict[str, Any]] = {str(s["code"]): dict(s) for s in variant_specs}
    indexed: dict[str, dict[str, Any]] = {}
    warnings: list[dict[str, Any]] = []
    provenance: dict[str, dict[str, Any]] = {}

    def _bind(
        effective_code: str,
        raw_row: Mapping[str, Any],
        *,
        tier: str,
        applicability: str,
        extra_note: str | None = None,
    ) -> None:
        norm = canonical_parameter(raw_row, target_code=effective_code)
        norm["resolution_tier"] = tier
        norm["applicability"] = applicability
        indexed[effective_code] = norm
        provenance[effective_code] = {
            "original_code": norm["original_code"],
            "effective_code": effective_code,
            "source_id": str(norm["source_id"]) if norm.get("source_id") else None,
            "unit_symbol": norm["unit_symbol"],
            "original_unit_symbol": norm["original_unit_symbol"],
            "conversion_expression": norm["conversion_expression"],
            "resolution_tier": tier,
            "applicability": applicability,
            **({"note": extra_note} if extra_note else {}),
        }

    # 1. Shared grid, charging, T&D, and general parameters (skipping fuel/cohort-specific codes)
    fuel_and_cohort_prefixes = (
        "petrol_",
        "diesel_",
        "cng_",
        "research-ceew-2025-",
        "research-canonical-",
        # Independent literature benchmarks are not default calculation inputs.
        "research-benchmark-",
        # Catalogue references and statutory targets are retained for evidence review.
        "ref_wolff2020_",
        "eol-bwm-",
        "eol-elv-",
    )
    skip_direct = {"density", "ncv", "ef_fuel", "eta_batt", "fe_test", "h2_fe", "h2_ef"}
    for code, row in sorted(by_code.items()):
        if code in skip_direct or code.startswith(fuel_and_cohort_prefixes):
            continue
        target = ALIASES.get(code, code)
        if target in indexed:
            continue
        try:
            _bind(target, row, tier="dataset_parameter", applicability="shared")
        except ValueError:
            continue

    # 2. Fuel-specific density, NCV, and combustion EF (never mix petrol/diesel/CNG)
    if powertrain_code in _PETROL_FAMILY_POWERTRAINS:
        for eff, candidates in (
            ("density", ("petrol_density", "density")),
            ("ncv", ("petrol_ncv", "ncv")),
            ("ef_fuel", ("petrol_co2_ef", "ef_fuel")),
        ):
            for c in candidates:
                if c in by_code:
                    _bind(
                        eff,
                        by_code[c],
                        tier="fuel_specific_parameter",
                        applicability=powertrain_code,
                    )
                    break
    elif powertrain_code == "ICE_DIESEL":
        for eff, src_code in (
            ("density", "diesel_density"),
            ("ncv", "diesel_ncv_india_ghgpi"),
            ("ef_fuel", "research-canonical-diesel-combustion-co2"),
            ("research-canonical-diesel-wtt-co2e", "research-canonical-diesel-wtt-co2e"),
        ):
            if src_code in by_code:
                _bind(
                    eff,
                    by_code[src_code],
                    tier="fuel_specific_parameter",
                    applicability="ICE_DIESEL",
                )
    elif powertrain_code == "CNG":
        for eff, src_code in (
            ("ncv", "cng_ncv_india_ghgpi"),
            ("ef_fuel", "research-canonical-cng-combustion-co2"),
        ):
            if src_code in by_code:
                _bind(eff, by_code[src_code], tier="fuel_specific_parameter", applicability="CNG")

    # 3. Hydrogen WTT explicit pathway selection & missing-evidence guard
    if powertrain_code == "FCEV":
        if hydrogen_pathway is not None:
            if "h2_wtt_kg_co2e_per_kg" in user_assumptions:
                raise ValueError(
                    "hydrogen_pathway cannot be combined with h2_wtt_kg_co2e_per_kg user_assumption"
                )
            segment = hydrogen_segment_for_subcategory(subcategory_code)
            segment_pathways = _H2_PATHWAY_CODES.get(segment or "", {})
            param_code = segment_pathways.get(hydrogen_pathway)
            if param_code is None:
                available = ", ".join(sorted(segment_pathways)) or "none"
                raise ValueError(
                    f"Hydrogen pathway '{hydrogen_pathway}' is not available for "
                    f"{subcategory_code} FCEV (available: {available})."
                )
            h2_row = by_code.get(param_code)
            if h2_row is None:
                raise ValueError(
                    f"Hydrogen pathway parameter '{param_code}' is not registered in this dataset."
                )
            if (
                not str(h2_row.get("locator") or "").strip()
                or str(h2_row.get("verification") or "") != "verified"
                or not _is_permitted_param(
                    h2_row,
                    allow_internal=(
                        allow_internal_educational_use and validation_mode != "PUBLICATION"
                    ),
                    allow_zero=True,
                )
            ):
                raise ValueError(
                    f"Hydrogen pathway '{param_code}' failed source-rights, locator, or "
                    "verification gate."
                )
            _bind(
                "h2_wtt_kg_co2e_per_kg",
                h2_row,
                tier="explicit_hydrogen_pathway",
                applicability=f"{subcategory_code}:FCEV:{hydrogen_pathway}",
                extra_note=(
                    f"Explicit modeled India hydrogen WTT pathway '{hydrogen_pathway}' "
                    f"({param_code}); modeled scenario only, not an actual pilot fuel measurement."
                ),
            )
            provenance["h2_wtt_kg_co2e_per_kg"]["hydrogen_pathway"] = hydrogen_pathway
            provenance["h2_wtt_kg_co2e_per_kg"]["citation_key"] = h2_row.get("citation_key")
            provenance["h2_wtt_kg_co2e_per_kg"]["locator"] = h2_row.get("locator")
            warnings.append(
                {
                    "rule_code": "HYDROGEN_PATHWAY_SCENARIO_DISCLOSURE",
                    "severity": "WARNING",
                    "field": "h2_wtt_kg_co2e_per_kg",
                    "message": (
                        f"Using explicit modeled hydrogen pathway '{hydrogen_pathway}' via "
                        f"{param_code} ({indexed['h2_wtt_kg_co2e_per_kg']['base_value']} "
                        f"kg CO2e/kg H2; source: {h2_row.get('citation_key') or 'unknown'} "
                        f"{h2_row.get('locator')}); modeled scenario only, not an actual pilot "
                        "fuel measurement."
                    ),
                }
            )
        else:
            for src_code in ("h2_wtt_kg_co2e_per_kg", "h2_ef"):
                if src_code in by_code:
                    _bind(
                        "h2_wtt_kg_co2e_per_kg",
                        by_code[src_code],
                        tier="fuel_specific_parameter",
                        applicability="FCEV",
                    )
                    break

    # 4. Vehicle-specific economy vs conditional segment-average cohort resolution
    cohort = cohort_for_variant(subcategory_code, powertrain_code)
    cohort_code = (
        f"research-ceew-2025-{cohort}-{powertrain_code.lower().replace('_', '-')}-economy"
        if cohort is not None
        else None
    )

    if powertrain_code == "BEV":
        wh_spec = spec_by_code.get("energy_consumption_wh_per_km")
        if wh_spec and _spec_eligible(
            wh_spec,
            expected_unit="Wh/km",
            validation_mode=validation_mode,
            allow_internal=allow_internal_educational_use,
        ):
            wh_val = float(wh_spec["value"])
            synth_row = {
                **wh_spec,
                "code": "energy_consumption_wh_per_km",
                "description": "Battery-side energy economy converted from Wh/km",
                "unit_symbol": "km/kWh",
                "base_value": 1000.0 / wh_val,
                "low_value": None,
                "high_value": None,
                "reference_period": None,
                "verification": "verified",
                "publication_status": "draft",
                "source_type": "manufacturer",
                "origin": "india",
                "transformation": "unit_conversion",
                "estimation_basis": "declared",
            }
            _bind(
                "eta_batt",
                synth_row,
                tier="vehicle_specification",
                applicability=f"{subcategory_code}:BEV",
                extra_note=(
                    "1000.0 / energy_consumption_wh_per_km (Wh/km -> km/kWh); "
                    "charging/T&D losses applied once"
                ),
            )
            provenance["eta_batt"]["original_unit_symbol"] = "Wh/km"
            provenance["eta_batt"]["conversion_expression"] = (
                "1000.0 / energy_consumption_wh_per_km (Wh/km -> km/kWh)"
            )
        elif (
            validation_mode == "HACKATHON"
            and allow_internal_educational_use
            and cohort_code
            and cohort_code in by_code
            and by_code[cohort_code].get("verification") == "verified"
            and by_code[cohort_code].get("origin") != "foreign_or_generic"
            and _is_permitted_param(
                by_code[cohort_code], allow_internal=allow_internal_educational_use
            )
            and str(by_code[cohort_code].get("unit_symbol")) == "km/kWh"
            and str(by_code[cohort_code].get("locator") or "").strip()
        ):
            _bind(
                "eta_batt",
                by_code[cohort_code],
                tier="conditional_segment_average",
                applicability=f"{subcategory_code}:BEV",
                extra_note=(
                    "Segment-average km/kWh proxy; eta_chg and lambda_td applied once downstream"
                ),
            )
            warnings.append(
                {
                    "rule_code": "BEV_BOUNDARY_AND_COHORT_DISCLOSURE",
                    "severity": "WARNING",
                    "field": "eta_batt",
                    "message": (
                        f"Using conditional segment-average BEV economy {cohort_code} "
                        f"({indexed['eta_batt']['base_value']} km/kWh); charging-loss boundary "
                        "requires review and eta_chg/lambda_td are applied once."
                    ),
                }
            )
        elif (
            "eta_batt" in by_code
            and "energy_consumption_wh_per_km" not in user_assumptions
            and (validation_mode == "HACKATHON" or cohort_code is None)
        ):
            # Legacy dataset-level eta_batt fallback when no cohort/spec exists
            _bind("eta_batt", by_code["eta_batt"], tier="dataset_parameter", applicability="BEV")
    else:
        expected_fe_unit = _EXPECTED_FUEL_ECONOMY_UNITS.get(powertrain_code)
        req_spec_code = (
            "arai_fuel_efficiency_km_per_kg"
            if powertrain_code in {"CNG", "FCEV"}
            else "arai_fuel_efficiency_kmpl"
        )
        fe_spec = spec_by_code.get(req_spec_code)
        if (
            fe_spec
            and expected_fe_unit
            and _spec_eligible(
                fe_spec,
                expected_unit=expected_fe_unit,
                validation_mode=validation_mode,
                allow_internal=allow_internal_educational_use,
            )
        ):
            spec_param = {
                **fe_spec,
                "code": req_spec_code,
                "description": f"Vehicle-specific fuel economy ({req_spec_code})",
                "unit_symbol": expected_fe_unit,
                "base_value": float(fe_spec["value"]),
                "low_value": None,
                "high_value": None,
                "reference_period": None,
                "verification": "verified",
                "publication_status": "draft",
                "source_type": "manufacturer",
                "origin": "india",
                "transformation": "none",
                "estimation_basis": (
                    fe_spec["quality"].get("estimation_basis")
                    if isinstance(fe_spec.get("quality"), dict)
                    else "declared"
                ),
            }
            _bind(
                "fe_test",
                spec_param,
                tier="vehicle_specification",
                applicability=f"{subcategory_code}:{powertrain_code}",
            )
            if not fe_spec.get("is_exact_oem_verified"):
                warnings.append(
                    {
                        "rule_code": "ESTIMATED_VEHICLE_SPEC_ECONOMY",
                        "severity": "WARNING",
                        "field": "fe_test",
                        "message": (
                            f"Using non-OEM research vehicle specification {req_spec_code} "
                            f"({spec_param['base_value']} {expected_fe_unit}); "
                            "not certified for publication."
                        ),
                    }
                )
        elif (
            validation_mode == "HACKATHON"
            and allow_internal_educational_use
            and cohort_code
            and cohort_code in by_code
            and expected_fe_unit
            and by_code[cohort_code].get("verification") == "verified"
            and by_code[cohort_code].get("origin") != "foreign_or_generic"
            and _is_permitted_param(
                by_code[cohort_code], allow_internal=allow_internal_educational_use
            )
            and str(by_code[cohort_code].get("unit_symbol")) == expected_fe_unit
            and str(by_code[cohort_code].get("locator") or "").strip()
        ):
            _bind(
                "fe_test",
                by_code[cohort_code],
                tier="conditional_segment_average",
                applicability=f"{subcategory_code}:{powertrain_code}",
                extra_note=(
                    "Conditional CEEW-2025 segment-average proxy; "
                    "not a certified vehicle specification"
                ),
            )
            warnings.append(
                {
                    "rule_code": "CONDITIONAL_SEGMENT_AVERAGE_PROXY",
                    "severity": "WARNING",
                    "field": "fe_test",
                    "message": (
                        f"Using conditional segment-average proxy {cohort_code} "
                        f"({indexed['fe_test']['base_value']} {expected_fe_unit}); "
                        "not a certified vehicle specification."
                    ),
                }
            )
        elif (
            validation_mode == "HACKATHON"
            and allow_internal_educational_use
            and powertrain_code == "FCEV"
            and vehicle_identity in _MIRAI_PROXY_IDENTITIES
            and subcategory_code.startswith("CAR_")
            and "research-canonical-mirai-2024-us-xle-economy" in by_code
            and _is_permitted_param(
                by_code["research-canonical-mirai-2024-us-xle-economy"],
                allow_internal=allow_internal_educational_use,
            )
            and str(by_code["research-canonical-mirai-2024-us-xle-economy"].get("unit_symbol"))
            == "km/kg"
        ):
            mirai_p = by_code["research-canonical-mirai-2024-us-xle-economy"]
            _bind(
                "fe_test",
                mirai_p,
                tier="conditional_foreign_reference",
                applicability=f"{subcategory_code}:FCEV",
                extra_note=(
                    "US EPA/DOE 2024 Mirai XLE rating (115.872768 km/kg); "
                    "conditional foreign-market reference, not India-certified"
                ),
            )
            warnings.append(
                {
                    "rule_code": "FOREIGN_MARKET_ECONOMY_PROXY",
                    "severity": "WARNING",
                    "field": "fe_test",
                    "message": (
                        "Using conditional US EPA/DOE 2024 Mirai XLE reference "
                        f"({indexed['fe_test']['base_value']} km/kg); "
                        "not an India-certified specification."
                    ),
                }
            )
        elif "fe_test" in by_code:
            _bind(
                "fe_test",
                by_code["fe_test"],
                tier="dataset_parameter",
                applicability=powertrain_code,
            )
        elif "h2_fe" in by_code and powertrain_code == "FCEV":
            _bind("fe_test", by_code["h2_fe"], tier="dataset_parameter", applicability="FCEV")

    return indexed, warnings, provenance


def slider_step(low: float | None, high: float | None) -> float:
    """A power-of-ten step giving about 100 positions across a sourced range; 0 without one."""
    if low is None or high is None or not (isfinite(low) and isfinite(high)) or high <= low:
        return 0
    return float(10 ** floor(log10((high - low) / 100)))
