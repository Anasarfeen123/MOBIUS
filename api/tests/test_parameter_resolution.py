"""Track 1 record names and units resolve to the exact solver inputs."""

from pathlib import Path

import pytest
import yaml

from app.parameter_resolution import (
    canonical_parameter,
    normalize_required_parameters,
    resolve_scoped_parameters,
    slider_step,
)

RECORDS = Path(__file__).resolve().parents[2] / "data" / "records" / "parameters"


@pytest.mark.parametrize(
    ("source", "target", "base", "unit"),
    [
        ("charging_efficiency", "eta_chg", 0.870, "fraction"),
        ("td_loss_share", "lambda_td", 0.1763, "fraction"),
        ("petrol_density", "density", 0.7475, "kg/L"),
        ("petrol_ncv", "ncv", 44.3, "MJ/kg"),
        ("petrol_co2_ef", "ef_fuel", 69.3, "kg CO2/GJ"),
    ],
)
def test_actual_track1_record_units(source: str, target: str, base: float, unit: str) -> None:
    record = yaml.safe_load((RECORDS / f"{source}.yaml").read_text())
    row = canonical_parameter(
        {
            "code": record["code"],
            "unit_symbol": record["unit"],
            "base_value": record["value"],
            "low_value": record["range"]["low"],
            "high_value": record["range"]["high"],
            "locator": record["source"]["locator"],
        }
    )
    assert row["code"] == target
    assert row["base_value"] == pytest.approx(base)
    assert row["unit_symbol"] == unit
    assert row["original_code"] == source
    assert row["locator"] == record["source"]["locator"]


def test_unknown_unit_fails_closed() -> None:
    with pytest.raises(ValueError, match="unsupported unit"):
        canonical_parameter({"code": "petrol_density", "unit_symbol": "gallon"})


@pytest.mark.parametrize(
    ("low", "high", "step"),
    [(0.8, 0.95, 0.001), (150_000, 200_000, 100), (13, 17.44, 0.01), (None, 1, 0), (2, 2, 0)],
)
def test_slider_step_spans_about_one_hundred_positions(
    low: float | None, high: float | None, step: float
) -> None:
    assert slider_step(low, high) == pytest.approx(step)


@pytest.mark.parametrize(
    ("powertrain", "subcategory"),
    [("BEV", "2W_SCOOTER"), ("ICE_PETROL", "CAR_HATCHBACK"), ("FCEV", "BUS_URBAN")],
)
@pytest.mark.parametrize("mode", ["HACKATHON", "RESEARCH", "PUBLICATION"])
def test_reference_benchmarks_do_not_change_scoped_inputs(
    powertrain: str, subcategory: str, mode: str
) -> None:
    """Unused literature references must not enter snapshots or source-rights checks."""
    common = {
        "code": "grid_ef",
        "unit_symbol": "kg CO2/kWh",
        "base_value": 0.7,
        "source_id": "shared-grid-source",
    }
    benchmark = {
        "code": "research-benchmark-icct2024-cng-wtw-2023",
        "unit_symbol": "kg CO2e/TJ",
        "base_value": 68600.0,
        "source_id": "restricted-benchmark-source",
        "may_store_values": True,
        "may_transform_values": True,
        "may_redistribute_values": False,
    }
    kwargs = {
        "variant_specs": [],
        "powertrain_code": powertrain,
        "subcategory_code": subcategory,
        "validation_mode": mode,
        "allow_internal_educational_use": mode == "HACKATHON",
        "user_assumptions": set(),
    }
    baseline = resolve_scoped_parameters(raw_parameters=[common], **kwargs)
    references = [
        benchmark,
        {**benchmark, "code": "ref_wolff2020_ice_engine_steel"},
        {**benchmark, "code": "eol-bwm-ev-recycled-content-2030-31"},
        {**benchmark, "code": "eol-elv-transport-fy2030-31"},
    ]
    with_benchmark = resolve_scoped_parameters(raw_parameters=[common, *references], **kwargs)
    assert with_benchmark == baseline
    assert "grid_ef" in with_benchmark[0]


