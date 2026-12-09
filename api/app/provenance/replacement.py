"""Strict provenance replacement & verification helpers for successor datasets."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID


class ProvenanceError(ValueError):
    """Raised when a scientific provenance replacement violates integrity constraints."""


VALID_TRANSFORMATIONS = frozenset({"none", "derived", "adapted"})
VALID_ESTIMATION_BASES = frozenset({"measured", "estimated"})
VALID_ORIGINS = frozenset({"india", "foreign_or_generic"})
VALID_SOURCE_TYPES = frozenset({"government", "peer_reviewed", "industry", "manufacturer", "team"})
VALID_EXCHANGE_ROLES = frozenset({"primary", "supporting", "rejected_alternative"})

REQUIRED_REPLACEMENT_RECORD_KEYS = (
    "record_type",
    "record_key",
    "original_source",
    "original_unit",
    "replacement_source",
    "replacement_unit",
    "action",
    "locator",
    "functional_unit",
    "geography",
    "system_boundary",
    "gwp_method",
    "licence",
    "verification_status",
    "production_eligible",
    "value_changed",
)
VALUE_DETAIL_KEYS = ("original_value", "replacement_value", "equation")


def apply_exchange_source_replacement(
    existing_row: Mapping[str, Any],
    *,
    new_source_id: UUID,
    new_source_document_id: UUID | None,
    new_locator: str,
    new_reported_value: float | None = None,
    new_reported_unit: str | None = None,
    new_attribution_weight: float | None = None,
    role: str = "primary",
    expected_document_source_id: UUID | None = None,
) -> dict[str, Any]:
    """Rewrite an exchange_source record cleanly without leaking stale publication fields.

    Every field describing the prior source (`reported_value`, `reported_unit`,
    `rejection_reason`, `source_document_id`, `attribution_weight`) is replaced
    or explicitly cleared.
    """
    locator_clean = new_locator.strip()
    if not locator_clean:
        raise ProvenanceError("Replaced exchange_source requires a non-empty locator.")
    if role not in VALID_EXCHANGE_ROLES:
        raise ProvenanceError(f"Unsupported exchange_source role: {role!r}")
    if (new_reported_value is None) != (new_reported_unit is None):
        raise ProvenanceError(
            "reported_value and reported_unit must both be set or both be None "
            f"(got value={new_reported_value!r}, unit={new_reported_unit!r})."
        )
    if new_reported_unit is not None and not str(new_reported_unit).strip():
        raise ProvenanceError("reported_unit must not be blank when reported_value is set.")
    if (
        new_source_document_id is not None
        and expected_document_source_id is not None
        and expected_document_source_id != new_source_id
    ):
        raise ProvenanceError(
            f"source_document {new_source_document_id} belongs to source "
            f"{expected_document_source_id}, not {new_source_id}."
        )

    out = dict(existing_row)
    out["source_id"] = new_source_id
    out["source_document_id"] = new_source_document_id
    out["role"] = role
    out["locator"] = locator_clean
    out["reported_value"] = float(new_reported_value) if new_reported_value is not None else None
    out["reported_unit"] = str(new_reported_unit).strip() if new_reported_unit is not None else None
    out["attribution_weight"] = new_attribution_weight
    out["rejection_reason"] = None
    return out


def apply_parameter_replacement(
    existing_param: Mapping[str, Any],
    *,
    base_value: float,
    low_value: float | None,
    high_value: float | None,
    source_id: UUID,
    source_type: str,
    origin: str,
    transformation: str,
    estimation_basis: str,
    locator: str,
    assumption_note: str,
) -> dict[str, Any]:
    """Replace a cloned parameter cleanly, forcing explicit transformation & origin metadata."""
    if source_type not in VALID_SOURCE_TYPES:
        raise ProvenanceError(f"Invalid source_type: {source_type!r}")
    if origin not in VALID_ORIGINS:
        raise ProvenanceError(f"Invalid origin: {origin!r}")
    if transformation not in VALID_TRANSFORMATIONS:
        raise ProvenanceError(f"Invalid transformation: {transformation!r}")
    if estimation_basis not in VALID_ESTIMATION_BASES:
        raise ProvenanceError(f"Invalid estimation_basis: {estimation_basis!r}")
    if not locator.strip():
        raise ProvenanceError("Parameter replacement requires a non-empty locator.")
    if low_value is not None and high_value is not None and low_value > high_value:
        raise ProvenanceError(f"Parameter bounds inverted: low={low_value} > high={high_value}")

    out = dict(existing_param)
    out["base_value"] = float(base_value)
    out["low_value"] = float(low_value) if low_value is not None else None
    out["high_value"] = float(high_value) if high_value is not None else None
    out["source_id"] = source_id
    out["source_type"] = source_type
    out["origin"] = origin
    out["transformation"] = transformation
    out["estimation_basis"] = estimation_basis
    out["locator"] = locator.strip()
    out["assumption_note"] = assumption_note.strip()
    return out


def validate_provenance_replacement_entry(
    entry: Mapping[str, Any],
    *,
    redistributable_by_source: Mapping[str, bool] | None = None,
) -> None:
    """Validate an entry in PROVENANCE_RECORD_REPLACEMENTS for completeness and truthfulness."""
    is_withheld = entry.get("value_detail") == "withheld_non_redistributable"
    required_keys = list(REQUIRED_REPLACEMENT_RECORD_KEYS)
    if is_withheld:
        required_keys.append("value_detail")
    else:
        required_keys.extend(VALUE_DETAIL_KEYS)

    missing = [k for k in required_keys if k not in entry]
    if missing:
        raise ProvenanceError(f"Replacement manifest missing keys: {missing}")

    for str_key in required_keys:
        if str_key in ("production_eligible", "value_changed"):
            if not isinstance(entry[str_key], bool):
                raise ProvenanceError(f"Key {str_key!r} must be bool.")
        elif not str(entry[str_key]).strip():
            raise ProvenanceError(f"Key {str_key!r} must be non-empty.")

    if (
        str(entry["original_source"]).strip() == str(entry["replacement_source"]).strip()
        and str(entry["action"]) != "REVERSED_CITATION_ONLY_SWAP"
    ):
        raise ProvenanceError("Replacement source matches original source without distinction.")

    if not is_withheld:
        try:
            orig_num = float(str(entry["original_value"]).split()[0])
            repl_num = float(str(entry["replacement_value"]).split()[0])
        except (ValueError, IndexError):
            orig_num = None
            repl_num = None
        if orig_num is not None and repl_num is not None:
            numerically_changed = abs(orig_num - repl_num) > 1e-12
            if numerically_changed and not entry["value_changed"]:
                raise ProvenanceError(
                    f"Entry {entry['record_key']} has numerical delta ({orig_num} vs {repl_num}) "
                    "but value_changed=False."
                )

    if redistributable_by_source is not None:
        repl_sources = [s.strip() for s in str(entry["replacement_source"]).split(";") if s.strip()]
        # Primary token before whitespace / parenthetical notes if formatted as `key (+ extra)`
        primary_key = repl_sources[0].split()[0]
        if (
            primary_key in redistributable_by_source
            and not redistributable_by_source[primary_key]
            and "restricted" not in str(entry["licence"]).lower()
        ):
            raise ProvenanceError(
                f"Source {primary_key!r} is non-redistributable in DB but marked open in manifest."
            )


def assert_replaced_exchange_provenance_clean(
    rows: Sequence[Mapping[str, Any]],
    *,
    document_source_map: Mapping[UUID, UUID],
) -> None:
    """Assert that every exchange_source row has consistent document linkage and reported pairs."""
    for r in rows:
        rep_val = r.get("reported_value")
        rep_unit = r.get("reported_unit")
        if (rep_val is None) != (rep_unit is None):
            raise ProvenanceError(
                f"Exchange {r.get('exchange_id')} has dangling reported pair: "
                f"value={rep_val!r}, unit={rep_unit!r}."
            )
        doc_id = r.get("source_document_id")
        if doc_id is not None and doc_id in document_source_map:
            doc_src = document_source_map[doc_id]
            if doc_src != r.get("source_id"):
                raise ProvenanceError(
                    f"Exchange {r.get('exchange_id')} binds source_document {doc_id} from source "
                    f"{doc_src}, conflicting with source_id {r.get('source_id')}."
                )
