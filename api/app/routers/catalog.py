"""Read-only, database-backed Track 3 catalogue and coverage API."""

import base64
import hmac
import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, FiniteFloat
from sqlalchemy import Connection, text
from sqlalchemy.engine import RowMapping
from sqlalchemy.exc import SQLAlchemyError

from app.canonical_release import (
    is_canonical_release_enabled,
    list_canonical_categories,
    resolve_canonical_release,
    resolve_category_dataset_label,
)
from app.config import get_settings
from app.dataset_audit import build_canonical_audit_report
from app.errors import MobiusError
from app.execution import (
    ARCHIVED_COMPOSITION_REASON,
    INTERNAL_SESSION_COOKIE,
    ExecutionService,
    active_characterisation_sets,
    classify_effective_spec_disposition,
    enforce_internal_auth_state,
    evaluate_pinned_variants,
    fetch_variant_specifications,
    get_execution,
    has_unresolved_composition,
    internal_access_authorized,
    internal_session_cookie_value,
    require_run_disclosure,
    resolve_snapshot,
    run_failure,
)
from app.parameter_resolution import (
    canonical_parameter,
    normalize_required_parameters,
    resolve_scoped_parameters,
    should_use_scoped_resolution,
    slider_step,
)
from app.provenance.snapshot import snapshot_hash
from app.run_store import enqueue
from app.schemas import CatalogObservationPage, Run, RunCreate, Scenario
from app.validation_modes import VALID_MODES, ValidationMode

router = APIRouter(tags=["catalogue"])


@contextmanager
def database(execution: ExecutionService) -> Iterator[Connection]:
    try:
        with execution.db() as connection:
            yield connection
    except SQLAlchemyError as exc:
        raise MobiusError("DATABASE_UNAVAILABLE", "Database query failed", 503) from exc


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
        if len(cursor) > 96:
            raise ValueError("oversized cursor")
        payload = json.loads(base64.b64decode(cursor, altchars=b"-_", validate=True))
        offset = payload["offset"]
        if type(offset) is not int or not 0 <= offset <= 2**63 - 1:
            raise ValueError("invalid offset")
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
        if not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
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


class DatasetInventoryStatus(BaseModel):
    # NOT_ASSESSED: no vehicle or no pinned product system, so there is no inventory to judge.
    status: Literal["PARTIAL", "RESEARCH_PROXY", "COMPLETE", "NOT_ASSESSED"]
    cutoff_flows: int
    breakeven_suitable: bool
    comparison_suitable: bool
    executable_vehicle_count: int = 0
    vehicle_count: int = 0
    catalogue_available: bool = False
    product_systems_available: bool = False
    reasons: list[str] = Field(default_factory=list)


def dataset_inventory_status(
    *,
    variant_count: int,
    pinned_count: int,
    cutoff_count: int,
    status: str,
    is_synthetic: bool,
) -> dict[str, Any]:
    """Lifecycle inventory completeness only: not catalogue presence, evidence or eligibility.

    A version with no vehicles or no pinned product system has no inventory to call complete.
    """
    reasons: list[str] = []
    if variant_count <= 0 or pinned_count <= 0:
        label = "NOT_ASSESSED"
        if variant_count <= 0 and pinned_count <= 0:
            reasons.append("Dataset has no vehicles or pinned product systems")
        else:
            reasons.append("Dataset has vehicles in catalogue without pinned product systems")
    elif cutoff_count > 0:
        label = "PARTIAL"
        reasons.append(f"Dataset contains {cutoff_count} unresolved cut-off flows")
    elif status != "published" or is_synthetic:
        label = "RESEARCH_PROXY"
        reasons.append(
            "Synthetic fixture dataset"
            if is_synthetic
            else f"Dataset status is {status} (not published)"
        )
    else:
        label = "COMPLETE"
    suitable = label in {"COMPLETE", "RESEARCH_PROXY"} and cutoff_count == 0
    return {
        "status": label,
        "cutoff_flows": cutoff_count,
        "breakeven_suitable": suitable,
        "comparison_suitable": suitable,
        "executable_vehicle_count": pinned_count,
        "vehicle_count": variant_count,
        "catalogue_available": variant_count > 0,
        "product_systems_available": pinned_count > 0,
        "reasons": reasons,
    }


class DatasetVersionSummary(BaseModel):
    id: UUID
    label: str
    status: Literal["draft", "published", "retired"]
    created_at: datetime
    published_at: datetime | None
    is_synthetic: bool
    research_reference_only: bool
    variant_count: int
    pinned_count: int
    cutoff_count: int
    parent_label: str | None
    public_disclosure_allowed: bool
    production_eligible: bool
    research_eligible: bool
    inventory_completeness: DatasetInventoryStatus


