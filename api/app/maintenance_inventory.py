"""Replacement-production accounting. Pure helper, no database or engine access.

Caller resolves eligible, source-linked quantities and factors from a pinned
snapshot. Initial fitment and waste burdens belong to separate stages.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import isfinite
from typing import Literal, Protocol

from app.maintenance_schedule import MaintenanceSchedule, schedule_events


class Event(Protocol):
    @property
    def component(self) -> str: ...

    @property
    def operation(self) -> str: ...

    @property
    def month(self) -> float: ...


class MaintenanceEvidenceError(ValueError):
    pass


@dataclass(frozen=True)
class ReplacementInput:
    quantity_per_event: float
    quantity_unit: Literal["kg", "L", "item"]
    factor_kg_co2e: float
    factor_denominator: Literal["kg", "L", "item"]
    boundary: str
    gwp_set: str
    quantity_source: str
    factor_source: str
    provider_code: str


@dataclass(frozen=True)
class ReplacementContribution:
    component: str
    month: float
    quantity: float
    quantity_unit: str
    kg_co2e: float
    quantity_source: str
    factor_source: str
    provider_code: str
    cumulative_distance_km: float | None = None


@dataclass(frozen=True)
class ReplacementEligibility:
    quantity_verified: bool
    factor_verified: bool
    quantity_rights: bool
    factor_rights: bool
    provider_compatible: bool
    quantity_document_sha256: str
    factor_document_sha256: str


def _validate_input(component: str, entry: ReplacementInput, expected_gwp_set: str) -> float:
    if (
        isinstance(entry.quantity_per_event, bool)
        or isinstance(entry.factor_kg_co2e, bool)
        or not isfinite(entry.quantity_per_event)
        or entry.quantity_per_event <= 0
        or not isfinite(entry.factor_kg_co2e)
        or entry.factor_kg_co2e < 0
        or entry.quantity_unit not in ("kg", "L", "item")
        or entry.quantity_unit != entry.factor_denominator
        or entry.boundary != "cradle_to_gate"
        or entry.gwp_set != expected_gwp_set
        or not all(
            x.strip() for x in (entry.quantity_source, entry.factor_source, entry.provider_code)
        )
    ):
        raise MaintenanceEvidenceError("incompatible replacement input: " + component)
    value = entry.quantity_per_event * entry.factor_kg_co2e
    if not isfinite(value):
        raise MaintenanceEvidenceError("non-finite contribution")
    return value


def calculate_replacement_production(
    events: Iterable[Event],
    inputs: Mapping[str, ReplacementInput],
    expected_gwp_set: str,
) -> tuple[ReplacementContribution, ...]:
    """Only replacement events. No inferred density, unit conversion or missing zero."""
    if not expected_gwp_set.strip():
        raise MaintenanceEvidenceError("missing GWP basis")
    results = []
    seen = set()
    for event in events:
        if event.operation in ("inspection", "rotation"):
            continue
        if event.operation != "replacement":
            raise MaintenanceEvidenceError("unsupported maintenance operation")
        if not event.component or not isfinite(event.month) or event.month <= 0:
            raise MaintenanceEvidenceError("invalid replacement event")
        distance = getattr(event, "cumulative_distance_km", None)
        if distance is not None and (not isfinite(distance) or distance < 0):
            raise MaintenanceEvidenceError("invalid replacement distance")
        key = (event.component, event.month)
        if key in seen:
            raise MaintenanceEvidenceError("duplicate replacement event")
        seen.add(key)
        entry = inputs.get(event.component)
        if entry is None:
            raise MaintenanceEvidenceError("missing input: " + event.component)
        value = _validate_input(event.component, entry, expected_gwp_set)
        results.append(
            ReplacementContribution(
                event.component,
                event.month,
                entry.quantity_per_event,
                entry.quantity_unit,
                value,
                entry.quantity_source,
                entry.factor_source,
                entry.provider_code,
                distance,
            )
        )
    return tuple(results)


def calculate_complete_maintenance(
    schedules: Iterable[MaintenanceSchedule],
    monthly_cumulative_km: list[float],
    required_components: set[str],
    inputs: Mapping[str, ReplacementInput],
    eligibility: Mapping[str, ReplacementEligibility],
    expected_gwp_set: str,
) -> tuple[ReplacementContribution, ...]:
    """Require full eligible replacement coverage even for a zero-event horizon.

    All scheduled replacements must be eligible, not just the required subset.
    Duplicate replacement schedules are ambiguous and therefore refused.
    """
    if not expected_gwp_set.strip():
        raise MaintenanceEvidenceError("missing GWP basis")
    schedule_list = list(schedules)
    if not required_components:
        raise MaintenanceEvidenceError("SOURCE_REQUIRED: required maintenance components missing")
    by_component: dict[str, MaintenanceSchedule] = {}
    for schedule in schedule_list:
        if schedule.operation != "replacement":
            continue
        if schedule.component in by_component:
            raise MaintenanceEvidenceError("duplicate replacement schedule: " + schedule.component)
        by_component[schedule.component] = schedule
    for component in sorted(required_components | set(by_component)):
        if component not in by_component or component not in inputs:
            raise MaintenanceEvidenceError(
                f"SOURCE_REQUIRED: {component} schedule or input missing"
            )
        status = eligibility.get(component)
        if status is None or not all(
            (
                status.quantity_verified is True,
                status.factor_verified is True,
                status.quantity_rights is True,
                status.factor_rights is True,
                status.provider_compatible is True,
                re.fullmatch(r"[0-9a-f]{64}", status.quantity_document_sha256) is not None,
                re.fullmatch(r"[0-9a-f]{64}", status.factor_document_sha256) is not None,
            )
        ):
            raise MaintenanceEvidenceError(f"SOURCE_REQUIRED: {component} evidence ineligible")
        _validate_input(component, inputs[component], expected_gwp_set)
    events = [
        event
        for schedule in schedule_list
        for event in schedule_events(schedule, monthly_cumulative_km)
    ]
    return calculate_replacement_production(events, inputs, expected_gwp_set)
