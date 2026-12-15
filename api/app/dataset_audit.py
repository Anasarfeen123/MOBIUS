"""Restructured operational and publication dataset audit service.

Separates active canonical releases, individual categories, candidates, historical
versions, research-reference datasets, synthetic fixtures, and strict publication
blockers without overlapping/double-counted rule inflation.
"""

from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from app.canonical_release import CANONICAL_CATEGORIES, resolve_canonical_release
from app.errors import MobiusError
from app.parameter_resolution import resolve_scoped_parameters
from app.validation_modes import ValidationMode, validate_variant_for_mode

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def _fetch_required_specs_map(db: Connection) -> dict[tuple[str, str], list[str]]:
    rows = (
        db.execute(
            text("""
                SELECT subcategory_code, powertrain_code, required_specifications, 1 AS prio
                FROM mobius.category_profile_production
                UNION ALL
                SELECT subcategory_code, powertrain_code, required_specifications, 2 AS prio
                FROM mobius.category_profile
                ORDER BY prio
            """)
        )
        .mappings()
        .all()
    )
    out: dict[tuple[str, str], list[str]] = {}
    for r in rows:
        key = (str(r["subcategory_code"]), str(r["powertrain_code"]))
        if key not in out and r["required_specifications"]:
            out[key] = [str(x) for x in r["required_specifications"]]
    return out


def _boundary_violation_processes(db: Connection, dv_id: UUID) -> set[str]:
    rows = db.execute(
        text("SELECT process_code, provider_code FROM mobius.boundary_violations(:dv_id)"),
        {"dv_id": dv_id},
    ).fetchall()
    out: set[str] = set()
    for r in rows:
        if r[0] is not None:
            out.add(str(r[0]))
        if r[1] is not None:
            out.add(str(r[1]))
    return out


def _variant_closure_codes(db: Connection, dv_id: UUID, model_ref: str | None) -> set[str]:
    if not model_ref:
        return set()
    rows = db.execute(
        text("""
            WITH RECURSIVE closure(id) AS (
                SELECT p.id FROM mobius.process p
                WHERE p.dataset_version_id = :dv_id AND p.code = :mref
                UNION
                SELECT e.provider_id FROM mobius.exchange e
                JOIN closure c ON c.id = e.process_id
                WHERE e.provider_id IS NOT NULL
            )
            SELECT p.code FROM closure c JOIN mobius.process p ON p.id = c.id
        """),
        {"dv_id": dv_id, "mref": model_ref},
    ).fetchall()
    return {str(r[0]) for r in rows}


