"""Read-only, database-backed Track 3 catalogue and coverage API."""

import hmac
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app import execution as execution_module
from app.config import get_settings
from app.errors import MobiusError
from app.execution import (
    INTERNAL_SESSION_COOKIE,
    ExecutionService,
    enforce_internal_auth_state,
    evaluate_pinned_variants,
    get_execution,
    internal_access_authorized,
    internal_session_cookie_value,
    require_run_disclosure,
    resolve_snapshot,
)
from app.parameter_resolution import canonical_parameter, slider_step
from app.run_store import enqueue
from app.schemas import RunCreate, Scenario

router = APIRouter(tags=["catalogue"])


@contextmanager
def database() -> Iterator[Connection]:
    engine = create_engine(get_settings().database_url, pool_pre_ping=True)
    try:
        try:
            with engine.connect() as connection:
                yield connection
        except SQLAlchemyError as exc:
            raise MobiusError("DATABASE_UNAVAILABLE", "Database query failed", 503) from exc
    finally:
        engine.dispose()


_INTERNAL_ACCESS_MSG = (
    "Internal educational dataset requires local loopback or valid X-Mobius-Internal-Token"
)


def _require_internal_auth_if_draft(
    db: Connection, dataset_version: str | None, allowed_internal: bool
) -> None:
    if allowed_internal or dataset_version is None:
        return
    ds = (
        db.execute(
            text("""
                SELECT status, is_synthetic, research_reference_only
                FROM mobius.dataset_version WHERE label = :label
            """),
            {"label": dataset_version},
        )
        .mappings()
        .first()
    )
    if (
        ds is not None
        and not ds["is_synthetic"]
        and (ds["status"] != "published" or ds["research_reference_only"])
    ):
        raise MobiusError(
            "INTERNAL_ACCESS_DENIED",
            _INTERNAL_ACCESS_MSG,
            403,
        )


class InternalSessionRequest(BaseModel):
    token: str = ""


def _set_no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    response.headers["Vary"] = "Cookie, Authorization, X-Mobius-Internal-Token"


