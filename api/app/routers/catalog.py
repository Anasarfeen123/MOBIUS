"""Read-only, database-backed Track 3 catalogue and coverage API."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.errors import MobiusError
from app.execution import ExecutionService, get_execution, resolve_snapshot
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


@router.get("/dataset-versions")
def dataset_versions(
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> list[dict[str, Any]]:
    with database() as db:
        rows = db.execute(
            text("""SELECT id, label, status, created_at, published_at
                    FROM mobius.dataset_version
                    WHERE is_synthetic = :synthetic
                    ORDER BY created_at DESC"""),
            {"synthetic": execution.adapter.synthetic},
        ).mappings()
        return [dict(row) for row in rows]


@router.get("/variants")
def variants(
    execution: Annotated[ExecutionService, Depends(get_execution)],
    subcategory: str | None = None,
    powertrain: str | None = None,
) -> list[dict[str, Any]]:
    with database() as db:
        rows = db.execute(
            text("""
                SELECT v.id, v.subcategory_code, v.powertrain_code, v.sub_type,
                       v.make, v.model, v.variant, v.model_year, v.kerb_weight_kg,
                       s.functional_unit, d.label AS dataset_version
                FROM mobius.vehicle_variant v
                JOIN mobius.subcategory s ON s.code = v.subcategory_code
                JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
                WHERE (CAST(:subcategory AS text) IS NULL OR v.subcategory_code = :subcategory)
                  AND (CAST(:powertrain AS text) IS NULL OR v.powertrain_code = :powertrain)
                  AND d.is_synthetic = :synthetic
                ORDER BY v.model, v.variant
            """),
            {
                "subcategory": subcategory,
                "powertrain": powertrain,
                "synthetic": execution.adapter.synthetic,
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
    execution: Annotated[ExecutionService, Depends(get_execution)],
    dataset_version: str | None = None,
) -> list[dict[str, Any]]:
    with database() as db:
        rows = db.execute(
            text("""
                SELECT p.code, p.description AS label, p.unit_symbol AS unit,
                       p.base_value AS base, p.low_value AS low, p.high_value AS high,
                       p.source_id, p.locator, p.assumption_note, p.publication_status,
                       p.reference_period, p.verification,
                       d.label AS dataset_version, s.citation_key, s.title,
                       s.publisher, s.edition, l.code AS licence_code,
                       l.may_redistribute_values
                FROM mobius.parameter p
                JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
                LEFT JOIN mobius.source s ON s.id = p.source_id
                LEFT JOIN mobius.licence l ON l.id = s.licence_id
                WHERE d.label = COALESCE(CAST(:dataset_version AS text),
                    (SELECT label FROM mobius.dataset_version
                     WHERE is_synthetic = :synthetic
                     ORDER BY created_at DESC, id DESC LIMIT 1))
                  AND d.is_synthetic = :synthetic
                ORDER BY p.code, d.created_at DESC
            """),
            {"dataset_version": dataset_version, "synthetic": execution.adapter.synthetic},
        ).mappings()
        result = []
        seen: set[str] = set()
        for row in rows:
            if row["source_id"] and not row["may_redistribute_values"]:
                # A restricted row must not disclose its value, range or slider step.
                # Other, independently licensed parameters remain available.
                continue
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
                raise MobiusError("SOURCE_REQUIRED", str(exc), 409) from exc
            code = normalized["code"]
            if code in seen:
                raise MobiusError("SOURCE_REQUIRED", "Ambiguous parameter aliases", 409)
            seen.add(code)
            source = None
            if row["source_id"]:
                source = {
                    "id": row["source_id"],
                    "citation_key": row["citation_key"],
                    "title": row["title"],
                    "publisher": row["publisher"],
                    "edition": row["edition"],
                    "locator": row["locator"] or "",
                    "licence_code": row["licence_code"],
                }
            result.append(
                {
                    "code": code,
                    "label": row["label"],
                    "unit": normalized["unit_symbol"],
                    "base": normalized["base_value"],
                    "low": normalized["low_value"],
                    "high": normalized["high_value"],
                    "step": slider_step(normalized["low_value"], normalized["high_value"]),
                    "applies_to": [],
                    "status": "sourced" if source else "assumption",
                    "why": row["assumption_note"] or row["label"],
                    "source": source,
                    "quality": None,
                    "note": (
                        f"Dataset {row['dataset_version']}; source code {row['code']}; "
                        f"period {row['reference_period'] or 'unknown'}; "
                        f"verification {row['verification']}"
                    ),
                }
            )
        if "grid_ef" not in seen:
            grid = (
                db.execute(
                    text("""
                    SELECT e.amount, u.symbol AS mass_unit, ru.symbol AS energy_unit,
                           d.label AS dataset_version, es.locator, s.id AS source_id,
                           s.citation_key, s.title, s.publisher, s.edition,
                           l.code AS licence_code, l.may_redistribute_values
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
                      AND d.label = COALESCE(CAST(:version AS text),
                          (SELECT label FROM mobius.dataset_version
                           WHERE is_synthetic = :synthetic
                           ORDER BY created_at DESC, id DESC LIMIT 1))
                """),
                    {"synthetic": execution.adapter.synthetic, "version": dataset_version},
                )
                .mappings()
                .all()
            )
            if len(grid) > 1:
                raise MobiusError("SOURCE_REQUIRED", "Ambiguous grid factor", 409)
            if grid:
                item = grid[0]
                if (item["mass_unit"], item["energy_unit"]) != ("kg", "kWh"):
                    raise MobiusError("SOURCE_REQUIRED", "Unsupported grid factor unit", 409)
                if not item["may_redistribute_values"]:
                    return result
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
                        },
                        "quality": None,
                        "note": (
                            f"Dataset {item['dataset_version']}; process grid-cea-v22-fy2025-26"
                        ),
                    }
                )
        return result


def coverage_for(
    db: Connection, variant_id: UUID, execution: ExecutionService | None = None
) -> dict[str, Any]:
    variant = (
        db.execute(
            text("""
            SELECT v.id, v.subcategory_code, v.powertrain_code, v.kerb_weight_kg,
                   v.dataset_version_id, d.status, d.is_synthetic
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
    gaps = []
    if variant["status"] != "published" and not (
        execution is not None and execution.adapter.synthetic and variant["is_synthetic"]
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
    required = db.execute(
        text("""
            SELECT required_parameters FROM mobius.category_profile
            WHERE subcategory_code = :subcategory AND powertrain_code = :powertrain
        """),
        {"subcategory": variant["subcategory_code"], "powertrain": variant["powertrain_code"]},
    ).scalar_one_or_none()
    if required is None:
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
        parameter_rows = (
            db.execute(
                text("""
                SELECT p.code, p.source_id, l.may_redistribute_values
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
        available = {item["code"] for item in parameter_rows}
        restricted = {
            item["code"]
            for item in parameter_rows
            if item["source_id"] and item["may_redistribute_values"] is not True
        }
        for code in sorted(set(required) & restricted):
            gaps.append(
                {
                    "code": code,
                    "label": code,
                    "stage": "parameter",
                    "reason": "Required parameter has no permission for numerical display",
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
        missing_spec_sources = db.execute(
            text(
                "SELECT count(*) FROM mobius.vehicle_specification "
                "WHERE variant_id = :id AND "
                "(source_id IS NULL OR locator IS NULL OR quality->>'verification' <> 'verified')"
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
    execution: Annotated[ExecutionService, Depends(get_execution)],
    scenario: str | None = None,
) -> dict[str, Any]:
    with database() as db:
        report = coverage_for(db, variant_id, execution)
        if scenario is not None:
            try:
                parsed = Scenario.model_validate_json(scenario)
                resolve_snapshot(db, variant_id, parsed, execution.adapter)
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
    body: RunCreate, execution: Annotated[ExecutionService, Depends(get_execution)]
) -> dict[str, Any]:
    with execution.engine.begin() as db:
        version_id, snapshot = resolve_snapshot(
            db, body.variant_id, body.scenario, execution.adapter
        )
        run_id, _ = enqueue(db, version_id, body.variant_id, snapshot, execution.adapter.kind)
    with execution.db() as db:
        return _run_status(db, run_id)


@router.get("/runs/{run_id}")
def run_status(run_id: UUID) -> dict[str, Any]:
    with database() as db:
        return _run_status(db, run_id)


def _run_status(db: Connection, run_id: UUID) -> dict[str, Any]:
    row = (
        db.execute(
            text("""
                SELECT r.id, r.variant_id, r.status, r.snapshot_hash, d.label AS dataset_version,
                       r.engine, r.created_at, r.finished_at, r.error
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
    return {**dict(row), "mode": "live"}


@router.get("/runs/{run_id}/snapshot")
def run_snapshot(run_id: UUID) -> dict[str, Any]:
    with database() as db:
        row = (
            db.execute(
                text("SELECT snapshot, snapshot_hash FROM mobius.calc_run WHERE id = :id"),
                {"id": run_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise MobiusError("NOT_AVAILABLE", "Run does not exist", 404)
        return {
            "run_id": run_id,
            "snapshot_hash": row["snapshot_hash"],
            "snapshot": row["snapshot"],
        }
