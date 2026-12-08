"""Contribution-weighted, overlapping quality attribution.

Positive-impact quality shares are normalized against positive contributions so
legitimate negative inventory flows (`biogenic_removal`, `negative_elementary_flow`)
never shrink the positive denominator or inflate positive shares above 100%.
Legitimate negative contributions are reconciled to the signed lifecycle total
and attributed separately; unclassified negative values and avoided-product EOL
credits are refused here.
"""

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
LEGITIMATE_NEGATIVE_KINDS = ("biogenic_removal", "negative_elementary_flow")


def _validate_quality(raw_q: Any) -> dict[str, str]:
    quality_input = (
        {k: raw_q[k] for k in FIELDS if k in raw_q} if isinstance(raw_q, dict) else raw_q
    )
    return Quality.model_validate(quality_input).model_dump()


def _flag_updates(
    flags: dict[str, float],
    quality: dict[str, str],
    item: Mapping[str, Any],
    share: float,
    user_assumptions: set[str],
) -> None:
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


def quality_shares(
    inputs: Sequence[Mapping[str, Any]], total_kg_co2e: float, user_assumptions: set[str]
) -> dict[str, Any]:
    """Return quality shares normalized over positive impacts, plus separate negative attribution.

    Avoided-product EOL credits remain outside ``total_kg_co2e`` and ``inputs``.
    Legitimate signed inventory removals (``biogenic_removal``, ``negative_elementary_flow``)
    reconcile to ``total_kg_co2e`` without distorting positive quality shares.
    """
    if not isfinite(total_kg_co2e):
        raise ValueError("positive gross total is required")

    positive_items: list[tuple[Mapping[str, Any], float, dict[str, str]]] = []
    negative_items: list[tuple[Mapping[str, Any], float, str, dict[str, str]]] = []
    positive_total = 0.0
    negative_total = 0.0

    for item in inputs:
        value = float(item["value"])
        if not isfinite(value):
            raise ValueError("negative contributions require separate credit accounting")
        kind = item.get("contribution_kind")
        if value < 0:
            if kind not in LEGITIMATE_NEGATIVE_KINDS:
                raise ValueError("negative contributions require separate credit accounting")
            quality = _validate_quality(item["quality"])
            negative_items.append((item, value, str(kind), quality))
            negative_total += value
        else:
            if kind is not None and kind != "positive":
                raise ValueError("non-negative contribution cannot carry a negative credit kind")
            quality = _validate_quality(item["quality"])
            positive_items.append((item, value, quality))
            positive_total += value

    if positive_total <= 0 and negative_total == 0:
        raise ValueError("positive gross total is required")

    signed_sum = positive_total + negative_total
    tol = 1e-6 * max(1.0, positive_total, abs(negative_total), abs(total_kg_co2e))
    if abs(signed_sum - total_kg_co2e) > tol:
        raise ValueError("contributions do not sum to signed total")

    by_field: dict[str, dict[str, float]] = {field: {} for field in FIELDS}
    flags = {"proxy": 0.0, "adapted": 0.0, "estimated": 0.0, "user_assumption": 0.0}

    if positive_total > 0:
        attribution_basis = "positive_contributions"
        for item, value, quality in positive_items:
            share = value / positive_total
            for field in FIELDS:
                label = quality[field]
                by_field[field][label] = by_field[field].get(label, 0.0) + share
            _flag_updates(flags, quality, item, share, user_assumptions)
    else:
        attribution_basis = "absolute_negative_contributions"
        neg_mag = abs(negative_total)
        for item, value, _kind, quality in negative_items:
            share = abs(value) / neg_mag
            for field in FIELDS:
                label = quality[field]
                by_field[field][label] = by_field[field].get(label, 0.0) + share
            _flag_updates(flags, quality, item, share, user_assumptions)

    for field, shares in by_field.items():
        if abs(sum(shares.values()) - 1.0) > 1e-6:
            raise ValueError(f"{field} contributions do not sum to gross total")

    negative_by_kind: dict[str, float] = {}
    negative_by_field: dict[str, dict[str, float]] = {}
    if negative_total < 0:
        neg_mag = abs(negative_total)
        negative_by_field = {field: {} for field in FIELDS}
        for _item, value, kind, quality in negative_items:
            negative_by_kind[kind] = negative_by_kind.get(kind, 0.0) + value
            neg_share = abs(value) / neg_mag
            for field in FIELDS:
                label = quality[field]
                negative_by_field[field][label] = (
                    negative_by_field[field].get(label, 0.0) + neg_share
                )

    return {
        "by_field": by_field,
        **flags,
        "attribution_basis": attribution_basis,
        "positive_total_kg_co2e": positive_total,
        "negative_total_kg_co2e": negative_total,
        "negative_by_kind": negative_by_kind,
        "negative_by_field": negative_by_field,
    }