@router.get("/internal/session")
def internal_session_status(
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> dict[str, Any]:
    _set_no_store(response)
    return {
        "configured": bool(getattr(execution, "allow_internal_educational_use", False)),
        "token_required": bool(getattr(execution, "internal_access_token", None)),
        "authorized": internal_access_authorized(request, execution),
        "research_characterisation_enabled": bool(
            getattr(execution, "allow_research_characterisation", False)
            or getattr(execution.adapter, "research_factor_sets", None)
        ),
    }


@router.post("/internal/session")
def internal_session_login(
    body: InternalSessionRequest,
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> dict[str, Any]:
    _set_no_store(response)
    if not getattr(execution, "allow_internal_educational_use", False):
        raise MobiusError("INTERNAL_ACCESS_DENIED", "Internal educational mode is disabled", 403)
    expected = getattr(execution, "internal_access_token", None)
    if expected:
        supplied = body.token or (request.headers.get("x-mobius-internal-token") or "")
        if not supplied or not hmac.compare_digest(supplied, expected):
            raise MobiusError("INTERNAL_ACCESS_DENIED", _INTERNAL_ACCESS_MSG, 403)
        response.set_cookie(
            key=INTERNAL_SESSION_COOKIE,
            value=internal_session_cookie_value(expected),
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https",
            path="/",
        )
    elif not internal_access_authorized(request, execution):
        raise MobiusError("INTERNAL_ACCESS_DENIED", _INTERNAL_ACCESS_MSG, 403)
    return {"authorized": True}


@router.delete("/internal/session")
def internal_session_logout(response: Response) -> dict[str, Any]:
    _set_no_store(response)
    response.delete_cookie(key=INTERNAL_SESSION_COOKIE, path="/")
    return {"authorized": False}


@router.get("/dataset-versions")
def dataset_versions(
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> list[dict[str, Any]]:
    allowed_internal, _ = enforce_internal_auth_state(request, execution)
    if getattr(execution, "allow_internal_educational_use", False):
        _set_no_store(response)
    with database() as db:
        rows = db.execute(
            text("""SELECT d.id, d.label, d.status, d.created_at, d.published_at,
                           d.is_synthetic, d.research_reference_only,
                           (SELECT count(*) FROM mobius.vehicle_variant v
                            WHERE v.dataset_version_id = d.id) AS variant_count,
                           (SELECT count(*) FROM mobius.vehicle_product_system ps
                            JOIN mobius.vehicle_variant v ON v.id = ps.variant_id
                            WHERE v.dataset_version_id = d.id
                              AND ps.model_content_sha256 IS NOT NULL) AS pinned_count,
                           (SELECT count(*) FROM mobius.exchange x
                            JOIN mobius.process p ON p.id = x.process_id
                            WHERE p.dataset_version_id = d.id
                              AND x.is_cutoff IS TRUE
                              AND p.code != 'lfp-eol-recovered-materials-verma-2026'
                           ) AS cutoff_count
                    FROM mobius.dataset_version d
                    WHERE d.is_synthetic = :synthetic
                    AND (:allowed_internal
                         OR (d.status = 'published' AND NOT d.research_reference_only))
                    ORDER BY d.created_at DESC"""),
            {
                "synthetic": execution.adapter.synthetic,
                "allowed_internal": allowed_internal or execution.adapter.synthetic,
            },
        ).mappings()
        approved_sets = (
            execution_module.load_characterisation() if not execution.adapter.synthetic else {}
        )
        research_char_configured = bool(
            getattr(execution, "allow_research_characterisation", False)
            or getattr(execution.adapter, "research_factor_sets", None)
        )
        research_sets = (
            (
                getattr(execution.adapter, "research_factor_sets", None)
                or execution_module.load_research_characterisation()
            )
            if (not execution.adapter.synthetic and allowed_internal and research_char_configured)
            else {}
        )
        eval_summary = (
            evaluate_pinned_variants(
                db,
                engine_kind=execution.adapter.kind,
                engine_version=execution.adapter.version,
                approved_sets=approved_sets,
                research_sets=research_sets,
                include_internal=allowed_internal,
            )
            if not execution.adapter.synthetic
            else {"valid_published_datasets": set(), "valid_internal_datasets": set()}
        )
        valid_pub_ids = eval_summary["valid_published_datasets"]
        valid_int_ids = eval_summary["valid_internal_datasets"]
        out = []
        for row in rows:
            item = dict(row)
            has_pins = int(item.get("pinned_count") or 0) > 0
            item["production_eligible"] = (
                item["status"] == "published"
                and not item["research_reference_only"]
                and has_pins
                and bool(approved_sets)
                and item["id"] in valid_pub_ids
            ) or execution.adapter.synthetic
            item["research_eligible"] = bool(
                allowed_internal
                and item["status"] == "draft"
                and not item["research_reference_only"]
                and has_pins
                and item["id"] in valid_int_ids
            )
            cutoff_n = int(item.get("cutoff_count") or 0)
            item["inventory_completeness"] = {
                "status": (
                    "PARTIAL"
                    if cutoff_n > 0
                    else (
                        "RESEARCH_PROXY"
                        if (item["status"] != "published" or item["is_synthetic"])
                        else "COMPLETE"
                    )
                ),
                "cutoff_flows": cutoff_n,
                "breakeven_suitable": cutoff_n == 0,
                "comparison_suitable": cutoff_n == 0,
            }
            out.append(item)
        return out


@router.get("/variants")
def variants(
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    subcategory: str | None = None,
    powertrain: str | None = None,
    dataset_version: str | None = None,
) -> list[dict[str, Any]]:
    allowed_internal, _ = enforce_internal_auth_state(request, execution)
    if getattr(execution, "allow_internal_educational_use", False):
        _set_no_store(response)
    with database() as db:
        _require_internal_auth_if_draft(db, dataset_version, allowed_internal)
        rows = db.execute(
            text("""
                SELECT v.id, v.subcategory_code, v.powertrain_code, v.sub_type,
                       v.make, v.model, v.variant, v.model_year,
                       CASE WHEN d.is_synthetic
                            OR (v.source_id IS NOT NULL AND l.may_redistribute_values IS TRUE)
                            OR (:allowed_internal AND v.source_id IS NOT NULL
                                AND l.may_store_values IS TRUE AND l.may_transform_values IS TRUE)
                            THEN v.kerb_weight_kg ELSE NULL END AS kerb_weight_kg,
                       s.functional_unit, d.label AS dataset_version,
                       d.status AS dataset_status,
                       EXISTS (
                           SELECT 1 FROM mobius.vehicle_specification spec
                           WHERE spec.variant_id = v.id
                       ) AS has_specifications,
                       EXISTS (
                           SELECT 1 FROM mobius.vehicle_product_system ps
                           WHERE ps.variant_id = v.id
                       ) AS has_product_system
                FROM mobius.vehicle_variant v
                JOIN mobius.subcategory s ON s.code = v.subcategory_code
                JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
                LEFT JOIN mobius.source vs ON vs.id = v.source_id
                LEFT JOIN mobius.licence l ON l.id = vs.licence_id
                WHERE (CAST(:subcategory AS text) IS NULL OR v.subcategory_code = :subcategory)
                  AND (CAST(:powertrain AS text) IS NULL OR v.powertrain_code = :powertrain)
                  AND d.is_synthetic = :synthetic
                  AND (:allowed_internal OR NOT d.research_reference_only)
                  AND (:allowed_internal OR d.status = 'published' OR d.is_synthetic)
                  AND (d.label = CAST(:dataset_version AS text)
                       OR (CAST(:dataset_version AS text) IS NULL
                           AND ((d.status = 'published' AND NOT d.research_reference_only)
                                OR d.is_synthetic)))
                ORDER BY v.model, v.variant
            """),
            {
                "subcategory": subcategory,
                "powertrain": powertrain,
                "synthetic": execution.adapter.synthetic,
                "dataset_version": dataset_version,
                "allowed_internal": allowed_internal,
            },
        ).mappings()
        result = []
        for row in rows:
            item = dict(row)
            item["make"] = item["make"] or ""
            result.append(item)
        return result


@router.get("/parameters")
def parameters(
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    dataset_version: str | None = None,
) -> list[dict[str, Any]]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    if getattr(execution, "allow_internal_educational_use", False):
        _set_no_store(response)
    with database() as db:
        _require_internal_auth_if_draft(db, dataset_version, allowed_internal)
        if auth_denied and dataset_version is None and not execution.adapter.synthetic:
            published_exists = db.execute(
                text("""
                    SELECT 1 FROM mobius.dataset_version
                    WHERE is_synthetic = :synthetic
                      AND NOT research_reference_only
                      AND status = 'published'
                      AND EXISTS (SELECT 1 FROM mobius.parameter p2
                                  WHERE p2.dataset_version_id = dataset_version.id)
                    LIMIT 1
                """),
                {"synthetic": execution.adapter.synthetic},
            ).scalar_one_or_none()
            if published_exists is None:
                raise MobiusError(
                    "INTERNAL_ACCESS_DENIED",
                    _INTERNAL_ACCESS_MSG,
                    403,
                )
        rows = db.execute(
            text("""
                SELECT p.code, p.description AS label, p.unit_symbol AS unit,
                       p.base_value AS base, p.low_value AS low, p.high_value AS high,
                       p.source_id, p.locator, p.assumption_note, p.publication_status,
                       p.reference_period, p.verification, p.source_type, p.origin,
                       p.transformation, p.estimation_basis,
                       d.label AS dataset_version, s.citation_key, s.title,
                       s.publisher, s.edition, s.url, l.code AS licence_code,
                       l.may_redistribute_values, l.may_store_values, l.may_transform_values
                FROM mobius.parameter p
                JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
                LEFT JOIN mobius.source s ON s.id = p.source_id
                LEFT JOIN mobius.licence l ON l.id = s.licence_id
                WHERE d.label = COALESCE(CAST(:dataset_version AS text),
                    (SELECT label FROM mobius.dataset_version
                     WHERE is_synthetic = :synthetic
                     AND NOT research_reference_only
                     AND (:allowed_internal OR status = 'published' OR is_synthetic)
                       AND EXISTS (SELECT 1 FROM mobius.parameter p2
                                   WHERE p2.dataset_version_id = dataset_version.id)
                     ORDER BY created_at DESC, id DESC LIMIT 1))
                  AND d.is_synthetic = :synthetic
                  AND (:allowed_internal OR NOT d.research_reference_only)
                  AND (:allowed_internal OR d.status = 'published' OR d.is_synthetic)
                ORDER BY p.code, d.created_at DESC
            """),
            {
                "dataset_version": dataset_version,
                "synthetic": execution.adapter.synthetic,
                "allowed_internal": allowed_internal,
            },
        ).mappings()
        # A display list: a problem with one row is reported on that row, never by refusing the
        # whole list. Runs apply the strict checks (resolve_snapshot) before calculating.
        result = []
        seen: set[str] = set()
        for row in rows:
            withheld = bool(row["source_id"]) and not (
                row["may_redistribute_values"]
                or (allowed_internal and row["may_store_values"] and row["may_transform_values"])
            )
            problem = None
            try:
                normalized = canonical_parameter(
                    {
                        **dict(row),
                        "unit_symbol": row["unit"],
                        "base_value": row["base"],
                        "low_value": row["low"],
                        "high_value": row["high"],
                    }
                )
            except ValueError as exc:
                problem = f"Not usable by the engine: {exc}"
                normalized = {
                    "code": row["code"],
                    "unit_symbol": row["unit"],
                    "base_value": row["base"],
                    "low_value": row["low"],
                    "high_value": row["high"],
                }
            code = normalized["code"]
            if code in seen:
                problem = f"Another record already supplies {code}; shown under its own code"
                code = row["code"]
            seen.add(code)
            source = None
            if row["source_id"]:
                source = (
                    {
                        "id": row["source_id"],
                        "citation_key": row["citation_key"],
                        "title": "",
                        "publisher": "",
                        "edition": "",
                        "locator": "",
                        "licence_code": row["licence_code"],
                        "url": "",
                    }
                    if withheld
                    else {
                        "id": row["source_id"],
                        "citation_key": row["citation_key"],
                        "title": row["title"],
                        "publisher": row["publisher"],
                        "edition": row["edition"],
                        "locator": row["locator"] or "",
                        "licence_code": row["licence_code"],
                        "url": row["url"],
                    }
                )
            fields = {
                "source_type": row["source_type"],
                "verification": row["verification"],
                "origin": row["origin"],
                "transformation": row["transformation"],
                "estimation_basis": row["estimation_basis"],
                "publication_status": row["publication_status"],
            }
            base = None if withheld else normalized["base_value"]
            low = None if withheld else normalized["low_value"]
            high = None if withheld else normalized["high_value"]
            status = (
                "sourced"
                if source and (base is not None or withheld)
                else "assumption"
                if base is not None
                else "source_required"
            )
            notes = [
                f"Dataset {row['dataset_version']}",
                f"record {row['code']}",
                f"period {row['reference_period'] or 'unknown'}",
                f"verification {row['verification']}",
            ]
            if problem and not withheld:
                notes.append(problem)
            result.append(
                {
                    "code": code,
                    "label": row["code"] if withheld else row["label"],
                    "unit": normalized["unit_symbol"],
                    "base": base,
                    "low": low,
                    "high": high,
                    "step": slider_step(low, high),
                    "applies_to": [],
                    "status": status,
                    "why": "Value withheld by source licence"
                    if withheld
                    else (row["assumption_note"] or row["label"]),
                    "source": source,
                    # All six fields, or none: rows loaded before migration 0008 lack four.
                    "quality": fields if all(fields.values()) and not withheld else None,
                    "note": "; ".join(notes),
                    "withheld": (
                        f"Value withheld: the {row['licence_code']} licence does not allow "
                        "redistributing values"
                        if withheld
                        else None
                    ),
                }
            )
        if "grid_ef" not in seen:
            grid = (
                db.execute(
                    text("""
                    SELECT e.amount, u.symbol AS mass_unit, ru.symbol AS energy_unit,
                           d.label AS dataset_version, es.locator, s.id AS source_id,
                           p.source_type, p.verification, p.origin, p.transformation,
                           p.estimation_basis, p.publication_status, s.url,
                           s.citation_key, s.title, s.publisher, s.edition,
                           l.code AS licence_code, l.may_redistribute_values,
                           l.may_store_values, l.may_transform_values
                    FROM mobius.process p
                    JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
                    JOIN mobius.exchange e ON e.process_id = p.id
                      AND e.is_elementary AND e.flow_code = 'co2_fossil_air'
                    JOIN mobius.unit u ON u.id = e.unit_id
                    JOIN mobius.exchange ref ON ref.process_id = p.id AND ref.is_reference
                    JOIN mobius.unit ru ON ru.id = ref.unit_id
                    JOIN mobius.exchange_source es ON es.exchange_id = e.id AND es.role = 'primary'
                    JOIN mobius.source s ON s.id = es.source_id
                    JOIN mobius.licence l ON l.id = s.licence_id
                    WHERE p.code = 'grid-cea-v22-fy2025-26'
                      AND d.is_synthetic = :synthetic
                      AND (:allowed_internal OR NOT d.research_reference_only)
                      AND (:allowed_internal OR d.status = 'published' OR d.is_synthetic)
                      AND d.label = COALESCE(CAST(:version AS text),
                          (SELECT label FROM mobius.dataset_version
                           WHERE is_synthetic = :synthetic
                           AND NOT research_reference_only
                           AND (:allowed_internal OR status = 'published' OR is_synthetic)
                             AND EXISTS (SELECT 1 FROM mobius.process p2
                                         WHERE p2.dataset_version_id = dataset_version.id
                                           AND p2.code = 'grid-cea-v22-fy2025-26')
                           ORDER BY created_at DESC, id DESC LIMIT 1))
                """),
                    {
                        "synthetic": execution.adapter.synthetic,
                        "version": dataset_version,
                        "allowed_internal": allowed_internal,
                    },
                )
                .mappings()
                .all()
            )
            # Shown only when it is unambiguous, in kg/kWh and displayable; runs check it again.
            item = grid[0] if len(grid) == 1 else None
            if (
                item is not None
                and (item["mass_unit"], item["energy_unit"]) == ("kg", "kWh")
                and (
                    item["may_redistribute_values"]
                    or (
                        allowed_internal
                        and item["may_store_values"]
                        and item["may_transform_values"]
                    )
                )
            ):
                grid_quality = {
                    field: item[field]
                    for field in (
                        "source_type",
                        "verification",
                        "origin",
                        "transformation",
                        "estimation_basis",
                        "publication_status",
                    )
                }
                result.append(
                    {
                        "code": "grid_ef",
                        "label": "CEA FY2025-26 grid emission factor",
                        "unit": "kg CO2/kWh",
                        "base": item["amount"],
                        "low": None,
                        "high": None,
                        "step": 0,
                        "applies_to": ["BEV"],
                        "status": "sourced",
                        "why": "Selected dataset grid process",
                        "source": {
                            "id": item["source_id"],
                            "citation_key": item["citation_key"],
                            "title": item["title"],
                            "publisher": item["publisher"],
                            "edition": item["edition"],
                            "locator": item["locator"],
                            "licence_code": item["licence_code"],
                            "url": item["url"],
                        },
                        "quality": grid_quality,
                        "withheld": None,
                        "note": (
                            f"Dataset {item['dataset_version']}; process grid-cea-v22-fy2025-26"
                        ),
                    }
                )
        return result


def coverage_for(
    db: Connection,
    variant_id: UUID,
    execution: ExecutionService | None = None,
    *,
    allow_internal_educational_use: bool = False,
) -> dict[str, Any]:
    variant = (
        db.execute(
            text("""
            SELECT v.id, v.subcategory_code, v.powertrain_code, v.kerb_weight_kg,
                   v.dataset_version_id, d.status, d.is_synthetic, d.research_reference_only
            FROM mobius.vehicle_variant v
            JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
            WHERE v.id = :id
        """),
            {"id": variant_id},
        )
        .mappings()
        .first()
    )
    if variant is None:
        raise MobiusError("NOT_AVAILABLE", "Variant does not exist", 404)
    internal_draft_ok = (
        allow_internal_educational_use
        and not variant["is_synthetic"]
        and not variant["research_reference_only"]
        and variant["status"] == "draft"
    )
    gaps = []
    if variant["research_reference_only"]:
        gaps.append(
            {
                "code": "dataset_version",
                "label": "Reference-only dataset",
                "stage": "scenario",
                "reason": "Reference-only dataset cannot be used for calculation",
                "assumable": False,
            }
        )
    elif variant["status"] != "published" and not (
        (execution is not None and execution.adapter.synthetic and variant["is_synthetic"])
        or internal_draft_ok
    ):
        gaps.append(
            {
                "code": "dataset_version",
                "label": "Published dataset",
                "stage": "scenario",
                "reason": "Variant belongs to an unpublished dataset",
                "assumable": False,
            }
        )
    if variant["kerb_weight_kg"] is None:
        gaps.append(
            {
                "code": "kerb_weight_kg",
                "label": "Kerb mass",
                "stage": "materials",
                "reason": "No vehicle-specific kerb mass",
                "assumable": True,
                "unit": "kg",
            }
        )
    profile = (
        db.execute(
            text("""
            SELECT required_parameters, required_specifications
            FROM mobius.category_profile_production
            WHERE NOT :synthetic AND subcategory_code = :subcategory
              AND powertrain_code = :powertrain
            UNION ALL
            SELECT required_parameters, required_specifications
            FROM mobius.category_profile
            WHERE :synthetic AND subcategory_code = :subcategory
              AND powertrain_code = :powertrain
            UNION ALL
            SELECT required_parameters, required_specifications
            FROM mobius.category_profile
            WHERE NOT :synthetic AND subcategory_code = :subcategory
              AND powertrain_code = :powertrain
              AND NOT (subcategory_code = 'CAR_COMPACT_SUV'
                       AND powertrain_code IN ('ICE_PETROL','BEV'))
              AND NOT EXISTS (SELECT 1 FROM mobius.category_profile_production prod
                              WHERE prod.subcategory_code = :subcategory
                                AND prod.powertrain_code = :powertrain)
        """),
            {
                "subcategory": variant["subcategory_code"],
                "powertrain": variant["powertrain_code"],
                "synthetic": variant["is_synthetic"],
            },
        )
        .mappings()
        .first()
    )
    if profile is None:
        gaps.append(
            {
                "code": "category_profile",
                "label": "Required parameter profile",
                "stage": "parameter",
                "reason": "No parameter requirements defined for this pair",
                "assumable": False,
            }
        )
    else:
        required = profile["required_parameters"]
        parameter_rows = (
            db.execute(
                text("""
                SELECT p.code, p.unit_symbol, p.source_id,
                       l.may_store_values, l.may_transform_values, l.may_redistribute_values
                FROM mobius.parameter p
                LEFT JOIN mobius.source s ON s.id = p.source_id
                LEFT JOIN mobius.licence l ON l.id = s.licence_id
                WHERE p.dataset_version_id = :version
            """),
                {"version": variant["dataset_version_id"]},
            )
            .mappings()
            .all()
        )
        normalized_rows = []
        for item in parameter_rows:
            try:
                normalized_rows.append(canonical_parameter(dict(item)))
            except ValueError:
                continue
        available = {item["code"] for item in normalized_rows}
        restricted = {
            item["code"]
            for item in normalized_rows
            if not variant["is_synthetic"]
            and (
                item["source_id"] is None
                or item["may_store_values"] is not True
                or item["may_transform_values"] is not True
                or (not internal_draft_ok and item["may_redistribute_values"] is not True)
            )
        }
        for code in sorted(set(required) & restricted):
            gaps.append(
                {
                    "code": code,
                    "label": code,
                    "stage": "parameter",
                    "reason": (
                        "Required parameter lacks a source or numerical disclosure permission"
                    ),
                    "assumable": False,
                }
            )
        for code in sorted(set(required) - available):
            gaps.append(
                {
                    "code": code,
                    "label": code,
                    "stage": "parameter",
                    "reason": "Required parameter is absent from this dataset version",
                    "assumable": False,
                }
            )
        specification_rows = {
            item["code"]: item
            for item in db.execute(
                text("""
                    SELECT s.code, s.source_id, s.locator, s.assumption_note,
                           mobius.is_exact_verified_vehicle_spec(
                               s.quality, s.evidence_class, s.source_observation_status,
                               s.derivation_status, s.evidence_grade, s.legacy_classification_exempt
                           ) AS is_exact_oem_verified,
                           mobius.is_permitted_internal_research_spec(
                               :dataset_status, s.quality, s.assumption_note, s.evidence_class,
                               s.source_observation_status, s.derivation_status,
                               s.evidence_grade, s.legacy_classification_exempt
                           ) AS is_internal_permitted,
                           l.may_store_values, l.may_transform_values, l.may_redistribute_values
                    FROM mobius.vehicle_specification s
                    LEFT JOIN mobius.source src ON src.id = s.source_id
                    LEFT JOIN mobius.licence l ON l.id = src.licence_id
                    WHERE s.variant_id = :variant
                """),
                {"variant": variant_id, "dataset_status": str(variant["status"])},
            ).mappings()
        }
        for code in sorted(set(profile["required_specifications"])):
            spec_item = specification_rows.get(code)
            if spec_item is None or spec_item["source_id"] is None or not spec_item["locator"]:
                spec_ok = False
            elif internal_draft_ok:
                spec_ok = (
                    spec_item["may_store_values"] is True
                    and spec_item["may_transform_values"] is True
                    and bool(spec_item["is_internal_permitted"])
                )
            else:
                spec_ok = (
                    bool(spec_item["is_exact_oem_verified"])
                    and spec_item["may_store_values"] is True
                    and spec_item["may_redistribute_values"] is True
                )
            if not spec_ok:
                gaps.append(
                    {
                        "code": code,
                        "label": code,
                        "stage": "parameter",
                        "reason": "Mandatory vehicle specification is absent or unverified",
                        "assumable": False,
                    }
                )
    composition = (
        db.execute(
            text(
                "SELECT count(*) AS count, sum(mass_kg) AS mass "
                "FROM mobius.vehicle_composition WHERE variant_id = :id"
            ),
            {"id": variant_id},
        )
        .mappings()
        .one()
    )
    if composition["count"] == 0:
        gaps.append(
            {
                "code": "vehicle_composition",
                "label": "Vehicle composition",
                "stage": "materials",
                "reason": "No vehicle-specific material inventory",
                "assumable": False,
            }
        )
    elif (
        variant["kerb_weight_kg"] is not None
        and abs(composition["mass"] - variant["kerb_weight_kg"]) > 0.03 * variant["kerb_weight_kg"]
    ):
        gaps.append(
            {
                "code": "composition_mass_balance",
                "label": "Composition mass balance",
                "stage": "materials",
                "reason": "Material inventory differs from kerb mass by more than 3%",
                "assumable": False,
            }
        )
    model = (
        db.execute(
            text("""SELECT engine, engine_version, synthetic FROM mobius.vehicle_product_system
                WHERE variant_id = :id"""),
            {"id": variant_id},
        )
        .mappings()
        .first()
    )
    if (
        model is None
        or execution is None
        or model["engine"] != execution.adapter.kind
        or (
            model["engine_version"] != execution.adapter.version
            or bool(model["synthetic"]) != execution.adapter.synthetic
        )
    ):
        gaps.append(
            {
                "code": "product_system",
                "label": "Seven-stage product system",
                "stage": "scenario",
                "reason": "No compatible engine product system is linked",
                "assumable": False,
            }
        )
    specs = db.execute(
        text("SELECT count(*) FROM mobius.vehicle_specification WHERE variant_id = :id"),
        {"id": variant_id},
    ).scalar_one()
    if specs == 0:
        gaps.append(
            {
                "code": "vehicle_specifications",
                "label": "Vehicle specifications",
                "stage": "parameter",
                "reason": "No variant-specific specifications",
                "assumable": False,
            }
        )
    if not variant["is_synthetic"]:
        if internal_draft_ok:
            missing_spec_sources = db.execute(
                text(
                    "SELECT count(*) FROM mobius.vehicle_specification s "
                    "WHERE s.variant_id = :id AND ("
                    "  s.source_id IS NULL OR nullif(s.locator, '') IS NULL "
                    "  OR NOT mobius.is_permitted_internal_research_spec("
                    "    :dataset_status, s.quality, s.assumption_note, s.evidence_class, "
                    "    s.source_observation_status, s.derivation_status, "
                    "    s.evidence_grade, s.legacy_classification_exempt"
                    "  )"
                    ")"
                ),
                {"id": variant_id, "dataset_status": str(variant["status"])},
            ).scalar_one()
        else:
            missing_spec_sources = db.execute(
                text(
                    "SELECT count(*) FROM mobius.vehicle_specification s "
                    "WHERE s.variant_id = :id AND ("
                    "  s.source_id IS NULL OR nullif(s.locator, '') IS NULL "
                    "  OR NOT mobius.is_exact_verified_vehicle_spec("
                    "    s.quality, s.evidence_class, s.source_observation_status, "
                    "    s.derivation_status, s.evidence_grade, s.legacy_classification_exempt"
                    "  )"
                    ")"
                ),
                {"id": variant_id},
            ).scalar_one()
        if missing_spec_sources:
            gaps.append(
                {
                    "code": "vehicle_specification_sources",
                    "label": "Verified specification sources",
                    "stage": "parameter",
                    "reason": "Variant specifications lack verified source links",
                    "assumable": False,
                }
            )
        missing_composition_sources = db.execute(
            text(
                "SELECT count(*) FROM mobius.vehicle_composition "
                "WHERE variant_id = :id AND (source_id IS NULL OR locator IS NULL)"
            ),
            {"id": variant_id},
        ).scalar_one()
        if missing_composition_sources:
            gaps.append(
                {
                    "code": "composition_sources",
                    "label": "Composition sources",
                    "stage": "materials",
                    "reason": "Material inventory lacks source links",
                    "assumable": False,
                }
            )
    return {"variant_id": variant_id, "complete": not gaps, "gaps": gaps}


@router.get("/variants/{variant_id}/coverage")
def coverage(
    variant_id: UUID,
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    scenario: str | None = None,
) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    if getattr(execution, "allow_internal_educational_use", False):
        _set_no_store(response)
    with database() as db:
        if not allowed_internal:
            ds_row = (
                db.execute(
                    text("""
                        SELECT d.status, d.is_synthetic, d.research_reference_only
                        FROM mobius.vehicle_variant v
                        JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
                        WHERE v.id = :id
                    """),
                    {"id": variant_id},
                )
                .mappings()
                .first()
            )
            if (
                ds_row is not None
                and not ds_row["is_synthetic"]
                and (ds_row["status"] != "published" or ds_row["research_reference_only"])
            ):
                raise MobiusError(
                    "INTERNAL_ACCESS_DENIED",
                    _INTERNAL_ACCESS_MSG,
                    403,
                )
        report = coverage_for(
            db, variant_id, execution, allow_internal_educational_use=allowed_internal
        )
        if scenario is not None:
            try:
                parsed = Scenario.model_validate_json(scenario)
                resolve_snapshot(
                    db,
                    variant_id,
                    parsed,
                    execution.adapter,
                    allow_internal_educational_use=allowed_internal,
                    allow_research_characterisation=execution.allow_research_characterisation,
                    internal_auth_denied=auth_denied,
                )
            except ValueError as exc:
                report["gaps"].append(
                    {
                        "code": "VALIDATION_ERROR",
                        "label": "Scenario",
                        "stage": "scenario",
                        "reason": str(exc),
                        "assumable": False,
                    }
                )
            except MobiusError as exc:
                if exc.code == "INTERNAL_ACCESS_DENIED":
                    raise
                report["gaps"].append(
                    {
                        "code": exc.code,
                        "label": "Scenario",
                        "stage": "scenario",
                        "reason": exc.message,
                        "assumable": False,
                    }
                )
            report["complete"] = not report["gaps"]
        return report


@router.post("/runs", status_code=202)
def create_run(
    body: RunCreate,
    request: Request,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    with execution.engine.begin() as db:
        version_id, snapshot = resolve_snapshot(
            db,
            body.variant_id,
            body.scenario,
            execution.adapter,
            allow_internal_educational_use=allowed_internal,
            allow_research_characterisation=execution.allow_research_characterisation,
            internal_auth_denied=auth_denied,
        )
        run_id, _ = enqueue(db, version_id, body.variant_id, snapshot, execution.adapter.kind)
    with execution.db() as db:
        return _run_status(
            db,
            run_id,
            allow_internal_educational_use=allowed_internal,
            internal_auth_denied=auth_denied,
        )


@router.get("/runs/{run_id}")
def run_status(
    run_id: UUID,
    request: Request,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    with database() as db:
        return _run_status(
            db,
            run_id,
            allow_internal_educational_use=allowed_internal,
            internal_auth_denied=auth_denied,
        )


def _run_status(
    db: Connection,
    run_id: UUID,
    *,
    allow_internal_educational_use: bool = False,
    internal_auth_denied: bool = False,
) -> dict[str, Any]:
    row = (
        db.execute(
            text("""
                SELECT r.id, r.variant_id, r.dataset_version_id, r.status, r.snapshot_hash,
                       d.label AS dataset_version, r.engine, r.created_at, r.finished_at, r.error
                FROM mobius.calc_run r
                JOIN mobius.dataset_version d ON d.id = r.dataset_version_id
                WHERE r.id = :id
            """),
            {"id": run_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise MobiusError("NOT_AVAILABLE", "Run does not exist", 404)
    require_run_disclosure(
        db,
        row["dataset_version_id"],
        row["variant_id"],
        allow_internal_educational_use=allow_internal_educational_use,
        internal_auth_denied=internal_auth_denied,
    )
    payload = dict(row)
    payload.pop("dataset_version_id", None)
    return {**payload, "mode": "live"}


@router.get("/runs/{run_id}/snapshot")
def run_snapshot(
    run_id: UUID,
    request: Request,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    with database() as db:
        row = (
            db.execute(
                text(
                    "SELECT snapshot, snapshot_hash, dataset_version_id, variant_id "
                    "FROM mobius.calc_run WHERE id = :id"
                ),
                {"id": run_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise MobiusError("NOT_AVAILABLE", "Run does not exist", 404)
        require_run_disclosure(
            db,
            row["dataset_version_id"],
            row["variant_id"],
            allow_internal_educational_use=allowed_internal,
            internal_auth_denied=auth_denied,
        )
        return {
            "run_id": run_id,
            "snapshot_hash": row["snapshot_hash"],
            "snapshot": row["snapshot"],
        }
