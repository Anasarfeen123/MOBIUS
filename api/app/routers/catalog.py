"""Read-only, database-backed Track 3 catalogue and coverage API."""

import base64
import hmac
import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.errors import MobiusError
from app.execution import (
    INTERNAL_SESSION_COOKIE,
    ExecutionService,
    active_characterisation_sets,
    enforce_internal_auth_state,
    evaluate_pinned_variants,
    get_execution,
    internal_access_authorized,
    internal_session_cookie_value,
    require_run_disclosure,
    resolve_snapshot,
    run_failure,
)
from app.parameter_resolution import canonical_parameter, slider_step
from app.run_store import enqueue
from app.schemas import CatalogObservationPage, RunCreate, Scenario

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


def _vehicle_identity_id(make: str | None, model: str, variant: str, powertrain_code: str) -> str:
    key = ":".join(
        [
            (make or "").strip().lower(),
            model.strip().lower(),
            variant.strip().lower(),
            powertrain_code.strip().upper(),
        ]
    )
    return str(uuid5(NAMESPACE_URL, f"mobius:vehicle:{key}"))


def _encode_cursor(offset: int) -> str:
    raw = json.dumps({"offset": offset}, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _decode_cursor(cursor: str | None) -> int:
    if cursor is None:
        return 0
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8"))
        offset = int(payload["offset"])
        if offset < 0:
            raise ValueError("negative offset")
        return offset
    except (ValueError, KeyError, TypeError) as exc:
        raise MobiusError("VALIDATION_ERROR", "Invalid pagination cursor", 422) from exc


def _resolve_target_dataset(
    db: Connection,
    dataset_version: str | None,
    *,
    synthetic: bool,
    allowed_internal: bool,
    auth_denied: bool,
    has_rows_table: str,
) -> str | None:
    _require_internal_auth_if_draft(db, dataset_version, allowed_internal)
    if dataset_version is not None:
        return dataset_version
    if auth_denied and not synthetic:
        published_exists = db.execute(
            text(f"""
                SELECT 1 FROM mobius.dataset_version d
                WHERE d.is_synthetic = :synthetic
                  AND NOT d.research_reference_only
                  AND mobius.public_dataset_allowed(d.id)
                  AND EXISTS (SELECT 1 FROM {has_rows_table} t WHERE t.dataset_version_id = d.id)
                LIMIT 1
            """),
            {"synthetic": synthetic},
        ).scalar_one_or_none()
        if published_exists is None:
            raise MobiusError("INTERNAL_ACCESS_DENIED", _INTERNAL_ACCESS_MSG, 403)
    return db.execute(
        text(f"""
            SELECT d.label FROM mobius.dataset_version d
            WHERE d.is_synthetic = :synthetic
              AND (:allowed_internal OR NOT d.research_reference_only)
              AND (:allowed_internal OR d.is_synthetic OR mobius.public_dataset_allowed(d.id))
              AND EXISTS (SELECT 1 FROM {has_rows_table} t WHERE t.dataset_version_id = d.id)
            ORDER BY d.created_at DESC, d.id DESC
            LIMIT 1
        """),
        {"synthetic": synthetic, "allowed_internal": allowed_internal},
    ).scalar_one_or_none()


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
                         OR mobius.public_dataset_allowed(d.id))
                    ORDER BY d.created_at DESC"""),
            {
                "synthetic": execution.adapter.synthetic,
                "allowed_internal": allowed_internal or execution.adapter.synthetic,
            },
        ).mappings()
        approved_sets, research_sets = active_characterisation_sets(
            allow_internal_educational_use=allowed_internal,
            allow_research_characterisation=bool(
                getattr(execution, "allow_research_characterisation", False)
                or getattr(execution.adapter, "research_factor_sets", None)
            ),
            adapter=execution.adapter,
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
    all_versions: bool = False,
    q: str | None = None,
    sort: str = "model",
    limit: int | None = None,
    offset: int = 0,
) -> list[dict[str, Any]]:
    allowed_internal, _ = enforce_internal_auth_state(request, execution)
    if getattr(execution, "allow_internal_educational_use", False):
        _set_no_store(response)
    if sort not in {"model", "variant", "powertrain", "model_year"}:
        raise MobiusError("VALIDATION_ERROR", "Unsupported sort field", 422)
    order_sql = {
        "model": "v.model, v.variant, d.created_at DESC",
        "variant": "v.variant, v.model, d.created_at DESC",
        "powertrain": "v.powertrain_code, v.model, v.variant",
        "model_year": "v.model_year DESC NULLS LAST, v.model, v.variant",
    }[sort]
    limit_val = max(1, min(limit, 500)) if limit is not None else None
    offset_val = max(0, offset)
    with database() as db:
        _require_internal_auth_if_draft(db, dataset_version, allowed_internal)
        rows = db.execute(
            text(f"""
                SELECT v.id, v.dataset_version_id, v.subcategory_code, v.powertrain_code,
                       v.sub_type, v.make, v.model, v.variant, v.model_year,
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
                       ) AS has_product_system,
                       EXISTS (
                           SELECT 1 FROM mobius.vehicle_product_system ps
                           WHERE ps.variant_id = v.id
                             AND ps.engine::text = :engine_kind
                             AND ps.engine_version = :engine_version
                             AND ps.synthetic = :synthetic
                       ) AS has_compatible_product_system,
                       (
                           SELECT count(*) FROM mobius.vehicle_composition vc
                           WHERE vc.variant_id = v.id
                       ) AS comp_count,
                       (
                           SELECT coalesce(sum(vc.mass_kg), 0.0) FROM mobius.vehicle_composition vc
                           WHERE vc.variant_id = v.id
                       ) AS comp_mass
                FROM mobius.vehicle_variant v
                JOIN mobius.subcategory s ON s.code = v.subcategory_code
                JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
                LEFT JOIN mobius.source vs ON vs.id = v.source_id
                LEFT JOIN mobius.licence l ON l.id = vs.licence_id
                WHERE (CAST(:subcategory AS text) IS NULL OR v.subcategory_code = :subcategory)
                  AND (CAST(:powertrain AS text) IS NULL OR v.powertrain_code = :powertrain)
                  AND (CAST(:q AS text) IS NULL
                       OR v.model ILIKE '%' || :q || '%'
                       OR v.variant ILIKE '%' || :q || '%'
                       OR coalesce(v.make, '') ILIKE '%' || :q || '%')
                  AND d.is_synthetic = :synthetic
                  AND (:allowed_internal OR NOT d.research_reference_only)
                  AND (:allowed_internal OR d.is_synthetic OR mobius.public_dataset_allowed(d.id))
                  AND (:all_versions
                       OR d.label = CAST(:dataset_version AS text)
                       OR (CAST(:dataset_version AS text) IS NULL
                           AND ((d.status = 'published' AND NOT d.research_reference_only)
                                OR d.is_synthetic)))
                ORDER BY {order_sql}, v.id
                LIMIT :limit_val OFFSET :offset_val
            """),
            {
                "subcategory": subcategory,
                "powertrain": powertrain,
                "q": q.strip() if q else None,
                "synthetic": execution.adapter.synthetic,
                "engine_kind": execution.adapter.kind,
                "engine_version": execution.adapter.version,
                "dataset_version": dataset_version,
                "allowed_internal": allowed_internal,
                "all_versions": all_versions,
                "limit_val": limit_val,
                "offset_val": offset_val,
            },
        ).mappings()
        result = []
        for row in rows:
            item = dict(row)
            has_specs = bool(item["has_specifications"])
            has_ps = bool(item["has_product_system"])
            has_compat_ps = bool(item.pop("has_compatible_product_system"))
            comp_cnt = int(item.pop("comp_count"))
            comp_mass = float(item.pop("comp_mass"))
            item.pop("dataset_version_id", None)
            reasons: list[str] = []
            if not has_specs:
                reasons.append("Vehicle specifications missing")
            if not has_ps:
                reasons.append("No linked product system (catalog metadata only)")
            elif not has_compat_ps:
                reasons.append("Product system engine mode/version mismatch")
            if has_ps and comp_cnt == 0:
                reasons.append("Material composition missing")
            elif (
                has_ps
                and item["kerb_weight_kg"] is not None
                and abs(comp_mass - float(item["kerb_weight_kg"]))
                > 0.03 * float(item["kerb_weight_kg"])
            ):
                reasons.append("Material composition fails 3% kerb mass balance")

            if not has_ps and not has_specs:
                cov_status = "unknown"
            elif not has_ps:
                cov_status = "metadata_only"
            elif not reasons:
                cov_status = "complete"
            else:
                cov_status = "incomplete"

            item["make"] = item["make"] or ""
            item["vehicle_identity_id"] = _vehicle_identity_id(
                item["make"],
                str(item["model"]),
                str(item["variant"]),
                str(item["powertrain_code"]),
            )
            item["coverage_status"] = cov_status
            item["coverage_reasons"] = reasons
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
                      AND mobius.public_dataset_allowed(dataset_version.id)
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
                     AND (:allowed_internal OR is_synthetic
                          OR mobius.public_dataset_allowed(dataset_version.id))
                       AND EXISTS (SELECT 1 FROM mobius.parameter p2
                                   WHERE p2.dataset_version_id = dataset_version.id)
                     ORDER BY created_at DESC, id DESC LIMIT 1))
                  AND d.is_synthetic = :synthetic
                  AND (:allowed_internal OR NOT d.research_reference_only)
                  AND (:allowed_internal OR d.is_synthetic OR mobius.public_dataset_allowed(d.id))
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
                        "may_redistribute_values": bool(row["may_redistribute_values"]),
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
                        "may_redistribute_values": bool(row["may_redistribute_values"]),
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
                      AND (:allowed_internal OR d.is_synthetic
                           OR mobius.public_dataset_allowed(d.id))
                      AND d.label = COALESCE(CAST(:version AS text),
                          (SELECT label FROM mobius.dataset_version
                           WHERE is_synthetic = :synthetic
                           AND NOT research_reference_only
                           AND (:allowed_internal OR is_synthetic
                          OR mobius.public_dataset_allowed(dataset_version.id))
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


@router.get("/processes")
def processes(
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    dataset_version: str | None = None,
    q: str | None = None,
    category: str | None = None,
    verification: str | None = None,
    sort: str = "code",
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    if getattr(execution, "allow_internal_educational_use", False):
        _set_no_store(response)
    if sort not in {"code", "name", "stage", "verification"}:
        raise MobiusError("VALIDATION_ERROR", "Unsupported sort field", 422)
    order_sql = {
        "code": "p.code ASC, p.id ASC",
        "name": "p.name ASC, p.id ASC",
        "stage": "p.stage::text ASC, p.code ASC, p.id ASC",
        "verification": "p.verification::text ASC, p.code ASC, p.id ASC",
    }[sort]
    limit_val = max(1, min(limit, 200))
    offset_val = _decode_cursor(cursor)

    with database() as db:
        resolved_label = _resolve_target_dataset(
            db,
            dataset_version,
            synthetic=execution.adapter.synthetic,
            allowed_internal=allowed_internal,
            auth_denied=auth_denied,
            has_rows_table="mobius.process",
        )
        if resolved_label is None:
            return {"items": [], "next_cursor": None, "total": 0, "category_counts": {}}

        base_params: dict[str, Any] = {
            "dataset_version": resolved_label,
            "synthetic": execution.adapter.synthetic,
            "allowed_internal": allowed_internal,
            "q": q.strip() if q else None,
            "category": category.strip() if category else None,
            "verification": verification.strip() if verification else None,
        }
        cat_rows = (
            db.execute(
                text("""
                    SELECT p.stage::text AS category, count(*)::int AS cnt
                    FROM mobius.process p
                    JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
                    WHERE d.label = :dataset_version
                      AND d.is_synthetic = :synthetic
                      AND (:allowed_internal OR NOT d.research_reference_only)
                      AND (:allowed_internal OR d.is_synthetic
                           OR mobius.public_dataset_allowed(d.id))
                      AND (CAST(:q AS text) IS NULL
                           OR p.code ILIKE '%' || :q || '%'
                           OR p.name ILIKE '%' || :q || '%')
                      AND (CAST(:verification AS text) IS NULL
                           OR p.verification::text = :verification)
                    GROUP BY p.stage
                    ORDER BY p.stage::text
                """),
                base_params,
            )
            .mappings()
            .all()
        )
        category_counts = {str(r["category"]): int(r["cnt"]) for r in cat_rows}
        total = int(
            db.execute(
                text("""
                    SELECT count(*) FROM mobius.process p
                    JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
                    WHERE d.label = :dataset_version
                      AND d.is_synthetic = :synthetic
                      AND (:allowed_internal OR NOT d.research_reference_only)
                      AND (:allowed_internal OR d.is_synthetic
                           OR mobius.public_dataset_allowed(d.id))
                      AND (CAST(:q AS text) IS NULL
                           OR p.code ILIKE '%' || :q || '%'
                           OR p.name ILIKE '%' || :q || '%')
                      AND (CAST(:category AS text) IS NULL OR p.stage::text = :category)
                      AND (CAST(:verification AS text) IS NULL
                           OR p.verification::text = :verification)
                """),
                base_params,
            ).scalar_one()
        )
        rows = (
            db.execute(
                text(f"""
                    SELECT p.id, p.code, p.name, p.stage::text AS stage,
                           p.stage::text AS category, d.label AS dataset_version,
                           p.verification::text AS verification, p.gwp_set,
                           p.boundary::text AS boundary,
                           d.status::text AS dataset_status,
                           d.is_synthetic,
                           (
                               SELECT count(DISTINCT es.source_id)::int
                               FROM mobius.exchange e
                               JOIN mobius.exchange_source es ON es.exchange_id = e.id
                               JOIN mobius.source s ON s.id = es.source_id
                               JOIN mobius.licence l ON l.id = s.licence_id
                               WHERE e.process_id = p.id
                                 AND (d.is_synthetic
                                      OR l.may_redistribute_values IS TRUE
                                      OR (:allowed_internal AND l.may_store_values IS TRUE
                                          AND l.may_transform_values IS TRUE))
                           ) AS source_count,
                           (
                               SELECT count(*)::int
                               FROM mobius.exchange e
                               WHERE e.process_id = p.id
                                 AND p.verification = 'verified'
                                 AND NOT EXISTS (
                                     SELECT 1 FROM mobius.exchange_source es
                                     JOIN mobius.source s ON s.id = es.source_id
                                     JOIN mobius.licence l ON l.id = s.licence_id
                                     WHERE es.exchange_id = e.id
                                       AND NOT (d.is_synthetic
                                                OR l.may_redistribute_values IS TRUE
                                                OR (:allowed_internal AND l.may_store_values IS TRUE
                                                    AND l.may_transform_values IS TRUE))
                                 )
                           ) AS verified_observation_count,
                           (
                               SELECT count(*)::int
                               FROM mobius.exchange e
                               WHERE e.process_id = p.id
                                 AND p.verification <> 'verified'
                                 AND NOT EXISTS (
                                     SELECT 1 FROM mobius.exchange_source es
                                     JOIN mobius.source s ON s.id = es.source_id
                                     JOIN mobius.licence l ON l.id = s.licence_id
                                     WHERE es.exchange_id = e.id
                                       AND NOT (d.is_synthetic
                                                OR l.may_redistribute_values IS TRUE
                                                OR (:allowed_internal AND l.may_store_values IS TRUE
                                                    AND l.may_transform_values IS TRUE))
                                 )
                           ) AS unverified_observation_count,
                           EXISTS (
                               SELECT 1 FROM mobius.exchange e
                               JOIN mobius.exchange_source es ON es.exchange_id = e.id
                               JOIN mobius.source s ON s.id = es.source_id
                               JOIN mobius.licence l ON l.id = s.licence_id
                               WHERE e.process_id = p.id
                                 AND l.may_redistribute_values IS DISTINCT FROM TRUE
                           ) AS has_nonredistributable_source
                    FROM mobius.process p
                    JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
                    WHERE d.label = :dataset_version
                      AND d.is_synthetic = :synthetic
                      AND (:allowed_internal OR NOT d.research_reference_only)
                      AND (:allowed_internal OR d.is_synthetic
                           OR mobius.public_dataset_allowed(d.id))
                      AND (CAST(:q AS text) IS NULL
                           OR p.code ILIKE '%' || :q || '%'
                           OR p.name ILIKE '%' || :q || '%')
                      AND (CAST(:category AS text) IS NULL OR p.stage::text = :category)
                      AND (CAST(:verification AS text) IS NULL
                           OR p.verification::text = :verification)
                    ORDER BY {order_sql}
                    LIMIT :limit_val OFFSET :offset_val
                """),
                {**base_params, "limit_val": limit_val + 1, "offset_val": offset_val},
            )
            .mappings()
            .all()
        )
        has_more = len(rows) > limit_val
        page_rows = rows[:limit_val]
        items: list[dict[str, Any]] = []
        for r in page_rows:
            has_restricted = bool(r["has_nonredistributable_source"])
            if r["is_synthetic"] or (r["dataset_status"] == "published" and not has_restricted):
                dstatus = "public"
            elif allowed_internal:
                dstatus = "internal_educational"
            else:
                dstatus = "withheld"
            items.append(
                {
                    "id": str(r["id"]),
                    "code": r["code"],
                    "name": r["name"],
                    "category": r["category"],
                    "stage": r["stage"],
                    "dataset_version": r["dataset_version"],
                    "verified_observation_count": int(r["verified_observation_count"]),
                    "unverified_observation_count": int(r["unverified_observation_count"]),
                    "source_count": int(r["source_count"]),
                    "disclosure_status": dstatus,
                    "verification": r["verification"],
                    "gwp_set": r["gwp_set"],
                    "boundary": r["boundary"],
                }
            )
        next_cursor = _encode_cursor(offset_val + limit_val) if has_more else None
        return {
            "items": items,
            "next_cursor": next_cursor,
            "total": total,
            "category_counts": category_counts,
        }


@router.get("/observations", response_model=CatalogObservationPage)
def observations(
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    dataset_version: str | None = None,
    process_id: UUID | None = None,
    verification: str | None = None,
    q: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    if getattr(execution, "allow_internal_educational_use", False):
        _set_no_store(response)
    limit_val = max(1, min(limit, 200))
    offset_val = _decode_cursor(cursor)

    with database() as db:
        resolved_label = _resolve_target_dataset(
            db,
            dataset_version,
            synthetic=execution.adapter.synthetic,
            allowed_internal=allowed_internal,
            auth_denied=auth_denied,
            has_rows_table="mobius.process",
        )
        if resolved_label is None:
            return {"items": [], "next_cursor": None, "total": 0}

        q_clean = q.strip() if q else None
        base_params: dict[str, Any] = {
            "dataset_version": resolved_label,
            "synthetic": execution.adapter.synthetic,
            "allowed_internal": allowed_internal,
            "process_id": process_id,
            "verification": verification.strip() if verification else None,
            "q": q_clean,
        }
        # Note: `q` searches non-restricted code/flow labels, never restricted locators or values.
        where_sql = """
            d.label = :dataset_version
            AND d.is_synthetic = :synthetic
            AND (:allowed_internal OR NOT d.research_reference_only)
            AND (:allowed_internal OR d.is_synthetic OR mobius.public_dataset_allowed(d.id))
            AND (CAST(:process_id AS uuid) IS NULL OR p.id = :process_id)
            AND (CAST(:verification AS text) IS NULL OR p.verification::text = :verification)
            AND (CAST(:q AS text) IS NULL
                 OR p.code ILIKE '%' || :q || '%'
                 OR e.flow_code ILIKE '%' || :q || '%')
        """
        total = int(
            db.execute(
                text(f"""
                    SELECT count(*) FROM mobius.exchange e
                    JOIN mobius.process p ON p.id = e.process_id
                    JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
                    WHERE {where_sql}
                """),
                base_params,
            ).scalar_one()
        )
        rows = (
            db.execute(
                text(f"""
                    SELECT e.id, e.process_id, p.code AS process_code,
                           e.flow_code AS code, e.direction::text AS direction,
                           u.symbol AS unit, e.amount, e.is_cutoff,
                           p.source_type::text AS source_type,
                           p.verification::text AS verification,
                           p.origin::text AS origin,
                           p.transformation::text AS transformation,
                           p.estimation_basis::text AS estimation_basis,
                           p.publication_status::text AS publication_status,
                           d.label AS dataset_version, d.is_synthetic,
                           es.source_id, es.locator,
                           s.citation_key, s.title, s.publisher, s.edition, s.url,
                           l.code AS licence_code,
                           NOT EXISTS (
                               SELECT 1 FROM mobius.exchange_source xs
                               JOIN mobius.source src ON src.id = xs.source_id
                               JOIN mobius.licence lic ON lic.id = src.licence_id
                               WHERE xs.exchange_id = e.id
                                 AND lic.may_redistribute_values IS DISTINCT FROM TRUE
                           ) AS may_redistribute_values,
                           NOT EXISTS (
                               SELECT 1 FROM mobius.exchange_source xs
                               JOIN mobius.source src ON src.id = xs.source_id
                               JOIN mobius.licence lic ON lic.id = src.licence_id
                               WHERE xs.exchange_id = e.id
                                 AND NOT (lic.may_redistribute_values IS TRUE
                                          OR (lic.may_store_values IS TRUE
                                              AND lic.may_transform_values IS TRUE))
                           ) AS may_disclose_internally
                    FROM mobius.exchange e
                    JOIN mobius.process p ON p.id = e.process_id
                    JOIN mobius.unit u ON u.id = e.unit_id
                    JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
                    LEFT JOIN LATERAL (
                        SELECT exs.source_id, exs.locator
                        FROM mobius.exchange_source exs
                        WHERE exs.exchange_id = e.id
                        ORDER BY CASE exs.role WHEN 'primary' THEN 0 ELSE 1 END, exs.source_id
                        LIMIT 1
                    ) es ON TRUE
                    LEFT JOIN mobius.source s ON s.id = es.source_id
                    LEFT JOIN mobius.licence l ON l.id = s.licence_id
                    WHERE {where_sql}
                    ORDER BY p.code ASC, e.id ASC
                    LIMIT :limit_val OFFSET :offset_val
                """),
                {**base_params, "limit_val": limit_val + 1, "offset_val": offset_val},
            )
            .mappings()
            .all()
        )
        has_more = len(rows) > limit_val
        items: list[dict[str, Any]] = []
        for r in rows[:limit_val]:
            has_src = r["source_id"] is not None
            may_redistribute = bool(r["is_synthetic"]) or bool(r["may_redistribute_values"])
            is_permitted = may_redistribute or (
                allowed_internal and bool(r["may_disclose_internally"])
            )
            withheld_reason = (
                None if is_permitted else "Source licence restricts disclosure for this session"
            )
            source_obj = None
            if has_src:
                source_obj = (
                    {
                        "id": str(r["source_id"]),
                        "citation_key": r["citation_key"],
                        "title": "",
                        "publisher": "",
                        "edition": "",
                        "locator": "",
                        "licence_code": r["licence_code"],
                        "url": "",
                    }
                    if withheld_reason is not None
                    else {
                        "id": str(r["source_id"]),
                        "citation_key": r["citation_key"],
                        "title": r["title"],
                        "publisher": r["publisher"],
                        "edition": r["edition"],
                        "locator": r["locator"] or "",
                        "licence_code": r["licence_code"],
                        "url": r["url"],
                    }
                )
            items.append(
                {
                    "id": str(r["id"]),
                    "process_id": str(r["process_id"]),
                    "process_code": r["process_code"],
                    "code": r["code"],
                    "label": f"{r['process_code']} · {r['code']} ({r['direction']})",
                    "unit": r["unit"],
                    "value": float(r["amount"]) if withheld_reason is None else None,
                    "withheld": withheld_reason,
                    "may_redistribute_values": may_redistribute,
                    "quality": {
                        "source_type": r["source_type"],
                        "verification": r["verification"],
                        "origin": r["origin"],
                        "transformation": r["transformation"],
                        "estimation_basis": r["estimation_basis"],
                        "publication_status": r["publication_status"],
                    },
                    "source": source_obj,
                    "derivation_status": "cutoff" if r["is_cutoff"] else r["transformation"],
                    "dataset_version": r["dataset_version"],
                }
            )
        next_cursor = _encode_cursor(offset_val + limit_val) if has_more else None
        return {
            "items": items,
            "next_cursor": next_cursor,
            "total": total,
        }


@router.get("/sources/{source_id}")
def source_detail(
    source_id: UUID,
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> dict[str, Any]:
    allowed_internal, _ = enforce_internal_auth_state(request, execution)
    if getattr(execution, "allow_internal_educational_use", False):
        _set_no_store(response)
    with database() as db:
        row = (
            db.execute(
                text("""
                    SELECT s.id, s.citation_key, s.title, s.publisher, s.edition, s.url,
                           s.published_on, l.code AS licence_code,
                           l.may_store_values, l.may_transform_values, l.may_redistribute_values,
                           l.may_redistribute_documents
                    FROM mobius.source s
                    JOIN mobius.licence l ON l.id = s.licence_id
                    WHERE s.id = :id
                      AND (
                          (:internal AND l.may_store_values AND l.may_transform_values)
                          OR mobius.public_source_allowed(s.id)
                      )
                """),
                {"id": source_id, "internal": allowed_internal},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise MobiusError("NOT_AVAILABLE", "Source does not exist", 404)

        docs = (
            (
                db.execute(
                    text("""
                    SELECT sd.sha256, sd.preserved_on, 'primary' AS kind
                    FROM mobius.source_document sd
                    WHERE sd.source_id = :id
                    UNION ALL
                    SELECT sd.sha256, l.created_at AS preserved_on,
                           l.association_kind AS kind
                    FROM mobius.source_document_link l
                    JOIN mobius.source_document sd ON sd.id = l.source_document_id
                    JOIN mobius.source owner_source ON owner_source.id = sd.source_id
                    JOIN mobius.licence owner_licence ON owner_licence.id = owner_source.licence_id
                    WHERE l.source_id = :id AND l.association_kind <> 'primary_owned'
                      AND (
                          (:internal AND owner_licence.may_store_values
                           AND owner_licence.may_transform_values)
                          OR (owner_licence.may_redistribute_documents
                              AND mobius.public_source_allowed(sd.source_id))
                      )
                    ORDER BY preserved_on DESC NULLS LAST, sha256
                """),
                    {"id": source_id, "internal": allowed_internal},
                )
                .mappings()
                .all()
            )
            if allowed_internal or row["may_redistribute_documents"]
            else []
        )
        doc_sha = str(docs[0]["sha256"]) if docs else None
        history = [
            {
                "version": r["kind"],
                "date": r["preserved_on"].isoformat() if r["preserved_on"] else None,
                "note": f"SHA-256 {r['sha256'][:12]}...",
            }
            for r in docs
        ]
        return {
            "id": str(row["id"]),
            "citation_key": row["citation_key"],
            "title": row["title"],
            "publisher": row["publisher"],
            "edition": row["edition"],
            "url": row["url"],
            "document_available": bool(doc_sha),
            "document_sha256": doc_sha,
            "licence_code": row["licence_code"],
            "may_store_values": bool(row["may_store_values"]),
            "may_transform_values": bool(row["may_transform_values"]),
            "may_redistribute_values": bool(row["may_redistribute_values"]),
            "history": history,
        }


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
                        SELECT d.is_synthetic, mobius.public_dataset_allowed(d.id) AS public_allowed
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
                and not (ds_row["is_synthetic"] and execution.adapter.synthetic)
                and not ds_row["public_allowed"]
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
            allow_synthetic=execution.adapter.synthetic,
        )


@router.get("/runs/{run_id}")
def run_status(
    run_id: UUID,
    request: Request,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    with execution.db() as db:
        return _run_status(
            db,
            run_id,
            allow_internal_educational_use=allowed_internal,
            internal_auth_denied=auth_denied,
            allow_synthetic=execution.adapter.synthetic,
        )


def _run_status(
    db: Connection,
    run_id: UUID,
    *,
    allow_internal_educational_use: bool = False,
    internal_auth_denied: bool = False,
    allow_synthetic: bool = False,
) -> dict[str, Any]:
    row = (
        db.execute(
            text("""
                SELECT r.id, r.variant_id, r.dataset_version_id, r.status, r.snapshot_hash,
                       d.label AS dataset_version, r.engine, r.created_at, r.finished_at,
                       r.snapshot->>'disclosure_scope' AS run_disclosure_scope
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
        run_disclosure_scope=row["run_disclosure_scope"],
        allow_synthetic=allow_synthetic,
    )
    payload = dict(row)
    payload.pop("dataset_version_id", None)
    payload.pop("run_disclosure_scope", None)
    payload["error"] = (
        run_failure(db, run_id, allow_internal=allow_internal_educational_use or allow_synthetic)
        if row["status"] == "failed"
        else None
    )
    return {**payload, "mode": "live"}


@router.get("/runs/{run_id}/snapshot")
def run_snapshot(
    run_id: UUID,
    request: Request,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    with execution.db() as db:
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
            allow_synthetic=execution.adapter.synthetic,
            run_disclosure_scope=(
                row["snapshot"].get("disclosure_scope")
                if isinstance(row["snapshot"], dict)
                else None
            ),
        )
        return {
            "run_id": run_id,
            "snapshot_hash": row["snapshot_hash"],
            "snapshot": row["snapshot"],
        }
