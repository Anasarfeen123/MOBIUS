"""Restructured operational and publication dataset audit service.

Separates active canonical releases, individual categories, candidates, historical
versions, research-reference datasets, synthetic fixtures, and strict publication
blockers without overlapping/double-counted rule inflation.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from app.canonical_release import CANONICAL_CATEGORIES, resolve_canonical_release
from app.validation_modes import ValidationMode, validate_variant_for_mode


def audit_dataset_version_operational(
    db: Connection,
    *,
    dataset_version_id: UUID,
    dataset_label: str,
    mode: ValidationMode = "HACKATHON",
    segment_code: str | None = None,
    allowed_internal: bool = False,
) -> dict[str, Any]:
    """Audit one dataset version (optionally filtered to one of the 6 categories)."""
    dv_meta = (
        db.execute(
            text("""
                SELECT id, label, status, is_synthetic, research_reference_only
                FROM mobius.dataset_version WHERE id = :dv_id
            """),
            {"dv_id": dataset_version_id},
        )
        .mappings()
        .first()
    )
    if dv_meta is None:
        return {"dataset_version": dataset_label, "found": False}

    variants = (
        db.execute(
            text("""
                SELECT v.id, v.subcategory_code, sub.segment_code, v.powertrain_code,
                       v.make, v.model, v.variant,
                       ps.variant_id IS NOT NULL AS has_product_system,
                       ps.engine::text AS engine,
                       EXISTS (
                           SELECT 1 FROM mobius.vehicle_composition vc
                           JOIN mobius.process p ON p.id = vc.material_process_id
                           WHERE vc.variant_id = v.id
                             AND p.dataset_version_id IS DISTINCT FROM v.dataset_version_id
                       ) AS unresolved_composition,
                       coalesce(bal.rel_error <= 0.05, true) AS mass_balance_ok
                FROM mobius.vehicle_variant v
                JOIN mobius.subcategory sub ON sub.code = v.subcategory_code
                LEFT JOIN mobius.vehicle_product_system ps ON ps.variant_id = v.id
                LEFT JOIN mobius.v_composition_balance bal ON bal.variant_id = v.id
                WHERE v.dataset_version_id = :dv_id
                  AND (CAST(:seg AS text) IS NULL OR sub.segment_code = :seg)
                ORDER BY sub.segment_code, v.model, v.variant
            """),
            {"dv_id": dataset_version_id, "seg": segment_code},
        )
        .mappings()
        .all()
    )

    boundary_violation_count = db.execute(
        text("SELECT count(*) FROM mobius.boundary_violations(:dv_id)"),
        {"dv_id": dataset_version_id},
    ).scalar_one()
    boundary_ok = int(boundary_violation_count or 0) == 0

    spec_rows = (
        db.execute(
            text("""
                SELECT vs.id, vs.variant_id, vs.code, vs.value, vs.unit_symbol,
                       vs.source_id, vs.locator, vs.quality, vs.evidence_class,
                       vs.source_observation_status, vs.derivation_status,
                       vs.evidence_grade, vs.legacy_classification_exempt,
                       s.citation_key,
                       l.may_store_values, l.may_transform_values, l.may_redistribute_values,
                       sd.id AS source_document_id, sd.sha256 AS document_sha256,
                       mobius.is_exact_verified_vehicle_spec(
                           vs.quality, vs.evidence_class, vs.source_observation_status,
                           vs.derivation_status, vs.evidence_grade, vs.legacy_classification_exempt
                       ) AS is_exact_oem_verified
                FROM mobius.vehicle_specification vs
                JOIN mobius.vehicle_variant v ON v.id = vs.variant_id
                LEFT JOIN mobius.source s ON s.id = vs.source_id
                LEFT JOIN mobius.licence l ON l.id = s.licence_id
                LEFT JOIN LATERAL (
                    SELECT doc.id, doc.sha256
                    FROM mobius.source_document doc
                    WHERE doc.source_id = s.id
                    ORDER BY doc.preserved_on DESC, doc.id
                    LIMIT 1
                ) sd ON TRUE
                WHERE v.dataset_version_id = :dv_id
            """),
            {"dv_id": dataset_version_id},
        )
        .mappings()
        .all()
    )
    specs_by_variant: dict[UUID, list[dict[str, Any]]] = {}
    for sr in spec_rows:
        row_dict = dict(sr)
        row_dict["dataset_version"] = dataset_label
        if (
            not allowed_internal
            and not dv_meta["is_synthetic"]
            and not row_dict.get("may_redistribute_values")
        ):
            # Do not leak restricted raw values in public audit summaries
            row_dict["value_redacted"] = True
        specs_by_variant.setdefault(sr["variant_id"], []).append(row_dict)

    all_findings: list[dict[str, Any]] = []
    ready_count = 0
    ready_with_warnings_count = 0
    blocked_count = 0
    affected_vehicles: set[str] = set()
    affected_specs: set[tuple[str, str]] = set()
    affected_sources: set[str] = set()

    for v in variants:
        v_specs = specs_by_variant.get(v["id"], [])
        eligible, findings = validate_variant_for_mode(
            dataset_version=dataset_label,
            variant_id=str(v["id"]),
            powertrain_code=v["powertrain_code"],
            specs=v_specs,
            has_product_system=bool(v["has_product_system"]),
            has_compatible_product_system=bool(v["has_product_system"]),
            unresolved_composition=bool(v["unresolved_composition"]),
            mass_balance_ok=bool(v["mass_balance_ok"]),
            boundary_ok=boundary_ok,
            mode=mode,
            is_synthetic=bool(dv_meta["is_synthetic"]),
        )
        has_warnings = any(f.severity == "WARNING" for f in findings)
        if not eligible:
            blocked_count += 1
            affected_vehicles.add(str(v["id"]))
        elif has_warnings:
            ready_with_warnings_count += 1
        else:
            ready_count += 1

        for f in findings:
            all_findings.append(f.as_dict())
            if f.severity == "ERROR" and f.field:
                affected_specs.add((str(v["id"]), f.field))
            if f.evidence_ref:
                affected_sources.add(f.evidence_ref)

    return {
        "dataset_version": dataset_label,
        "dataset_status": dv_meta["status"],
        "is_synthetic": bool(dv_meta["is_synthetic"]),
        "research_reference_only": bool(dv_meta["research_reference_only"]),
        "segment_code": segment_code,
        "mode": mode,
        "total_variants": len(variants),
        "ready_clean": ready_count,
        "ready_with_assumptions": ready_with_warnings_count,
        "blocked": blocked_count,
        "unique_affected_vehicles": len(affected_vehicles),
        "unique_affected_specs": len(affected_specs),
        "unique_affected_sources": len(affected_sources),
        "error_count": sum(1 for f in all_findings if f["severity"] == "ERROR"),
        "warning_count": sum(1 for f in all_findings if f["severity"] == "WARNING"),
        "info_count": sum(1 for f in all_findings if f["severity"] == "INFO"),
        "findings": all_findings,
    }


def build_canonical_audit_report(
    db: Connection,
    *,
    mode: ValidationMode = "HACKATHON",
    release_key: str | None = None,
    allowed_internal: bool = False,
) -> dict[str, Any]:
    """Build a structured audit report separating active canonical release from others."""
    release = resolve_canonical_release(db, release_key=release_key, require_enabled=False)
    category_reports: dict[str, Any] = {}
    if release is not None:
        for seg in CANONICAL_CATEGORIES:
            mapping = release.categories.get(seg)
            if mapping is None:
                category_reports[seg] = {"segment_code": seg, "mapped": False}
            else:
                category_reports[seg] = audit_dataset_version_operational(
                    db,
                    dataset_version_id=mapping.dataset_version_id,
                    dataset_label=mapping.dataset_version_label,
                    mode=mode,
                    segment_code=seg,
                    allowed_internal=allowed_internal,
                )

    counts_by_role = (
        db.execute(
            text("""
                SELECT
                    count(*) FILTER (WHERE is_synthetic) AS synthetic_versions,
                    count(*) FILTER (
                        WHERE research_reference_only AND NOT is_synthetic
                    ) AS reference_versions,
                    count(*) FILTER (
                        WHERE status = 'published'
                          AND NOT is_synthetic
                          AND NOT research_reference_only
                    ) AS published_versions,
                    count(*) FILTER (
                        WHERE status = 'draft'
                          AND NOT is_synthetic
                          AND NOT research_reference_only
                    ) AS draft_versions,
                    count(*) FILTER (
                        WHERE status = 'retired'
                          AND NOT is_synthetic
                          AND NOT research_reference_only
                    ) AS retired_versions
                FROM mobius.dataset_version
            """)
        )
        .mappings()
        .one()
    )

    return {
        "mode": mode,
        "active_release": (
            {
                "release_key": release.release_key,
                "label": release.label,
                "dataset_version": release.dataset_version_label,
                "categories": category_reports,
            }
            if release is not None
            else None
        ),
        "database_inventory_counts": dict(counts_by_role),
    }
