"""Regression tests for explicit biogenic CO2 flow identity."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from app.provenance.loader import LoadError, Report, _load_parameter, _resolve_elementary_flow


def test_legacy_fossil_and_co2e_are_unchanged() -> None:
    assert _resolve_elementary_flow("legacy", {}, "co2") == "co2_fossil_air"
    assert _resolve_elementary_flow("legacy", {}, "co2e") == "ghg_co2e_air"


def test_biogenic_combustion_is_separate() -> None:
    record = {
        "code": "ethanol-biogenic",
        "carbon_origin": "biogenic",
        "boundary": "combustion_only",
    }
    assert _resolve_elementary_flow("ethanol", record, "co2") == "co2_biogenic_air"


@pytest.mark.parametrize(
    ("record", "gas"),
    [
        ({"code": "ethanol-biogenic"}, "co2"),
        ({"code": "ethanol-biogenic", "carbon_origin": "fossil"}, "co2"),
        ({"carbon_origin": "unknown"}, "co2"),
        ({"carbon_origin": "biogenic", "boundary": "well_to_wheel"}, "co2"),
        ({"carbon_origin": "biogenic", "boundary": "combustion_only"}, "co2e"),
    ],
)
def test_invalid_carbon_origin_fails_closed(record: dict[str, str], gas: str) -> None:
    with pytest.raises(LoadError):
        _resolve_elementary_flow("bad record", record, gas)


def test_parameter_cannot_silently_drop_carbon_origin() -> None:
    with pytest.raises(LoadError, match="combustion-process field"):
        _load_parameter(
            Mock(),
            "draft-id",
            Path("data/records/parameters/candidate.yaml"),
            {"carbon_origin": "biogenic"},
            {},
            Report(),
        )
