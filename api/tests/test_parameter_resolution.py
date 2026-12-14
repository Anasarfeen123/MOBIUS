"""Track 1 record names and units resolve to the exact solver inputs."""

from pathlib import Path

import pytest
import yaml

from app.parameter_resolution import canonical_parameter, resolve_scoped_parameters, slider_step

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
    with_benchmark = resolve_scoped_parameters(
        raw_parameters=[common, benchmark], **kwargs
    )
    assert with_benchmark == baseline
    assert "grid_ef" in with_benchmark[0]
