"""Contribution-weighted, overlapping quality attribution."""

from collections.abc import Mapping, Sequence
from math import isfinite
from typing import Any

from app.vehicle_ingest import Quality

FIELDS = (
    "source_type",
    "verification",
    "origin",
    "transformation",
    "estimation_basis",
    "publication_status",
)


def quality_shares(
    inputs: Sequence[Mapping[str, Any]], total_kg_co2e: float, user_assumptions: set[str]
) -> dict[str, Any]:
    """Return shares of positive gross contributions; do not net substitution credits."""
    if not isfinite(total_kg_co2e) or total_kg_co2e <= 0:
        raise ValueError("positive gross total is required")
    by_field: dict[str, dict[str, float]] = {field: {} for field in FIELDS}
    flags = {"proxy": 0.0, "adapted": 0.0, "estimated": 0.0, "user_assumption": 0.0}
    for item in inputs:
        value = float(item["value"])
        if not isfinite(value) or value < 0:
            raise ValueError("negative contributions require separate credit accounting")
        share = value / total_kg_co2e
        raw_q = item["quality"]
        quality_input = (
            {k: raw_q[k] for k in FIELDS if k in raw_q} if isinstance(raw_q, dict) else raw_q
        )
        quality = Quality.model_validate(quality_input).model_dump()
        for field in FIELDS:
            label = quality[field]
            by_field[field][label] = by_field[field].get(label, 0.0) + share
        if quality["origin"] == "foreign_or_generic" and quality["transformation"] == "none":
            flags["proxy"] += share
        if quality["origin"] == "foreign_or_generic" and quality["transformation"] == "adapted":
            flags["adapted"] += share
        if quality["estimation_basis"] == "estimated":
            flags["estimated"] += share
        if item["code"] in user_assumptions or user_assumptions.intersection(
            item.get("assumption_codes", [])
        ):
            flags["user_assumption"] += share
    for field, shares in by_field.items():
        if abs(sum(shares.values()) - 1.0) > 1e-6:
            raise ValueError(f"{field} contributions do not sum to gross total")
    return {"by_field": by_field, **flags}