def audit_dataset_version_operational(
    db: Connection,
    *,
    dataset_version_id: UUID,
    dataset_label: str,
    mode: ValidationMode = "HACKATHON",
    segment_code: str | None = None,
    allowed_internal: bool = False,
    engine_kind: str | None = None,
    engine_version: str | None = None,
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

    if (
        not allowed_internal
        and not dv_meta["is_synthetic"]
        and (dv_meta["status"] != "published" or dv_meta["research_reference_only"])
    ):
        raise MobiusError(
            "INTERNAL_ACCESS_DENIED",
            "Restricted or unapproved candidate dataset requires internal authorization",
            403,
        )

    variants = (
        db.execute(
            text("""
                SELECT v.id, v.subcategory_code, sub.segment_code, v.powertrain_code,
                       v.make, v.model, v.variant,
                       ps.variant_id IS NOT NULL AS has_product_system,
                       ps.engine::text AS ps_engine,
                       ps.engine_version AS ps_engine_version,
                       ps.synthetic AS ps_synthetic,
                       ps.model_ref AS model_ref,
                       ps.model_content_sha256 AS ps_hash,
                       EXISTS (
                           SELECT 1 FROM mobius.vehicle_composition vc
                           LEFT JOIN mobius.process p ON p.id = vc.material_process_id
                           WHERE vc.variant_id = v.id
                             AND p.dataset_version_id IS DISTINCT FROM v.dataset_version_id
                       ) AS unresolved_composition,
                       (
                           bal.variant_id IS NOT NULL
                           AND bal.composition_row_count > 0
                           AND bal.rel_error IS NOT NULL
                           AND bal.rel_error <= 0.03
                       ) AS mass_balance_ok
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

    bv_items = _boundary_violation_processes(db, dataset_version_id)
    req_map = _fetch_required_specs_map(db)

    spec_rows = (
        db.execute(
            text("""
                SELECT vs.id, vs.variant_id, vs.code, vs.value, vs.unit_symbol,
                       vs.source_id, vs.locator, vs.assumption_note, vs.quality, vs.evidence_class,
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

    redact_restricted = not allowed_internal and not bool(dv_meta["is_synthetic"])
    specs_by_variant: dict[UUID, list[dict[str, Any]]] = {}
    for sr in spec_rows:
        row_dict = dict(sr)
        row_dict["dataset_version"] = dataset_label
        row_dict["is_synthetic"] = bool(dv_meta["is_synthetic"])
        specs_by_variant.setdefault(sr["variant_id"], []).append(row_dict)

    param_rows = (
        db.execute(
            text("""
                SELECT p.code, p.description, p.unit_symbol, p.base_value,
                       p.low_value, p.high_value, p.source_id, p.locator,
                       p.reference_period, p.verification, p.publication_status,
                       p.source_type, p.origin, p.transformation, p.estimation_basis,
                       s.citation_key, s.title, s.publisher, s.edition,
                       l.code AS licence_code, l.may_store_values,
                       l.may_transform_values, l.may_redistribute_values
                FROM mobius.parameter p
                LEFT JOIN mobius.source s ON s.id = p.source_id
                LEFT JOIN mobius.licence l ON l.id = s.licence_id
                WHERE p.dataset_version_id = :dv_id
            """),
            {"dv_id": dataset_version_id},
        )
        .mappings()
        .all()
    )

    all_findings: list[dict[str, Any]] = []
    ready_count = 0
    ready_with_warnings_count = 0
    blocked_count = 0
    structural_complete_count = 0
    valid_hash_count = 0
    research_evidence_count = 0
    applicable_inputs_count = 0
    calculation_ready_count = 0
    root_causes: dict[str, int] = {}
    affected_vehicles: set[str] = set()
    affected_specs: set[tuple[str, str]] = set()
    affected_sources: set[str] = set()

    def _bump_rc(code: str) -> None:
        root_causes[code] = root_causes.get(code, 0) + 1

    for v in variants:
        v_specs = specs_by_variant.get(v["id"], [])
        has_ps = bool(v["has_product_system"])
        valid_hash = bool(v["ps_hash"] and _HEX64_RE.match(str(v["ps_hash"])))
        if valid_hash:
            valid_hash_count += 1
        elif has_ps:
            _bump_rc("MISSING_HASH")
        if engine_kind is not None and engine_version is not None:
            compat_ps = (
                has_ps
                and v["ps_engine"] == engine_kind
                and v["ps_engine_version"] == engine_version
                and bool(v["ps_synthetic"]) == bool(dv_meta["is_synthetic"])
            )
        else:
            compat_ps = has_ps and bool(v["ps_synthetic"]) == bool(dv_meta["is_synthetic"])

        if bv_items and v["model_ref"]:
            closure_codes = _variant_closure_codes(db, dataset_version_id, v["model_ref"])
            variant_boundary_ok = not bool(bv_items & closure_codes)
        else:
            variant_boundary_ok = not bool(bv_items)

        structural_ok = (
            has_ps
            and not bool(v["unresolved_composition"])
            and bool(v["mass_balance_ok"])
            and variant_boundary_ok
        )
        if structural_ok:
            structural_complete_count += 1
        else:
            if not variant_boundary_ok:
                _bump_rc("BOUNDARY_VIOLATION")
            if not bool(v["mass_balance_ok"]):
                _bump_rc("MASS_BALANCE_ERROR")
            if bool(v["unresolved_composition"]):
                _bump_rc("UNRESOLVED_COMPOSITION")

        scoped_indexed, scoped_warn, scoped_prov = resolve_scoped_parameters(
            raw_parameters=param_rows,
            vehicle_identity=(str(v["make"]), str(v["model"]), str(v["variant"])),
            variant_specs=v_specs,
            powertrain_code=str(v["powertrain_code"]),
            subcategory_code=str(v["subcategory_code"]),
            validation_mode=mode,
            allow_internal_educational_use=allowed_internal,
            user_assumptions={},
        )
        eco_key = "eta_batt" if v["powertrain_code"] == "BEV" else "fe_test"
        eco_prov = scoped_prov.get(eco_key)
        has_eco_evidence = eco_prov is not None
        if has_eco_evidence:
            research_evidence_count += 1
            if eco_prov and eco_prov.get("resolution_tier") == "conditional_segment_average":
                _bump_rc("COHORT_PROXY_ONLY")
        else:
            _bump_rc("MISSING_ECONOMY_EVIDENCE")

        if v["powertrain_code"] == "FCEV":
            h2_wtt = scoped_indexed.get("h2_wtt_kg_co2e_per_kg")
            h2_ok = h2_wtt is not None and h2_wtt.get("locator") not in {
                None,
                "",
                "research_99_coverage",
            }
            if not h2_ok:
                _bump_rc("HYDROGEN_WTT_MISSING")
            inputs_ok = has_eco_evidence and h2_ok
        elif v["powertrain_code"] == "BEV":
            inputs_ok = has_eco_evidence and all(
                k in scoped_indexed for k in ("grid_ef", "eta_chg", "lambda_td")
            )
        elif v["powertrain_code"] == "CNG":
            inputs_ok = has_eco_evidence and all(k in scoped_indexed for k in ("ncv", "ef_fuel"))
        else:
            inputs_ok = has_eco_evidence and all(
                k in scoped_indexed for k in ("density", "ncv", "ef_fuel")
            )
        if inputs_ok:
            applicable_inputs_count += 1

        mandatory_codes = list(
            req_map.get((str(v["subcategory_code"]), str(v["powertrain_code"])), ())
        )
        if v["powertrain_code"] in {"CNG", "FCEV"}:
            mandatory_codes = [
                "arai_fuel_efficiency_km_per_kg" if c == "arai_fuel_efficiency_kmpl" else c
                for c in mandatory_codes
            ]

        eligible, findings = validate_variant_for_mode(
            dataset_version=dataset_label,
            variant_id=str(v["id"]),
            powertrain_code=v["powertrain_code"],
            specs=v_specs,
            has_product_system=has_ps,
            has_compatible_product_system=compat_ps,
            unresolved_composition=bool(v["unresolved_composition"]),
            mass_balance_ok=bool(v["mass_balance_ok"]),
            boundary_ok=variant_boundary_ok,
            mandatory_codes=mandatory_codes,
            mode=mode,
            is_synthetic=bool(dv_meta["is_synthetic"]),
            redact_restricted=redact_restricted,
        )
        has_warnings = any(f.severity == "WARNING" for f in findings) or bool(scoped_warn)
        if not eligible:
            blocked_count += 1
            affected_vehicles.add(str(v["id"]))
        elif has_warnings:
            ready_with_warnings_count += 1
        else:
            ready_count += 1

        if structural_ok and valid_hash and inputs_ok and eligible:
            calculation_ready_count += 1

        for f in findings:
            all_findings.append(f.as_dict())
            if f.severity == "ERROR" and f.field:
                affected_specs.add((str(v["id"]), f.field))
            if f.evidence_ref:
                affected_sources.add(f.evidence_ref)

    strict_publication_blockers: list[dict[str, Any]] = []
    if mode == "PUBLICATION":
        pb_rows = (
            db.execute(
                text("""
                    SELECT b.rule, b.item, b.detail
                    FROM mobius.publish_blockers(:dv_id) b
                    UNION ALL
                    SELECT 'MISSING_REQUIRED_SPEC', s.variant_id::text,
                           'mandatory specification ' || s.code || ' is missing or unverified'
                    FROM mobius.missing_required_vehicle_specs(:dv_id) s
                """),
                {"dv_id": dataset_version_id},
            )
            .mappings()
            .all()
        )
        strict_publication_blockers = [
            {
                "rule": r["rule"],
                "item": None if redact_restricted else r["item"],
                "detail": r["detail"],
            }
            for r in pb_rows
        ]

    return {
        "dataset_version": dataset_label,
        "dataset_status": dv_meta["status"],
        "is_synthetic": bool(dv_meta["is_synthetic"]),
        "research_reference_only": bool(dv_meta["research_reference_only"]),
        "segment_code": segment_code,
        "mode": mode,
        "total_variants": len(variants),
        "empty_category": len(variants) == 0,
        "ready_clean": ready_count,
        "ready_with_assumptions": ready_with_warnings_count,
        "blocked": blocked_count,
        "readiness_dimensions": {
            "catalogue_coverage": len(variants),
            "structural_complete": structural_complete_count,
            "hash_verified": valid_hash_count,
            "research_evidence_available": research_evidence_count,
            "applicable_inputs_resolved": applicable_inputs_count,
            "calculation_ready": calculation_ready_count,
            "strict_publication_ready": len(variants) if not strict_publication_blockers else 0,
        },
        "root_cause_counts": root_causes,
        "unique_affected_vehicles": len(affected_vehicles),
        "unique_affected_specs": len(affected_specs),
        "unique_affected_sources": len(affected_sources),
        "error_count": sum(1 for f in all_findings if f["severity"] == "ERROR"),
        "warning_count": sum(1 for f in all_findings if f["severity"] == "WARNING"),
        "info_count": sum(1 for f in all_findings if f["severity"] == "INFO"),
        "findings": all_findings,
        "strict_publication_blockers": strict_publication_blockers,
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
    if release is not None and not allowed_internal and not release.is_active:
        raise MobiusError(
            "INTERNAL_ACCESS_DENIED",
            "Unapproved or inactive candidate releases require internal authorization",
            403,
        )

    category_reports: dict[str, Any] = {}
    if release is not None:
        for seg in CANONICAL_CATEGORIES:
            mapping = release.categories.get(seg)
            if mapping is None:
                category_reports[seg] = {
                    "segment_code": seg,
                    "mapped": False,
                    "total_variants": 0,
                    "empty_category": True,
                }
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