@router.get("/dataset-versions", response_model=list[DatasetVersionSummary])
def dataset_versions(
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> list[dict[str, Any]]:
    allowed_internal, _ = enforce_internal_auth_state(request, execution)
    if getattr(execution, "allow_internal_educational_use", False):
        _set_no_store(response)
    with database(execution) as db:
        rows = db.execute(
            text("""SELECT d.id, d.label, d.status, d.created_at, d.published_at,
                           d.is_synthetic, d.research_reference_only,
                           d.variant_count, d.pinned_count, d.cutoff_count,
                           pub.id IS NOT NULL AS public_disclosure_allowed,
                           CASE WHEN :allow_lineage OR pub_parent.id IS NOT NULL
                                THEN parent.label END AS parent_label
                    FROM mobius.v_dataset_inventory d
                    LEFT JOIN mobius.v_public_dataset_catalogue pub ON pub.id = d.id
                    LEFT JOIN mobius.dataset_version parent
                        ON parent.label = d.parent_label AND parent.is_synthetic = d.is_synthetic
                    LEFT JOIN mobius.v_public_dataset_catalogue pub_parent
                        ON pub_parent.id = parent.id
                    WHERE d.is_synthetic = :synthetic
                    AND (:allowed_internal OR pub.id IS NOT NULL)
                    ORDER BY d.created_at DESC, d.id DESC"""),
            {
                "synthetic": execution.adapter.synthetic,
                "allowed_internal": allowed_internal or execution.adapter.synthetic,
                "allow_lineage": allowed_internal,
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
                first_valid_draft_per_dataset=True,
            )
            if not execution.adapter.synthetic and (approved_sets or research_sets)
            else {"valid_published_datasets": set(), "valid_internal_datasets": set()}
        )
        valid_pub_ids = eval_summary["valid_published_datasets"]
        valid_int_ids = eval_summary["valid_internal_datasets"]
        out = []
        for row in rows:
            item = dict(row)
            pinned_n = int(item.get("pinned_count") or 0)
            has_pins = pinned_n > 0
            item["production_eligible"] = (
                item["status"] == "published"
                and not item["research_reference_only"]
                and has_pins
                and bool(approved_sets)
                and item["id"] in valid_pub_ids
            )
            item["research_eligible"] = bool(
                allowed_internal
                and item["status"] == "draft"
                and not item["research_reference_only"]
                and has_pins
                and item["id"] in valid_int_ids
            )
            item["inventory_completeness"] = dataset_inventory_status(
                variant_count=int(item.get("variant_count") or 0),
                pinned_count=int(item.get("pinned_count") or 0),
                cutoff_count=int(item.get("cutoff_count") or 0),
                status=str(item["status"]),
                is_synthetic=bool(item["is_synthetic"]),
            )
            out.append(item)
        return out


class RecordCounts(BaseModel):
    added: int
    removed: int
    changed: int
    unchanged: int


class DatasetDifference(BaseModel):
    dataset_version: str
    base_dataset_version: str
    processes: RecordCounts
    parameters: RecordCounts


@router.get("/dataset-versions/{version_id}/differences", response_model=DatasetDifference)
def dataset_differences(
    version_id: UUID,
    request: Request,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    base_id: UUID | None = None,
) -> dict[str, Any]:
    allowed_internal, _ = enforce_internal_auth_state(request, execution)
    with database(execution) as db:
        records = (
            db.execute(
                text("""
                WITH pair AS MATERIALIZED (
                    SELECT current.id, current.label, base.id AS base_id, base.label AS base_label
                    FROM mobius.dataset_version current
                    JOIN mobius.dataset_version base
                        ON base.id = coalesce(CAST(:base_id AS uuid), current.parent_id)
                       AND base.is_synthetic = current.is_synthetic
                    WHERE current.id = :version_id AND current.is_synthetic = :synthetic
                      AND (:internal OR current.is_synthetic OR (
                          mobius.public_dataset_allowed(current.id)
                          AND mobius.public_dataset_allowed(base.id)
                      ))
                ), records AS MATERIALIZED (
                    SELECT 'processes' AS kind, p.dataset_version_id, p.code,
                           to_jsonb(p) - ARRAY['id', 'dataset_version_id', 'created_at'] AS content
                    FROM pair JOIN mobius.process p
                        ON p.dataset_version_id IN (pair.id, pair.base_id)
                    UNION ALL
                    SELECT 'parameters', p.dataset_version_id, p.code,
                           to_jsonb(p) - ARRAY['id', 'dataset_version_id', 'created_at', 'unit_id']
                    FROM pair JOIN mobius.parameter p
                        ON p.dataset_version_id IN (pair.id, pair.base_id)
                ), changes AS (
                    SELECT coalesce(new.kind, old.kind) AS kind,
                           count(*) FILTER (WHERE old.code IS NULL) AS added,
                           count(*) FILTER (WHERE new.code IS NULL) AS removed,
                           count(*) FILTER (WHERE old.code IS NOT NULL AND new.code IS NOT NULL
                               AND new.content IS DISTINCT FROM old.content) AS changed,
                           count(*) FILTER (WHERE new.content = old.content) AS unchanged
                    FROM (SELECT r.* FROM records r JOIN pair ON r.dataset_version_id = pair.id) new
                    FULL JOIN (
                        SELECT r.* FROM records r JOIN pair ON r.dataset_version_id = pair.base_id
                    ) old USING (kind, code)
                    GROUP BY coalesce(new.kind, old.kind)
                )
                SELECT pair.label, pair.base_label, kind.name,
                       coalesce(changes.added, 0) AS added, coalesce(changes.removed, 0) AS removed,
                       coalesce(changes.changed, 0) AS changed,
                       coalesce(changes.unchanged, 0) AS unchanged
                FROM pair CROSS JOIN (VALUES ('processes'), ('parameters')) AS kind(name)
                LEFT JOIN changes ON changes.kind = kind.name
            """),
                {
                    "version_id": version_id,
                    "base_id": base_id,
                    "synthetic": execution.adapter.synthetic,
                    "internal": allowed_internal,
                },
            )
            .mappings()
            .all()
        )
    if not records:
        raise MobiusError("NOT_AVAILABLE", "Dataset comparison does not exist", 404)
    return {
        "dataset_version": records[0]["label"],
        "base_dataset_version": records[0]["base_label"],
        **{
            row["name"]: {key: row[key] for key in ("added", "removed", "changed", "unchanged")}
            for row in records
        },
    }


@router.get("/variants")
def variants(
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    subcategory: str | None = None,
    category: str | None = None,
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
        "model": "v.model, v.variant, v.dataset_created_at DESC",
        "variant": "v.variant, v.model, v.dataset_created_at DESC",
        "powertrain": "v.powertrain_code, v.model, v.variant",
        "model_year": "v.model_year DESC NULLS LAST, v.model, v.variant",
    }[sort]
    limit_val = max(1, min(limit, 500)) if limit is not None else None
    offset_val = max(0, offset)
    with database(execution) as db:
        resolved_dv = (
            dataset_version
            if all_versions
            else resolve_category_dataset_label(
                db,
                category=category,
                dataset_version=dataset_version,
            )
        )
        _require_internal_auth_if_draft(db, resolved_dv, allowed_internal)
        rows = db.execute(
            text(f"""
                SELECT v.id, v.dataset_version_id, v.subcategory_code, v.powertrain_code,
                       v.sub_type, v.make, v.model, v.variant, v.model_year,
                       CASE WHEN v.is_synthetic
                            OR (v.vehicle_source_id IS NOT NULL
                                AND v.may_redistribute_values IS TRUE)
                            OR (:allowed_internal AND v.vehicle_source_id IS NOT NULL
                                AND v.may_store_values IS TRUE AND v.may_transform_values IS TRUE)
                            THEN v.kerb_weight_kg ELSE NULL END AS kerb_weight_kg,
                       v.functional_unit, v.dataset_version, v.dataset_status,
                       v.has_specifications, v.has_product_system,
                       coalesce(v.engine::text = :engine_kind
                                AND v.engine_version = :engine_version
                                AND v.model_is_synthetic = :synthetic, false)
                           AS has_compatible_product_system,
                       EXISTS (
                           SELECT FROM mobius.vehicle_composition c
                           LEFT JOIN mobius.process p ON p.id = c.material_process_id
                           WHERE c.variant_id = v.id
                             AND p.dataset_version_id IS DISTINCT FROM v.dataset_version_id
                       ) AS unresolved_composition,
                       v.composition_row_count AS comp_count,
                       coalesce(v.composition_kg, 0.0) AS comp_mass
                FROM mobius.v_vehicle_catalogue v
                LEFT JOIN mobius.subcategory sub ON sub.code = v.subcategory_code
                WHERE (CAST(:subcategory AS text) IS NULL OR v.subcategory_code = :subcategory)
                  AND (CAST(:category AS text) IS NULL OR sub.segment_code = :category)
                  AND (CAST(:powertrain AS text) IS NULL OR v.powertrain_code = :powertrain)
                  AND (CAST(:q AS text) IS NULL
                       OR v.model ILIKE '%' || :q || '%'
                       OR v.variant ILIKE '%' || :q || '%'
                       OR coalesce(v.make, '') ILIKE '%' || :q || '%')
                  AND v.is_synthetic = :synthetic
                  AND (:allowed_internal OR NOT v.research_reference_only)
                  AND (:allowed_internal OR v.is_synthetic
                       OR mobius.public_dataset_allowed(v.dataset_version_id))
                  AND (:all_versions
                       OR v.dataset_version = CAST(:dataset_version AS text)
                       OR (CAST(:dataset_version AS text) IS NULL
                           AND ((v.dataset_status = 'published' AND NOT v.research_reference_only)
                                OR v.is_synthetic)))
                ORDER BY {order_sql}, v.id
                LIMIT :limit_val OFFSET :offset_val
            """),
            {
                "subcategory": subcategory,
                "category": category,
                "powertrain": powertrain,
                "q": q.strip() if q else None,
                "synthetic": execution.adapter.synthetic,
                "engine_kind": execution.adapter.kind,
                "engine_version": execution.adapter.version,
                "dataset_version": resolved_dv,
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
            unresolved_composition = bool(item.pop("unresolved_composition"))
            has_compat_ps = bool(item["has_compatible_product_system"])
            if unresolved_composition:
                item["has_compatible_product_system"] = False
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
            if unresolved_composition:
                reasons.append(ARCHIVED_COMPOSITION_REASON)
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
    with database(execution) as db:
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

    with database(execution) as db:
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
                           d.is_synthetic,
                           (
                               SELECT mobius.public_dataset_allowed(version.id)
                               FROM mobius.dataset_version version
                               WHERE version.label = :dataset_version
                           ) AS dataset_public_allowed,
                           (
                               SELECT count(DISTINCT es.source_id)::int
                               FROM mobius.exchange e
                               JOIN mobius.exchange_source es ON es.exchange_id = e.id
                               JOIN mobius.source s ON s.id = es.source_id
                               JOIN mobius.licence l ON l.id = s.licence_id
                               WHERE e.process_id = p.id AND es.role <> 'rejected_alternative'
                                 AND (d.is_synthetic OR (l.may_store_values
                                      AND (l.may_redistribute_values
                                           OR (:allowed_internal AND l.may_transform_values))))
                           ) AS source_count,
                           (
                               SELECT count(*)::int
                               FROM mobius.exchange e
                               WHERE e.process_id = p.id AND NOT e.is_reference
                                 AND p.verification = 'verified'
                                 AND NOT EXISTS (
                                     SELECT 1 FROM mobius.exchange_source es
                                     LEFT JOIN mobius.source s ON s.id = es.source_id
                                     LEFT JOIN mobius.licence l ON l.id = s.licence_id
                                     WHERE es.exchange_id = e.id AND (d.is_synthetic
                                         OR (l.may_store_values AND (l.may_redistribute_values
                                             OR (:allowed_internal AND l.may_transform_values)))
                                     ) IS NOT TRUE
                                 )
                           ) AS verified_observation_count,
                           (
                               SELECT count(*)::int
                               FROM mobius.exchange e
                               WHERE e.process_id = p.id AND NOT e.is_reference
                                 AND p.verification <> 'verified'
                                 AND NOT EXISTS (
                                     SELECT 1 FROM mobius.exchange_source es
                                     LEFT JOIN mobius.source s ON s.id = es.source_id
                                     LEFT JOIN mobius.licence l ON l.id = s.licence_id
                                     WHERE es.exchange_id = e.id AND (d.is_synthetic
                                         OR (l.may_store_values AND (l.may_redistribute_values
                                             OR (:allowed_internal AND l.may_transform_values)))
                                     ) IS NOT TRUE
                                 )
                           ) AS unverified_observation_count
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
            if r["is_synthetic"] or r["dataset_public_allowed"]:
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

    with database(execution) as db:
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
                           u.symbol AS unit, e.amount, e.is_cutoff, e.is_reference,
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
                               LEFT JOIN mobius.source src ON src.id = xs.source_id
                               LEFT JOIN mobius.licence lic ON lic.id = src.licence_id
                               WHERE xs.exchange_id = e.id
                                 AND (lic.may_store_values IS DISTINCT FROM TRUE
                                      OR lic.may_redistribute_values IS DISTINCT FROM TRUE)
                           ) AS may_redistribute_values,
                           NOT EXISTS (
                               SELECT 1 FROM mobius.exchange_source xs
                               LEFT JOIN mobius.source src ON src.id = xs.source_id
                               LEFT JOIN mobius.licence lic ON lic.id = src.licence_id
                               WHERE xs.exchange_id = e.id
                                 AND (lic.may_store_values IS DISTINCT FROM TRUE
                                      OR lic.may_transform_values IS DISTINCT FROM TRUE)
                           ) AS may_disclose_internally
                    FROM mobius.exchange e
                    JOIN mobius.process p ON p.id = e.process_id
                    JOIN mobius.unit u ON u.id = e.unit_id
                    JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
                    LEFT JOIN LATERAL (
                        SELECT exs.source_id, exs.locator
                        FROM mobius.exchange_source exs
                        WHERE exs.exchange_id = e.id AND exs.role <> 'rejected_alternative'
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
            has_src = r["source_id"] is not None and r["citation_key"] is not None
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
                    "is_reference": r["is_reference"],
                    "observation_kind": (
                        "reference_flow" if r["is_reference"] else "inventory_observation"
                    ),
                    "citation_status": (
                        "withheld" if withheld_reason else "available" if has_src else "missing"
                    ),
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
    with database(execution) as db:
        row = (
            db.execute(
                text("""
                    -- Demo citations remain available when every linked dataset is synthetic.
                    WITH demo_source_versions AS (
                        SELECT p.dataset_version_id FROM mobius.parameter p
                        WHERE :synthetic AND p.source_id = :id
                        UNION
                        SELECT v.dataset_version_id FROM mobius.vehicle_variant v
                        WHERE :synthetic AND v.source_id = :id
                        UNION
                        SELECT v.dataset_version_id FROM mobius.vehicle_specification spec
                        JOIN mobius.vehicle_variant v ON v.id = spec.variant_id
                        WHERE :synthetic AND spec.source_id = :id
                        UNION
                        SELECT v.dataset_version_id FROM mobius.vehicle_composition c
                        JOIN mobius.vehicle_variant v ON v.id = c.variant_id
                        WHERE :synthetic AND c.source_id = :id
                        UNION
                        SELECT p.dataset_version_id FROM mobius.exchange_source es
                        JOIN mobius.exchange e ON e.id = es.exchange_id
                        JOIN mobius.process p ON p.id = e.process_id
                        WHERE :synthetic AND es.source_id = :id
                    )
                    SELECT s.id, s.citation_key, s.title, s.publisher, s.edition, s.url,
                           s.published_on, l.code AS licence_code,
                           l.attribution AS licence_attribution,
                           l.may_store_values, l.may_transform_values, l.may_redistribute_values,
                           l.may_redistribute_documents
                    FROM mobius.source s
                    JOIN mobius.licence l ON l.id = s.licence_id
                    WHERE s.id = :id
                      AND (
                          (:internal AND l.may_store_values AND l.may_transform_values)
                          OR mobius.public_source_allowed(s.id)
                          OR (
                              :synthetic AND l.may_store_values AND l.may_transform_values
                              AND l.may_redistribute_values AND (
                                  SELECT bool_and(d.is_synthetic)
                                  FROM demo_source_versions v
                                  JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
                              ) IS TRUE
                          )
                      )
                """),
                {
                    "id": source_id,
                    "internal": allowed_internal,
                    "synthetic": execution.adapter.synthetic,
                },
            )
            .mappings()
            .first()
        )
        if row is None:
            raise MobiusError("NOT_AVAILABLE", "Source does not exist", 404)

        docs: Sequence[RowMapping] = ()
        if allowed_internal or row["may_redistribute_documents"]:
            docs = (
                db.execute(
                    text("""
                        SELECT sha256, preserved_on, kind
                        FROM mobius.v_source_document_provenance
                        WHERE source_id = :id
                          AND (public_document_allowed OR (:internal AND research_document_allowed))
                        ORDER BY preserved_on DESC NULLS LAST, sha256
                    """),
                    {"id": source_id, "internal": allowed_internal},
                )
                .mappings()
                .all()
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
            "published_on": row["published_on"],
            "url": row["url"],
            "may_redistribute_documents": bool(row["may_redistribute_documents"]),
            "document_available": bool(doc_sha),
            "document_sha256": doc_sha,
            "licence_code": row["licence_code"],
            "licence_attribution": row["licence_attribution"],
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
                   v.make, v.model, v.variant,
                   v.dataset_version_id, d.label AS dataset_version,
                   d.status, d.is_synthetic, d.research_reference_only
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
    if has_unresolved_composition(db, variant_id):
        gaps.append(
            {
                "code": "composition_relationship",
                "label": "Archived material link",
                "stage": "materials",
                "reason": ARCHIVED_COMPOSITION_REASON,
                "assumable": False,
            }
        )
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
        required = normalize_required_parameters(
            profile["required_parameters"],
            variant["powertrain_code"],
            synthetic=bool(variant["is_synthetic"]),
        )
        parameter_rows = (
            db.execute(
                text("""
                SELECT p.code, p.unit_symbol, p.base_value, p.low_value, p.high_value,
                       p.source_id, p.locator,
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
        if should_use_scoped_resolution(
            parameter_rows,
            canonical_enabled=is_canonical_release_enabled(),
            synthetic=bool(variant["is_synthetic"]),
        ):
            pre_specs = fetch_variant_specifications(
                db, variant_id=variant_id, dataset_status=str(variant["status"])
            )
            try:
                indexed_scoped, _, _ = resolve_scoped_parameters(
                    raw_parameters=parameter_rows,
                    vehicle_identity=(
                        str(variant["make"]),
                        str(variant["model"]),
                        str(variant["variant"]),
                    ),
                    variant_specs=pre_specs,
                    powertrain_code=str(variant["powertrain_code"]),
                    subcategory_code=str(variant["subcategory_code"]),
                    validation_mode=(
                        "HACKATHON" if allow_internal_educational_use else "PUBLICATION"
                    ),
                    allow_internal_educational_use=bool(allow_internal_educational_use),
                    user_assumptions=(),
                    hydrogen_pathway=None,
                )
                normalized_rows = list(indexed_scoped.values())
            except ValueError:
                normalized_rows = []
        if not normalized_rows:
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
                "SELECT composition_row_count AS count, composition_kg AS mass "
                "FROM mobius.v_composition_balance WHERE variant_id = :id"
            ),
            {"id": variant_id},
        )
        .mappings()
        .first()
    )
    if composition is None or composition["count"] == 0:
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
            text("""SELECT engine, engine_version, synthetic, boundary, characterisation,
                           model_content_sha256 FROM mobius.vehicle_product_system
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
    specs = fetch_variant_specifications(
        db, variant_id=variant_id, dataset_status=str(variant["status"])
    )
    if not specs:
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
    specifications = []
    for spec in sorted(specs, key=lambda item: item["code"]):
        visible = bool(
            (variant["is_synthetic"] and execution is not None and execution.adapter.synthetic)
            or (
                spec["may_redistribute_values"] is True
                and spec["may_store_values"] is True
                and spec["may_transform_values"] is True
            )
        )
        eff_disposition, ver_passed, disp_reason = classify_effective_spec_disposition(
            spec,
            visible=visible,
            is_synthetic=bool(variant["is_synthetic"]),
            internal_draft_ok=internal_draft_ok,
        )
        specifications.append(
            {
                "code": spec["code"],
                "value": spec["value"] if visible else None,
                "unit": spec["unit_symbol"] if visible else None,
                "evidence_class": spec["evidence_class"] if visible else None,
                "evidence_grade": spec["evidence_grade"] if visible else None,
                "effective_disposition": eff_disposition,
                "verification_passed": ver_passed,
                "disposition_reason": disp_reason,
                "evidence_disposition": specification_disposition(
                    spec,
                    internal_draft_ok=internal_draft_ok,
                    synthetic=bool(variant["is_synthetic"]),
                ),
                "source_id": spec["source_id"] if visible else None,
                "locator": spec["locator"] if visible else None,
                "withheld": not visible,
            }
        )
    return {
        "variant_id": variant_id,
        "dataset_version": variant["dataset_version"],
        "complete": not gaps,
        "gaps": gaps,
        "specifications": specifications,
        "product_system": dict(model) if model is not None else None,
    }


class CompositionLine(BaseModel):
    id: UUID
    component: str
    material_id: UUID
    material_code: str
    material_name: str
    mass_kg: float | None
    mass_low_kg: float | None
    mass_high_kg: float | None
    basis: str
    origin: str
    source_id: UUID | None
    locator: str | None
    withheld: bool


class CompositionPage(BaseModel):
    variant_id: UUID
    dataset_version: str
    kerb_weight_kg: float | None
    composition_kg: float | None
    relative_error: float | None
    within_tolerance: bool | None
    unresolved_material_cutoff: bool | None
    unresolved_material_kg: float | None
    items: list[CompositionLine]
    total: int
    next_cursor: UUID | None


@router.get("/variants/{variant_id}/composition", response_model=CompositionPage)
def variant_composition(
    variant_id: UUID,
    request: Request,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: UUID | None = None,
) -> dict[str, Any]:
    allowed_internal, _ = enforce_internal_auth_state(request, execution)
    params = {
        "variant": variant_id,
        "synthetic": execution.adapter.synthetic,
        "internal": allowed_internal,
        "cursor": cursor,
        "limit": limit + 1,
    }
    with database(execution) as db:
        # One statement keeps the summary and page on the same licence/row snapshot.
        record = (
            db.execute(
                text("""
                WITH vehicle AS MATERIALIZED (
                    SELECT v.id, v.dataset_version_id, d.label,
                           CASE WHEN d.is_synthetic OR (
                               l.may_store_values AND l.may_redistribute_values
                           ) THEN v.kerb_weight_kg END AS kerb,
                           (d.is_synthetic OR l.may_transform_values IS TRUE) AS kerb_transform,
                           ps.model_ref
                    FROM mobius.vehicle_variant v
                    JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
                    LEFT JOIN mobius.source s ON s.id = v.source_id
                    LEFT JOIN mobius.licence l ON l.id = s.licence_id
                    LEFT JOIN mobius.vehicle_product_system ps
                        ON ps.variant_id = v.id AND ps.engine::text IN ('numpy-fallback', 'hybrid')
                    WHERE v.id = :variant AND d.is_synthetic = :synthetic
                      AND (:internal OR d.is_synthetic OR mobius.public_dataset_allowed(d.id))
                ), lines AS MATERIALIZED (
                    SELECT c.id, c.component, p.id AS material_id, p.code AS material_code,
                           p.name AS material_name, c.basis, c.origin, c.mass_kg,
                           c.mass_low_kg, c.mass_high_kg, c.source_id, c.locator,
                           (:synthetic OR (l.may_store_values AND l.may_redistribute_values)
                               IS TRUE) AS visible,
                           (:synthetic OR (
                               l.may_store_values AND l.may_redistribute_values
                               AND l.may_transform_values
                           ) IS TRUE) AS can_aggregate
                    FROM vehicle v JOIN mobius.vehicle_composition c ON c.variant_id = v.id
                    JOIN mobius.process p ON p.id = c.material_process_id
                    LEFT JOIN mobius.source s ON s.id = c.source_id
                    LEFT JOIN mobius.licence l ON l.id = s.licence_id
                ), page AS (
                    SELECT id, component, material_id, material_code, material_name,
                           basis, origin, NOT visible AS withheld,
                           CASE WHEN visible THEN mass_kg END AS mass_kg,
                           CASE WHEN visible THEN mass_low_kg END AS mass_low_kg,
                           CASE WHEN visible THEN mass_high_kg END AS mass_high_kg,
                           CASE WHEN visible THEN source_id END AS source_id,
                           CASE WHEN visible THEN locator END AS locator
                    FROM lines WHERE CAST(:cursor AS uuid) IS NULL OR id > :cursor
                    ORDER BY id LIMIT :limit
                ), residual AS (
                    SELECT count(*) AS n, CASE WHEN bool_and(
                        u.symbol = 'kg' AND (
                            :synthetic OR EXISTS (
                                SELECT FROM mobius.exchange_source es
                                JOIN mobius.source s ON s.id = es.source_id
                                JOIN mobius.licence l ON l.id = s.licence_id
                                WHERE es.exchange_id = e.id AND es.role = 'primary'
                                  AND l.may_store_values AND l.may_redistribute_values
                                  AND l.may_transform_values
                            ) AND NOT EXISTS (
                                SELECT FROM mobius.exchange_source es
                                JOIN mobius.source s ON s.id = es.source_id
                                JOIN mobius.licence l ON l.id = s.licence_id
                                WHERE es.exchange_id = e.id AND es.role <> 'rejected_alternative'
                                  AND NOT (l.may_store_values AND l.may_redistribute_values
                                           AND l.may_transform_values)
                            )
                        )
                    ) THEN sum(e.amount) END AS mass
                    FROM vehicle v JOIN mobius.process p
                        ON p.dataset_version_id = v.dataset_version_id AND p.code = v.model_ref
                    JOIN mobius.exchange e ON e.process_id = p.id
                    JOIN mobius.unit u ON e.unit_id = u.id
                    WHERE e.is_cutoff AND e.flow_code = 'unresolved-vehicle-material-mass-cutoff'
                )
                SELECT v.label AS dataset_version, v.kerb AS kerb_weight_kg,
                       v.kerb_transform,
                       CASE WHEN bool_and(lines.can_aggregate) THEN sum(lines.mass_kg) END
                           AS composition_kg,
                       count(lines.id) AS total,
                       CASE WHEN EXISTS (
                           SELECT FROM mobius.process p
                           WHERE p.dataset_version_id = v.dataset_version_id
                             AND p.code = v.model_ref
                       ) THEN residual.n > 0 END AS unresolved_material_cutoff,
                       residual.mass AS unresolved_material_kg,
                       (SELECT coalesce(jsonb_agg(to_jsonb(page) ORDER BY page.id), '[]')
                        FROM page) AS items
                FROM vehicle v CROSS JOIN residual LEFT JOIN lines ON true
                GROUP BY v.label, v.kerb, v.kerb_transform, v.dataset_version_id, v.model_ref,
                         residual.n, residual.mass
            """),
                params,
            )
            .mappings()
            .one_or_none()
        )
    if record is None:
        raise MobiusError("NOT_AVAILABLE", "Variant does not exist", 404)
    result = dict(record)
    kerb, mass = result["kerb_weight_kg"], result["composition_kg"]
    kerb_transform = result.pop("kerb_transform")
    error = abs(mass - kerb) / kerb if mass is not None and kerb and kerb_transform else None
    items = result["items"][:limit]
    return {
        **result,
        "variant_id": variant_id,
        "relative_error": error,
        "within_tolerance": error <= 0.03 if error is not None else None,
        "items": items,
        "next_cursor": items[-1]["id"] if len(result["items"]) > limit else None,
    }


class CorrectionSummary(BaseModel):
    id: UUID
    code: str
    found_on: date
    old_dataset_version: str | None
    new_dataset_version: str | None
    has_resolution: bool
    source_comparison: Literal["paired", "not_applicable", "unavailable"]


class CorrectionPage(BaseModel):
    items: list[CorrectionSummary]
    next_cursor: UUID | None


@contextmanager
def correction_database(request: Request, execution: ExecutionService) -> Iterator[Connection]:
    allowed_internal, _ = enforce_internal_auth_state(request, execution)
    if not allowed_internal or execution.adapter.synthetic:
        raise MobiusError("INTERNAL_ACCESS_DENIED", _INTERNAL_ACCESS_MSG, 403)
    with database(execution) as db:
        if not db.execute(
            text("""
            SELECT has_table_privilege(current_user, 'mobius.correction', 'SELECT')
                   AND (mobius.has_research_db_access()
                        OR NOT row_security_active('mobius.correction'))
            """)
        ).scalar_one():
            raise MobiusError("INTERNAL_ACCESS_DENIED", _INTERNAL_ACCESS_MSG, 403)
        yield db


@router.get("/corrections", response_model=CorrectionPage)
def corrections(
    request: Request,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    dataset_version: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: UUID | None = None,
) -> dict[str, Any]:
    with correction_database(request, execution) as db:
        rows = (
            db.execute(
                text("""
                SELECT c.id, c.code, c.found_on, old.label AS old_dataset_version,
                       successor.label AS new_dataset_version,
                       c.resolution IS NOT NULL AS has_resolution,
                       CASE
                           WHEN c.old_dataset_version_id IS NULL OR c.new_dataset_version_id IS NULL
                             OR c.old_dataset_version_id = c.new_dataset_version_id
                             THEN 'not_applicable'
                           WHEN old.id IS NULL OR successor.id IS NULL THEN 'unavailable'
                           ELSE 'paired'
                       END AS source_comparison
                FROM mobius.correction c
                LEFT JOIN mobius.dataset_version old ON old.id = c.old_dataset_version_id
                LEFT JOIN mobius.dataset_version successor
                    ON successor.id = c.new_dataset_version_id
                WHERE (CAST(:cursor AS uuid) IS NULL OR c.id > :cursor)
                  AND (CAST(:version AS text) IS NULL OR :version IN (old.label, successor.label))
                  AND old.is_synthetic IS NOT TRUE AND successor.is_synthetic IS NOT TRUE
                ORDER BY c.id LIMIT :limit
            """),
                {"version": dataset_version, "cursor": cursor, "limit": limit + 1},
            )
            .mappings()
            .all()
        )
    return {
        "items": rows[:limit],
        "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None,
    }


class SourceVersionLicence(BaseModel):
    code: str
    may_store_values: bool
    may_transform_values: bool
    may_redistribute_values: bool


class SourceVersionCitation(BaseModel):
    id: UUID
    citation_key: str
    title: str
    edition: str | None
    locator: str | None


class SourceVersionValue(BaseModel):
    record_id: UUID
    value: float | None
    low: float | None
    high: float | None
    unit: str | None
    verification: str
    citation: SourceVersionCitation | None
    licence: SourceVersionLicence | None
    withheld: bool


class SourceVersionChange(BaseModel):
    kind: Literal["parameter", "exchange"]
    identity: list[str]
    previous: SourceVersionValue
    successor: SourceVersionValue


class SourceVersionChangePage(BaseModel):
    correction_id: UUID
    old_dataset_version: str
    new_dataset_version: str
    items: list[SourceVersionChange]
    next_cursor: str | None


@router.get(
    "/corrections/{correction_id}/source-differences", response_model=SourceVersionChangePage
)
def correction_source_differences(
    correction_id: UUID,
    request: Request,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: str | None = None,
) -> dict[str, Any]:
    with correction_database(request, execution) as db:
        pair = (
            db.execute(
                text("""
                SELECT old.id AS old_id, successor.id AS new_id,
                       old.label AS old_dataset_version, successor.label AS new_dataset_version,
                       (c.old_dataset_version_id IS NULL OR c.new_dataset_version_id IS NULL
                        OR c.old_dataset_version_id = c.new_dataset_version_id) AS not_applicable
                FROM mobius.correction c
                LEFT JOIN mobius.dataset_version old ON old.id = c.old_dataset_version_id
                LEFT JOIN mobius.dataset_version successor
                    ON successor.id = c.new_dataset_version_id
                WHERE c.id = :id AND old.is_synthetic IS NOT TRUE
                  AND successor.is_synthetic IS NOT TRUE
            """),
                {"id": correction_id},
            )
            .mappings()
            .one_or_none()
        )
        if pair is None:
            raise MobiusError("NOT_AVAILABLE", "Correction version pair does not exist", 404)
        if pair["not_applicable"]:
            raise MobiusError(
                "SOURCE_COMPARISON_NOT_APPLICABLE",
                "Correction has no distinct before and after dataset versions",
                404,
            )
        if pair["old_id"] is None or pair["new_id"] is None:
            raise MobiusError("NOT_AVAILABLE", "Correction version pair is unavailable", 404)
        offset = _decode_cursor(cursor)
        items = (
            db.execute(
                text("""
                WITH records AS (
                    SELECT 'parameter' AS kind, ARRAY[p.code] AS identity, p.dataset_version_id,
                           p.id, p.base_value AS value, p.low_value AS low, p.high_value AS high,
                           p.unit_symbol AS unit, p.verification::text AS verification,
                           p.source_id, p.locator, false AS secondary_restriction
                    FROM mobius.parameter p
                    WHERE p.dataset_version_id IN (:old_id, :new_id)
                    UNION ALL
                    SELECT 'exchange', ARRAY[p.code, e.direction::text, e.flow_code,
                           e.is_reference::text, e.is_elementary::text,
                           coalesce(provider.code, '')],
                           p.dataset_version_id, e.id, e.amount, NULL, NULL, u.symbol,
                           p.verification::text, es.source_id, es.locator,
                           EXISTS (
                               SELECT FROM mobius.exchange_source co
                               LEFT JOIN mobius.source cs ON cs.id = co.source_id
                               LEFT JOIN mobius.licence cl ON cl.id = cs.licence_id
                               WHERE co.exchange_id = e.id AND co.role <> 'rejected_alternative'
                                 AND (cl.may_store_values AND cl.may_transform_values
                                      AND cl.may_redistribute_values) IS NOT TRUE
                           )
                    FROM mobius.process p
                    JOIN mobius.exchange e ON e.process_id = p.id
                    JOIN mobius.unit u ON u.id = e.unit_id
                    LEFT JOIN mobius.process provider ON provider.id = e.provider_id
                    LEFT JOIN mobius.exchange_source es
                        ON es.exchange_id = e.id AND es.role = 'primary'
                    WHERE p.dataset_version_id IN (:old_id, :new_id)
                ), identified AS (
                    SELECT records.*, count(*) OVER (
                        PARTITION BY dataset_version_id, kind, identity
                    ) AS matches
                    FROM records
                ), disclosed AS (
                    SELECT r.kind, r.identity, r.dataset_version_id, r.id,
                           jsonb_build_object(
                               'value', CASE WHEN rights.share THEN r.value END,
                               'low', CASE WHEN rights.share THEN r.low END,
                               'high', CASE WHEN rights.share THEN r.high END,
                               'unit', CASE WHEN rights.share THEN r.unit END,
                               'verification', r.verification,
                               'withheld', NOT rights.share,
                               'citation', CASE WHEN rights.share THEN jsonb_build_object(
                                   'id', s.id, 'citation_key', s.citation_key, 'title', s.title,
                                   'edition', s.edition, 'locator', r.locator) END,
                               'licence', jsonb_build_object(
                                   'code', l.code, 'may_store_values', l.may_store_values,
                                   'may_transform_values', l.may_transform_values,
                                   'may_redistribute_values', l.may_redistribute_values)
                           ) AS body
                    FROM identified r JOIN mobius.source s ON s.id = r.source_id
                    JOIN mobius.licence l ON l.id = s.licence_id
                    CROSS JOIN LATERAL (
                        SELECT l.may_redistribute_values AND NOT r.secondary_restriction AS share
                    ) rights
                    WHERE r.matches = 1 AND l.may_store_values AND l.may_transform_values
                )
                SELECT prev.kind, prev.identity,
                       prev.body || jsonb_build_object('record_id', prev.id) AS previous,
                       nxt.body || jsonb_build_object('record_id', nxt.id) AS successor
                FROM disclosed prev JOIN disclosed nxt USING (kind, identity)
                WHERE prev.dataset_version_id = :old_id AND nxt.dataset_version_id = :new_id
                  AND prev.body IS DISTINCT FROM nxt.body
                ORDER BY prev.kind, prev.identity LIMIT :limit OFFSET :offset
            """),
                {
                    "old_id": pair["old_id"],
                    "new_id": pair["new_id"],
                    "limit": limit + 1,
                    "offset": offset,
                },
            )
            .mappings()
            .all()
        )
    return {
        "correction_id": correction_id,
        "old_dataset_version": pair["old_dataset_version"],
        "new_dataset_version": pair["new_dataset_version"],
        "items": items[:limit],
        "next_cursor": _encode_cursor(offset + limit) if len(items) > limit else None,
    }


class CoverageGap(BaseModel):
    code: str
    label: str
    stage: str
    reason: str
    assumable: bool
    unit: str | None = None
    hint: str | None = None
    override_codes: list[str] | None = None


EvidenceDisposition = Literal[
    "verified", "internal_research_permitted", "unverified", "unsourced", "licence_restricted"
]


def specification_disposition(
    spec: Any, *, internal_draft_ok: bool, synthetic: bool
) -> EvidenceDisposition:
    """The effective verdict of the evidence gate, which the raw source grade can't override."""
    if synthetic:
        return "unverified"
    if spec["source_id"] is None or not spec["locator"]:
        return "unsourced"
    if spec["may_store_values"] is not True or spec["may_transform_values"] is not True:
        return "licence_restricted"
    if bool(spec["is_exact_oem_verified"]):
        return "verified"
    if internal_draft_ok and bool(spec["is_internal_permitted"]):
        return "internal_research_permitted"
    return "unverified"


class VehicleSpecification(BaseModel):
    code: str
    value: FiniteFloat | None
    unit: str | None
    evidence_class: str | None
    # Raw grade as recorded at the source. Read evidence_disposition for the gate's verdict.
    evidence_grade: str | None
    evidence_disposition: EvidenceDisposition
    effective_disposition: str = "rejected_unsuitable"
    verification_passed: bool = False
    disposition_reason: str | None = None
    source_id: UUID | None
    locator: str | None
    withheld: bool


class ProductSystemBinding(BaseModel):
    engine: Literal["openlca-ipc", "numpy-fallback", "hybrid"]
    engine_version: str
    synthetic: bool
    boundary: str
    characterisation: str
    model_content_sha256: str | None


class EffectiveParameterRange(BaseModel):
    code: str
    unit: str
    base: FiniteFloat | None
    low: FiniteFloat | None
    high: FiniteFloat | None
    source_id: UUID | None


def effective_override_ranges(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Expose only consumed, sourced, display-permitted controls, never private values."""
    definitions = snapshot.get("parameter_defs", {})
    result = []
    for code in snapshot.get("applicable_parameter_codes", []):
        definition = definitions.get(code)
        if not definition:
            continue
        permissions = definition.get("source_permissions", {})
        if not (
            permissions.get("store")
            and permissions.get("transform")
            and permissions.get("display")
            and definition.get("source_id")
        ):
            continue
        result.append(
            {
                "code": code,
                "unit": definition["unit"],
                "base": definition.get("base"),
                "low": definition.get("low"),
                "high": definition.get("high"),
                "source_id": definition["source_id"],
            }
        )
    return result


class VariantCoverage(BaseModel):
    variant_id: UUID
    dataset_version: str
    complete: bool
    gaps: list[CoverageGap]
    specifications: list[VehicleSpecification]
    product_system: ProductSystemBinding | None
    effective_override_ranges: list[EffectiveParameterRange] | None = None
    applicable_override_codes: list[str] | None = None


@router.get("/variants/{variant_id}/coverage", response_model=VariantCoverage)
def coverage(
    variant_id: UUID,
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    scenario: str | None = None,
    dataset_version: str | None = None,
) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    if getattr(execution, "allow_internal_educational_use", False):
        _set_no_store(response)
    with execution.snapshot_slots, database(execution) as db:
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
        if dataset_version is not None and dataset_version != report["dataset_version"]:
            raise MobiusError("VERSION_MISMATCH", "Variant belongs to a different dataset", 409)
        if scenario is not None:
            try:
                parsed = Scenario.model_validate_json(scenario)
                _, snapshot = resolve_snapshot(
                    db,
                    variant_id,
                    parsed,
                    execution.adapter,
                    allow_internal_educational_use=allowed_internal,
                    allow_research_characterisation=execution.allow_research_characterisation,
                    internal_auth_denied=auth_denied,
                )
                if not snapshot.get("synthetic"):
                    report["effective_override_ranges"] = effective_override_ranges(snapshot)
                    report["applicable_override_codes"] = snapshot["applicable_parameter_codes"]
                # Static catalogue checks describe the unmodified evidence record.
                # Only an explicitly authorized HACKATHON snapshot can establish
                # that scoped fuel inputs and permitted estimates satisfy the
                # effective parameter requirements. Keep all structural gaps.
                if (
                    allowed_internal
                    and snapshot.get("validation_mode") == "HACKATHON"
                    and snapshot.get("disclosure_scope") == "internal_educational"
                    and not snapshot.get("synthetic")
                ):
                    report["gaps"] = [
                        gap
                        for gap in report["gaps"]
                        if gap["stage"] != "parameter"
                        or gap["code"] in {"category_profile", "vehicle_specifications"}
                    ]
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
                gap: dict[str, Any] = {
                    "code": exc.code,
                    "label": "Scenario",
                    "stage": "scenario",
                    "reason": exc.message,
                    "assumable": False,
                }
                if exc.code == "VALIDATION_ERROR" and exc.message in {
                    "Unknown parameter overrides",
                    "Override parameter is not consumed by this production model",
                    "Override outside source range",
                }:
                    codes = exc.details.get("codes") or [exc.details.get("code")]
                    gap["code"] = "INVALID_OVERRIDE"
                    gap["label"] = "Parameter overrides"
                    gap["override_codes"] = sorted(
                        {
                            code
                            for code in codes
                            if isinstance(code, str) and code in parsed.overrides
                        }
                    )
                if exc.code == "SOURCE_REQUIRED" and exc.message.startswith(
                    "Hydrogen WTT pathway evidence is missing"
                ):
                    gap["code"] = "HYDROGEN_PATHWAY_REQUIRED"
                    gap["label"] = "Hydrogen supply pathway"
                    # The same missing WTT factor is explained by this actionable scenario gap.
                    report["gaps"] = [
                        item for item in report["gaps"] if item["code"] != "h2_wtt_kg_co2e_per_kg"
                    ]
                report["gaps"].append(gap)
            report["complete"] = not report["gaps"]
        return report


@router.post("/runs", status_code=202, response_model=Run)
def create_run(
    body: RunCreate,
    request: Request,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    with execution.snapshot_slots, execution.engine.begin() as db:
        version_id, snapshot = resolve_snapshot(
            db,
            body.variant_id,
            body.scenario,
            execution.adapter,
            allow_internal_educational_use=allowed_internal,
            allow_research_characterisation=execution.allow_research_characterisation,
            internal_auth_denied=auth_denied,
        )
        acceptance_batch = get_settings().canonical_acceptance_batch
        if acceptance_batch:
            if (
                not allowed_internal
                or not is_canonical_release_enabled()
                or snapshot.get("validation_mode") != "HACKATHON"
                or snapshot.get("disclosure_scope") != "internal_educational"
            ):
                raise MobiusError(
                    "INTERNAL_ACCESS_DENIED",
                    "This acceptance instance requires an authorized canonical screening run",
                    403,
                )
            release = resolve_canonical_release(db, require_enabled=True)
            if release is None or version_id != release.dataset_version_id:
                raise MobiusError(
                    "CANONICAL_RELEASE_UNAVAILABLE",
                    "The acceptance instance only supports the configured canonical dataset",
                    409,
                )
            snapshot["acceptance_batch"] = acceptance_batch
        run_id, _ = enqueue(db, version_id, body.variant_id, snapshot, execution.adapter.kind)
    with execution.db() as db:
        return _run_status(
            db,
            run_id,
            allow_internal_educational_use=allowed_internal,
            internal_auth_denied=auth_denied,
            allow_synthetic=execution.adapter.synthetic,
        )


@router.get("/runs/{run_id}", response_model=Run)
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
                       r.snapshot,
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
        snapshot=row["snapshot"],
    )
    payload = dict(row)
    payload.pop("dataset_version_id", None)
    payload.pop("run_disclosure_scope", None)
    payload.pop("snapshot", None)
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
        row = verified_run_snapshot(
            db,
            run_id,
            allow_internal_educational_use=allowed_internal,
            internal_auth_denied=auth_denied,
            allow_synthetic=execution.adapter.synthetic,
        )
    return {"run_id": run_id, "snapshot_hash": row["snapshot_hash"], "snapshot": row["snapshot"]}


def verified_run_snapshot(
    db: Connection,
    run_id: UUID,
    *,
    allow_internal_educational_use: bool,
    internal_auth_denied: bool,
    allow_synthetic: bool,
) -> RowMapping:
    row = (
        db.execute(
            text("""
                SELECT r.snapshot, r.snapshot_hash, r.dataset_version_id, r.variant_id, r.status,
                       d.label AS dataset_version
                FROM mobius.calc_run r JOIN mobius.dataset_version d ON d.id = r.dataset_version_id
                WHERE r.id = :id
            """),
            {"id": run_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise MobiusError("NOT_AVAILABLE", "Run does not exist", 404)
    snapshot = row["snapshot"]
    require_run_disclosure(
        db,
        row["dataset_version_id"],
        row["variant_id"],
        allow_internal_educational_use=allow_internal_educational_use,
        internal_auth_denied=internal_auth_denied,
        allow_synthetic=allow_synthetic,
        run_disclosure_scope=snapshot.get("disclosure_scope")
        if isinstance(snapshot, dict)
        else None,
    )
    try:
        valid_hash = isinstance(snapshot, dict) and snapshot_hash(snapshot) == row["snapshot_hash"]
    except ValueError:
        valid_hash = False
    if not valid_hash:
        raise MobiusError("SNAPSHOT_CORRUPT", "Stored snapshot hash does not match", 409)
    return row


@router.get("/canonical-release")
def canonical_release_status(
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> dict[str, Any]:
    """Return active canonical release configuration and 6-category mappings."""
    allowed_internal, _ = enforce_internal_auth_state(request, execution)
    if getattr(execution, "allow_internal_educational_use", False):
        _set_no_store(response)
    enabled = is_canonical_release_enabled()
    with database(execution) as db:
        release = resolve_canonical_release(db, require_enabled=False)
        categories = list_canonical_categories(db, allowed_internal=allowed_internal)
    return {
        "canonical_release_enabled": enabled,
        "active_release": (
            {
                "release_key": release.release_key,
                "label": release.label,
                "release_role": release.release_role,
                "is_active": release.is_active,
                "dataset_version": release.dataset_version_label,
                "categories": {
                    k: {
                        "segment_code": v.segment_code,
                        "segment_name": v.segment_name,
                        "dataset_version": v.dataset_version_label,
                        "dataset_status": v.dataset_status,
                    }
                    for k, v in release.categories.items()
                },
            }
            if release is not None
            else None
        ),
        "categories": categories,
    }


@router.get("/categories")
def canonical_categories(
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> list[dict[str, Any]]:
    """Return all six MOBIUS vehicle categories with variant counts and release mappings."""
    allowed_internal, _ = enforce_internal_auth_state(request, execution)
    if getattr(execution, "allow_internal_educational_use", False):
        _set_no_store(response)
    with database(execution) as db:
        return list_canonical_categories(db, allowed_internal=allowed_internal)


@router.get("/audit/canonical")
def canonical_audit(
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    mode: ValidationMode = "HACKATHON",
    release_key: str | None = None,
) -> dict[str, Any]:
    """Return deduplicated operational/research/publication readiness audit."""
    if mode not in VALID_MODES:
        raise MobiusError("VALIDATION_ERROR", f"Unsupported validation mode {mode!r}", 422)
    allowed_internal, _ = enforce_internal_auth_state(request, execution)
    _set_no_store(response)
    with database(execution) as db:
        return build_canonical_audit_report(
            db,
            mode=mode,
            release_key=release_key,
            allowed_internal=allowed_internal,
        )
