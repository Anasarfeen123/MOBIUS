import pytest
from pydantic import ValidationError

from app.maintenance_schedule import MaintenanceSchedule, schedule_events


def test_recurring_retirement_and_initial_fitment_excluded() -> None:
    schedule = MaintenanceSchedule(
        component="synthetic filter",
        operation="replacement",
        distance_interval_km=12000,
        time_interval_months=12,
    )
    events = schedule_events(schedule, [float(month * 1000) for month in range(121)])
    assert len(events) == 9
    assert events[0].month == 12
    assert events[-1].month == 108
    assert all(event.trigger == "both" for event in events)


def test_explicit_milestones_exclude_retirement() -> None:
    schedule = MaintenanceSchedule(
        component="synthetic component",
        operation="inspection",
        explicit_km_milestones=[6000, 24000, 48000],
        explicit_month_milestones=[6, 24, 48],
    )
    events = schedule_events(schedule, [float(month * 1000) for month in range(49)])
    assert [event.month for event in events] == [6, 24]


def test_earliest_trigger_on_nonuniform_distance() -> None:
    schedule = MaintenanceSchedule(
        component="synthetic component",
        operation="replacement",
        distance_interval_km=2500,
        time_interval_months=2,
    )
    events = schedule_events(schedule, [0, 2000, 3000])
    assert len(events) == 1
    assert events[0].month == 1.5
    assert events[0].trigger == "distance"


def test_invalid_inputs() -> None:
    with pytest.raises(ValidationError):
        MaintenanceSchedule(component="x", operation="replacement")
    with pytest.raises(ValidationError):
        MaintenanceSchedule(
            component="x",
            operation="replacement",
            explicit_km_milestones=[10, 10],
            explicit_month_milestones=[1, 2],
        )
    schedule = MaintenanceSchedule(component="x", operation="inspection", time_interval_months=1)
    with pytest.raises(ValueError, match="not decrease"):
        schedule_events(schedule, [0, 2, 1])
