"""Source-neutral maintenance events; no refill or emissions assumptions."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from math import isfinite
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

EPSILON = 1e-9


class MaintenanceSchedule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component: str = Field(min_length=1)
    operation: Literal["inspection", "replacement", "rotation"]
    distance_interval_km: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    time_interval_months: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    explicit_km_milestones: list[float] = Field(default_factory=list)
    explicit_month_milestones: list[float] = Field(default_factory=list)

    @model_validator(mode="after")
    def schedule_shape(self) -> MaintenanceSchedule:
        explicit = self.explicit_km_milestones or self.explicit_month_milestones
        if explicit:
            if (
                self.distance_interval_km is not None
                or self.time_interval_months is not None
                or len(self.explicit_km_milestones) != len(self.explicit_month_milestones)
            ):
                raise ValueError("explicit milestones require paired distance/time and no interval")
            for values in (self.explicit_km_milestones, self.explicit_month_milestones):
                if any(not isfinite(v) or v <= 0 for v in values) or any(
                    current >= following for current, following in pairwise(values)
                ):
                    raise ValueError("explicit milestones must be finite, positive and increasing")
        elif self.distance_interval_km is None and self.time_interval_months is None:
            raise ValueError("a recurring schedule needs distance or time")
        return self


@dataclass(frozen=True)
class MaintenanceEvent:
    component: str
    operation: Literal["inspection", "replacement", "rotation"]
    month: float
    cumulative_distance_km: float
    trigger: Literal["distance", "time", "both"]


def schedule_events(
    schedule: MaintenanceSchedule, cumulative_distance_km: Sequence[float]
) -> list[MaintenanceEvent]:
    """Use piecewise-linear cumulative distance at monthly boundaries.

    Month zero must be zero. An event exactly at the final month/distance is
    included. Initial fitment at month zero is excluded. No quantities are
    inferred from the event count.
    """
    distances = list(cumulative_distance_km)
    if (
        len(distances) < 2
        or distances[0] != 0
        or any(not isfinite(value) or value < 0 for value in distances)
        or any(a > b for a, b in pairwise(distances))
    ):
        raise ValueError("monthly cumulative distance must start at zero and not decrease")
    horizon = float(len(distances) - 1)

    def distance_at(month: float) -> float:
        if month >= horizon:
            return distances[-1]
        index = int(month)
        return distances[index] + (distances[index + 1] - distances[index]) * (month - index)

    def month_at(distance: float) -> float:
        if distance > distances[-1] + EPSILON:
            return float("inf")
        for index, (start, end) in enumerate(pairwise(distances)):
            if start < distance <= end:
                return index + (distance - start) / (end - start)
        return float("inf")

    def make_event(month: float, distance_time: float, time_time: float) -> MaintenanceEvent:
        trigger: Literal["distance", "time", "both"]
        if abs(distance_time - time_time) <= EPSILON:
            trigger = "both"
        elif distance_time < time_time:
            trigger = "distance"
        else:
            trigger = "time"
        return MaintenanceEvent(
            schedule.component, schedule.operation, month, distance_at(month), trigger
        )

    events = []
    if schedule.explicit_km_milestones:
        for distance, month_limit in zip(
            schedule.explicit_km_milestones, schedule.explicit_month_milestones, strict=True
        ):
            distance_time = month_at(distance)
            event_time = min(distance_time, month_limit)
            if EPSILON < event_time <= horizon + EPSILON:
                events.append(make_event(event_time, distance_time, month_limit))
        return events

    last_month = 0.0
    last_distance = 0.0
    while True:
        distance_time = (
            month_at(last_distance + schedule.distance_interval_km)
            if schedule.distance_interval_km is not None
            else float("inf")
        )
        time_time = (
            last_month + schedule.time_interval_months
            if schedule.time_interval_months is not None
            else float("inf")
        )
        event_time = min(distance_time, time_time)
        if not last_month + EPSILON < event_time <= horizon + EPSILON:
            break
        events.append(make_event(event_time, distance_time, time_time))
        last_month = event_time
        last_distance = distance_at(event_time)
    return events