@pytest.mark.parametrize(
    ("code", "origin", "verification", "applicable"),
    [
        ("research-ceew-2025-suv-ice-petrol-economy", "india", "verified", True),
        ("research-ceew-2025-4w-ice-petrol-economy", "india", "verified", False),
        ("research-ceew-2025-suv-ice-diesel-economy", "india", "verified", False),
        ("research-ceew-2025-suv-ice-petrol-economy", "foreign_or_generic", "verified", False),
        ("research-ceew-2025-suv-ice-petrol-economy", "india", "unverified", False),
    ],
)
def test_cohort_economy_requires_matching_verified_evidence(
    code: str, origin: str, verification: str, applicable: bool
) -> None:
    indexed, _, provenance = resolve_scoped_parameters(
        raw_parameters=[
            {
                "code": code,
                "origin": origin,
                "verification": verification,
                "unit_symbol": "km/L",
                "base_value": 10.0,
                "locator": "Table 2",
                "source_id": "cohort-source",
                "may_store_values": True,
                "may_transform_values": True,
            }
        ],
        variant_specs=[],
        powertrain_code="ICE_PETROL",
        subcategory_code="CAR_COMPACT_SUV",
        validation_mode="HACKATHON",
        allow_internal_educational_use=True,
        user_assumptions=(),
    )
    assert ("fe_test" in indexed) is applicable
    if applicable:
        assert provenance["fe_test"]["resolution_tier"] == "conditional_segment_average"


@pytest.mark.parametrize(
    ("source_code", "effective_code", "unit", "value"),
    [
        ("h2_ef", "h2_wtt_kg_co2e_per_kg", "kg CO2e/kg H2", 4.2),
        ("h2_fe", "fe_test", "km/kg", 115.872768),
    ],
)
def test_legacy_hydrogen_alias_preserves_the_quantity(
    source_code: str, effective_code: str, unit: str, value: float
) -> None:
    row = canonical_parameter({"code": source_code, "unit_symbol": unit, "base_value": value})
    assert (row["code"], row["unit_symbol"], row["base_value"]) == (effective_code, unit, value)


@pytest.mark.parametrize(
    ("identity", "powertrain", "subcategory", "mode", "uses_proxy"),
    [
        (
            ("Toyota", "Mirai", "Hydrogen FCEV (India Pilot)"),
            "FCEV",
            "CAR_SEDAN",
            "HACKATHON",
            True,
        ),
        (("Other manufacturer", "Other sedan", "Base"), "FCEV", "CAR_SEDAN", "HACKATHON", False),
        (("Tata", "Starbus", "H2"), "FCEV", "BUS_CITY", "HACKATHON", False),
        (("Tata", "Nexon", "Petrol"), "ICE_PETROL", "CAR_SEDAN", "HACKATHON", False),
        (
            ("Toyota", "Mirai", "Hydrogen FCEV (India Pilot)"),
            "FCEV",
            "CAR_SEDAN",
            "PUBLICATION",
            False,
        ),
    ],
)
def test_mirai_foreign_economy_is_scoped_to_the_screening_variant(
    identity: tuple[str, str, str], powertrain: str, subcategory: str, mode: str, uses_proxy: bool
) -> None:
    indexed, warnings, provenance = resolve_scoped_parameters(
        raw_parameters=[
            {
                "code": "research-canonical-mirai-2024-us-xle-economy",
                "unit_symbol": "km/kg",
                "base_value": 115.872768,
                "source_id": "epa-doe",
                "may_store_values": True,
                "may_transform_values": True,
                "may_redistribute_values": True,
            }
        ],
        variant_specs=[],
        vehicle_identity=identity,
        powertrain_code=powertrain,
        subcategory_code=subcategory,
        validation_mode=mode,
        allow_internal_educational_use=True,
        user_assumptions=(),
    )
    assert ("fe_test" in indexed) is uses_proxy
    if uses_proxy:
        assert provenance["fe_test"]["resolution_tier"] == "conditional_foreign_reference"
        assert warnings[0]["rule_code"] == "FOREIGN_MARKET_ECONOMY_PROXY"


def test_legacy_hydrogen_profile_matches_production_coverage() -> None:
    legacy = ["h2_ef", "h2_fe", "k_rw"]
    assert normalize_required_parameters(legacy, "FCEV", synthetic=False) == [
        "fe_test",
        "k_rw",
        "h2_wtt_kg_co2e_per_kg",
    ]
    assert normalize_required_parameters(legacy, "FCEV", synthetic=True) == legacy
    assert normalize_required_parameters(legacy, "BEV", synthetic=False) == legacy
    modern = ["fe_test", "k_rw", "h2_wtt_kg_co2e_per_kg"]
    assert normalize_required_parameters(modern, "FCEV", synthetic=False) == modern
