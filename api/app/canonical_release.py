"""Centralized canonical operational release and 6-category dataset selection service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from app.config import get_settings
from app.errors import MobiusError

CANONICAL_CATEGORIES: tuple[str, ...] = ("2W", "3W", "CAR", "BUS", "LGV", "MHGV")

CATEGORY_DISPLAY_NAMES: dict[str, str] = {
    "2W": "Two-wheelers",
    "3W": "Three-wheelers",
    "CAR": "Passenger cars",
    "BUS": "Buses",
    "LGV": "Light goods vehicles",
    "MHGV": "Medium and heavy goods",
}


@dataclass(frozen=True)
class CanonicalCategoryMapping:
    """Resolved dataset mapping for one of the six MOBIUS vehicle categories."""

    segment_code: str
    segment_name: str
    dataset_version_id: UUID
    dataset_version_label: str
    dataset_status: str
    notes: str | None = None


@dataclass(frozen=True)
class CanonicalRelease:
    """Active or requested canonical operational release."""

    id: UUID
    release_key: str
    label: str
    release_role: str
    dataset_version_id: UUID
    dataset_version_label: str
    is_active: bool
    categories: dict[str, CanonicalCategoryMapping]


def _canonical_tables_present(db: Connection) -> bool:
    row = db.execute(
        text(
            "SELECT to_regclass('mobius.canonical_release') IS NOT NULL "
            "AND to_regclass('mobius.canonical_release_category') IS NOT NULL"
        )
    ).scalar_one()
    return bool(row)


def is_canonical_release_enabled() -> bool:
    """Return whether canonical release selection is enabled by runtime configuration."""
    return bool(get_settings().canonical_release_enabled)


def resolve_canonical_release(
    db: Connection,
    *,
    release_key: str | None = None,
    require_enabled: bool = False,
) -> CanonicalRelease | None:
    """Resolve the active (or explicitly requested) canonical operational release.

    When ``canonical_release_enabled`` is False and ``require_enabled`` is False,
    returns ``None`` so legacy dataset-version selection continues unchanged.
    When enabled (or required), fails clearly instead of silently falling back to
    unrelated, historical, synthetic, or reference-only datasets.
    """
    settings = get_settings()
    if not settings.canonical_release_enabled and not require_enabled and release_key is None:
        return None

    if not _canonical_tables_present(db):
        if settings.canonical_release_enabled or require_enabled:
            raise MobiusError(
                "CANONICAL_RELEASE_UNAVAILABLE",
                "Canonical release registry tables are not installed in this database",
                503,
            )
        return None

    target_key = release_key or settings.canonical_release_key
    if target_key:
        rel_row = (
            db.execute(
                text("""
                    SELECT cr.id, cr.release_key, cr.label, cr.release_role,
                           cr.dataset_version_id, dv.label AS dataset_version_label,
                           cr.is_active, dv.is_synthetic, dv.research_reference_only
                    FROM mobius.canonical_release cr
                    JOIN mobius.dataset_version dv ON dv.id = cr.dataset_version_id
                    WHERE cr.release_key = :release_key
                """),
                {"release_key": target_key},
            )
            .mappings()
            .first()
        )
    else:
        rel_row = (
            db.execute(
                text("""
                    SELECT cr.id, cr.release_key, cr.label, cr.release_role,
                           cr.dataset_version_id, dv.label AS dataset_version_label,
                           cr.is_active, dv.is_synthetic, dv.research_reference_only
                    FROM mobius.canonical_release cr
                    JOIN mobius.dataset_version dv ON dv.id = cr.dataset_version_id
                    WHERE cr.is_active
                      AND cr.release_role = 'active'
                      AND NOT dv.is_synthetic
                      AND NOT dv.research_reference_only
                    LIMIT 1
                """)
            )
            .mappings()
            .first()
        )

    if rel_row is None:
        raise MobiusError(
            "CANONICAL_RELEASE_UNAVAILABLE",
            f"Configured canonical release {target_key!r} is unavailable"
            if target_key
            else "No active canonical operational release is configured",
            503,
        )

    if rel_row["is_synthetic"] or rel_row["research_reference_only"]:
        raise MobiusError(
            "CANONICAL_RELEASE_UNAVAILABLE",
            f"Release {rel_row['release_key']!r} is synthetic or reference-only",
            503,
        )

    cat_rows = (
        db.execute(
            text("""
                SELECT crc.segment_code, seg.name AS segment_name,
                       crc.dataset_version_id, dv.label AS dataset_version_label,
                       dv.status AS dataset_status, dv.is_synthetic,
                       dv.research_reference_only, crc.notes
                FROM mobius.canonical_release_category crc
                JOIN mobius.segment seg ON seg.code = crc.segment_code
                JOIN mobius.dataset_version dv ON dv.id = crc.dataset_version_id
                WHERE crc.release_id = :release_id
                ORDER BY seg.sort_order, crc.segment_code
            """),
            {"release_id": rel_row["id"]},
        )
        .mappings()
        .all()
    )

    categories: dict[str, CanonicalCategoryMapping] = {}
    for row in cat_rows:
        if row["is_synthetic"] or row["research_reference_only"]:
            raise MobiusError(
                "CANONICAL_RELEASE_UNAVAILABLE",
                f"Category {row['segment_code']} maps to a synthetic or reference-only dataset",
                503,
            )
        categories[row["segment_code"]] = CanonicalCategoryMapping(
            segment_code=row["segment_code"],
            segment_name=row["segment_name"],
            dataset_version_id=row["dataset_version_id"],
            dataset_version_label=row["dataset_version_label"],
            dataset_status=row["dataset_status"],
            notes=row["notes"],
        )

    missing_categories = sorted(set(CANONICAL_CATEGORIES) - categories.keys())
    if missing_categories:
        raise MobiusError(
            "CANONICAL_RELEASE_UNAVAILABLE",
            f"Canonical release {rel_row['release_key']!r} has incomplete category mappings",
            503,
            {"missing_categories": missing_categories},
        )

    return CanonicalRelease(
        id=rel_row["id"],
        release_key=rel_row["release_key"],
        label=rel_row["label"],
        release_role=rel_row["release_role"],
        dataset_version_id=rel_row["dataset_version_id"],
        dataset_version_label=rel_row["dataset_version_label"],
        is_active=bool(rel_row["is_active"]),
        categories=categories,
    )


def resolve_category_dataset_label(
    db: Connection,
    *,
    category: str | None = None,
    dataset_version: str | None = None,
    release_key: str | None = None,
) -> str | None:
    """Resolve the dataset version label for an operational request.

    - Explicit ``dataset_version`` (e.g., authorized historical replay) always wins.
    - Otherwise, when canonical release mode is enabled, resolves the configured
      canonical release (and specific ``category`` mapping when provided).
    - Validates ``category`` against the six canonical MOBIUS segments when supplied.
    """
    if category is not None and category not in CANONICAL_CATEGORIES:
        raise MobiusError(
            "VALIDATION_ERROR",
            f"Unsupported vehicle category {category!r}; "
            f"expected one of {', '.join(CANONICAL_CATEGORIES)}",
            422,
        )

    if dataset_version is not None:
        return dataset_version

    release = resolve_canonical_release(db, release_key=release_key)
    if release is None:
        return None

    if category is not None:
        mapping = release.categories.get(category)
        if mapping is None:
            raise MobiusError(
                "CANONICAL_RELEASE_UNAVAILABLE",
                f"Canonical release {release.release_key!r} lacks category {category!r}",
                503,
            )
        return mapping.dataset_version_label

    return release.dataset_version_label


def list_canonical_categories(db: Connection, *, allowed_internal: bool) -> list[dict[str, Any]]:
    """Return all six canonical vehicle categories with variant counts and release mapping."""
    release = resolve_canonical_release(db)
    rows = (
        db.execute(
            text("""
                SELECT seg.code, seg.name, seg.regulatory_codes, seg.tier, seg.sort_order,
                       count(DISTINCT sub.code) AS subcategory_count
                FROM mobius.segment seg
                LEFT JOIN mobius.subcategory sub ON sub.segment_code = seg.code
                GROUP BY seg.code, seg.name, seg.regulatory_codes, seg.tier, seg.sort_order
                ORDER BY seg.sort_order, seg.code
            """)
        )
        .mappings()
        .all()
    )

    out: list[dict[str, Any]] = []
    for row in rows:
        seg_code = row["code"]
        mapping = release.categories.get(seg_code) if release else None
        if release is not None and mapping is None:
            raise MobiusError(
                "CANONICAL_RELEASE_UNAVAILABLE",
                f"Canonical release {release.release_key!r} lacks category {seg_code!r}",
                503,
                {"missing_categories": [seg_code]},
            )
        if mapping is not None:
            v_count = db.execute(
                text("""
                    SELECT count(*) FROM mobius.vehicle_variant v
                    JOIN mobius.subcategory sub ON sub.code = v.subcategory_code
                    WHERE v.dataset_version_id = :dv_id
                      AND sub.segment_code = :seg
                """),
                {"dv_id": mapping.dataset_version_id, "seg": seg_code},
            ).scalar_one()
        else:
            v_count = db.execute(
                text("""
                    SELECT count(*) FROM mobius.vehicle_variant v
                    JOIN mobius.subcategory sub ON sub.code = v.subcategory_code
                    JOIN mobius.dataset_version dv ON dv.id = v.dataset_version_id
                    WHERE sub.segment_code = :seg
                      AND NOT dv.is_synthetic
                      AND NOT dv.research_reference_only
                      AND (:allowed_internal OR dv.status = 'published')
                """),
                {"seg": seg_code, "allowed_internal": allowed_internal},
            ).scalar_one()

        out.append(
            {
                "code": seg_code,
                "name": row["name"],
                "regulatory_codes": list(row["regulatory_codes"] or []),
                "tier": row["tier"],
                "subcategory_count": int(row["subcategory_count"] or 0),
                "variant_count": int(v_count or 0),
                "dataset_version": mapping.dataset_version_label if mapping else None,
                "dataset_status": mapping.dataset_status if mapping else None,
            }
        )
    return out
