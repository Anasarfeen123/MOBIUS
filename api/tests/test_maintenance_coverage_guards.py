"""Prevent zero-event and extra-component evidence bypasses."""

from dataclasses import replace

import pytest

from app.maintenance_inventory import (
    MaintenanceEvidenceError,
    ReplacementEligibility,
    ReplacementInput,
    calculate_complete_maintenance,
)
from app.maintenance_schedule import MaintenanceSchedule

ENTRY = ReplacementInput(
    2, "kg", 3, "kg", "cradle_to_gate", "test", "quantity", "factor", "provider"
)
ELIGIBLE = ReplacementEligibility(True, True, True, True, True, "a" * 64, "b" * 64)
SCHEDULE = MaintenanceSchedule(component="oil", operation="replacement", time_interval_months=12)


@pytest.mark.parametrize(
    "change",
    [
        {"quantity_per_event": -1},
        {"quantity_per_event": True},
        {"factor_kg_co2e": float("nan")},
        {"factor_kg_co2e": True},
        {"factor_denominator": "L"},
        {"boundary": "combustion_only"},
        {"gwp_set": "wrong"},
        {"provider_code": ""},
        {"quantity_source": ""},
    ],
)
def test_invalid_input_rejected_even_without_events(change):
    with pytest.raises(MaintenanceEvidenceError):
        calculate_complete_maintenance(
            [SCHEDULE],
            [0, 1000],
            {"oil"},
            {"oil": replace(ENTRY, **change)},
            {"oil": ELIGIBLE},
            "test",
        )


def test_extra_schedule_cannot_bypass_eligibility():
    extra = MaintenanceSchedule(component="tyres", operation="replacement", time_interval_months=20)
    with pytest.raises(MaintenanceEvidenceError, match="tyres evidence ineligible"):
        calculate_complete_maintenance(
            [SCHEDULE, extra],
            [0, 1000],
            {"oil"},
            {"oil": ENTRY, "tyres": ENTRY},
            {"oil": ELIGIBLE},
            "test",
        )


def test_duplicate_schedule_rejected_even_without_events():
    with pytest.raises(MaintenanceEvidenceError, match="duplicate"):
        calculate_complete_maintenance(
            [SCHEDULE, SCHEDULE], [0, 1000], {"oil"}, {"oil": ENTRY}, {"oil": ELIGIBLE}, "test"
        )


def test_zero_events_valid():
    assert (
        calculate_complete_maintenance(
            [SCHEDULE], [0, 1000], {"oil"}, {"oil": ENTRY}, {"oil": ELIGIBLE}, "test"
        )
        == ()
    )
