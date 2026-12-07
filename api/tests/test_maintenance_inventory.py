"""Standalone tests using invented test fixtures, not scientific values."""

import unittest
from dataclasses import dataclass, replace

from app.maintenance_inventory import (
    MaintenanceEvidenceError,
    ReplacementEligibility,
    ReplacementInput,
    calculate_complete_maintenance,
    calculate_replacement_production,
)
from app.maintenance_schedule import MaintenanceSchedule


@dataclass
class Event:
    component: str
    operation: str
    month: float


class Tests(unittest.TestCase):
    def setUp(self):
        self.gwp = "test-gwp100"
        self.value = ReplacementInput(
            2,
            "kg",
            3,
            "kg",
            "cradle_to_gate",
            self.gwp,
            "test-quantity",
            "test-factor",
            "test-provider",
        )
        self.event = Event("oil", "replacement", 12)

    def test_count(self):
        out = calculate_replacement_production(
            [self.event, Event("oil", "replacement", 24)], {"oil": self.value}, self.gwp
        )
        self.assertEqual(sum(x.kg_co2e for x in out), 12)

    def test_inspection_rotation(self):
        self.assertEqual(
            calculate_replacement_production(
                [Event("oil", "inspection", 3), Event("tyres", "rotation", 6)], {}, self.gwp
            ),
            (),
        )

    def test_missing(self):
        with self.assertRaises(MaintenanceEvidenceError):
            calculate_replacement_production([self.event], {}, self.gwp)

    def test_units(self):
        with self.assertRaises(MaintenanceEvidenceError):
            calculate_replacement_production(
                [self.event], {"oil": replace(self.value, quantity_unit="L")}, self.gwp
            )

    def test_method(self):
        for patch in (
            {"boundary": "combustion_only"},
            {"gwp_set": "different"},
            {"factor_source": ""},
            {"quantity_per_event": 0},
            {"factor_kg_co2e": float("nan")},
            {"factor_kg_co2e": -1},
        ):
            with self.subTest(patch=patch), self.assertRaises(MaintenanceEvidenceError):
                calculate_replacement_production(
                    [self.event], {"oil": replace(self.value, **patch)}, self.gwp
                )

    def test_duplicate_and_initial_fitment(self):
        for events in ([self.event, self.event], [Event("oil", "replacement", 0)]):
            with self.subTest(events=events), self.assertRaises(MaintenanceEvidenceError):
                calculate_replacement_production(events, {"oil": self.value}, self.gwp)

    def test_no_events(self):
        self.assertEqual(calculate_replacement_production([], {}, self.gwp), ())


if __name__ == "__main__":
    unittest.main()


def test_complete_maintenance_checks_coverage_even_without_events() -> None:
    schedule = MaintenanceSchedule(
        component="synthetic oil", operation="replacement", time_interval_months=12
    )
    entry = ReplacementInput(
        2,
        "kg",
        3,
        "kg",
        "cradle_to_gate",
        "test-gwp100",
        "test-quantity",
        "test-factor",
        "test-provider",
    )
    eligible = ReplacementEligibility(True, True, True, True, True, "a" * 64, "b" * 64)
    with unittest.TestCase().assertRaises(MaintenanceEvidenceError):
        calculate_complete_maintenance(
            [schedule], [0, 1000], {"synthetic oil"}, {}, {}, "test-gwp100"
        )
    with unittest.TestCase().assertRaises(MaintenanceEvidenceError):
        calculate_complete_maintenance(
            [schedule],
            [0, 1000],
            {"synthetic oil"},
            {"synthetic oil": entry},
            {"synthetic oil": replace(eligible, factor_rights=False)},
            "test-gwp100",
        )
    assert (
        calculate_complete_maintenance(
            [schedule],
            [0, 1000],
            {"synthetic oil"},
            {"synthetic oil": entry},
            {"synthetic oil": eligible},
            "test-gwp100",
        )
        == ()
    )
    due = calculate_complete_maintenance(
        [schedule],
        [float(month * 1000) for month in range(13)],
        {"synthetic oil"},
        {"synthetic oil": entry},
        {"synthetic oil": eligible},
        "test-gwp100",
    )
    assert len(due) == 1
    assert (due[0].month, due[0].cumulative_distance_km, due[0].kg_co2e) == (
        12,
        12000,
        6,
    )
