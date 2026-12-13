"""Read-only discovery and licence-checked export of pinned historical runs."""

import base64
import json
import re
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import ValidationError
from sqlalchemy import Connection, text

from app.errors import MobiusError
from app.execution import (
    ExecutionService,
    compute_inventory_completeness,
    enforce_internal_auth_state,
    get_execution,
    has_unresolved_composition,
    require_run_disclosure,
    result_method_metadata,
)
from app.provenance.snapshot import snapshot_hash
from app.routers.catalog import _require_internal_auth_if_draft, database, verified_run_snapshot
from app.schemas import GraphProcess, HistoricalRun, HistoricalRunGraph, HistoricalRunPage

router = APIRouter(tags=["history"])


def _encode_cursor(row: HistoricalRun) -> str:
    payload = json.dumps([row.created_at.isoformat(), str(row.id)])
    return base64.urlsafe_b64encode(payload.encode()).decode()


def _decode_cursor(cursor: str | None) -> tuple[datetime | None, UUID | None]:
    if cursor is None:
        return None, None
    try:
        if len(cursor) > 160:
            raise ValueError("Oversized cursor")
        payload = json.loads(base64.b64decode(cursor, altchars=b"-_", validate=True))
        if not isinstance(payload, list) or len(payload) != 2:
            raise ValueError("Invalid cursor payload")
        date, run_id = payload
        timestamp = datetime.fromisoformat(date)
        if timestamp.tzinfo is None:
            raise ValueError("Missing cursor time zone")
        return timestamp, UUID(run_id)
    except (ValueError, TypeError, AttributeError) as exc:
        raise MobiusError("VALIDATION_ERROR", "Invalid history cursor", 422) from exc


@router.get("/runs", response_model=HistoricalRunPage)
def historical_runs(
    request: Request,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    dataset_version: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: str | None = None,
) -> HistoricalRunPage:
    """List successful runs. Restricted discovery requires a named dataset and research access."""
    allowed_internal, _ = enforce_internal_auth_state(request, execution)
    timestamp, run_id = _decode_cursor(cursor)
    scoped_internal = allowed_internal and dataset_version is not None
    items: list[HistoricalRun] = []
    allowed: dict[tuple[UUID, UUID, str | None], bool] = {}
    with database(execution) as db:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        _require_internal_auth_if_draft(db, dataset_version, allowed_internal)
        rows = db.execute(
            text("""
                SELECT r.id, r.variant_id, r.dataset_version_id, r.status, r.engine,
                       r.snapshot_hash, r.created_at, r.finished_at, d.label AS dataset_version,
                       r.snapshot->>'disclosure_scope' AS scope
                FROM mobius.calc_run r
                JOIN mobius.dataset_version d ON d.id = r.dataset_version_id
                WHERE r.status = 'succeeded'
                  AND (CAST(:label AS text) IS NULL OR d.label = :label)
                  AND (CAST(:created AS timestamptz) IS NULL
                       OR (r.created_at, r.id) < (:created, :id))
                  AND CASE
                        WHEN :synthetic AND d.is_synthetic THEN TRUE
                        WHEN :internal AND NOT d.is_synthetic THEN NOT d.research_reference_only
                        ELSE NOT d.is_synthetic AND r.snapshot->>'disclosure_scope' = 'public'
                             AND mobius.public_run_allowed(d.id, r.variant_id)
                      END
                ORDER BY r.created_at DESC, r.id DESC
            """),
            {
                "label": dataset_version,
                "created": timestamp,
                "id": run_id,
                "internal": scoped_internal,
                "synthetic": execution.adapter.synthetic and dataset_version is not None,
            },
            execution_options={"yield_per": 100},
        )
        with rows:
            for row in rows.mappings():
                if scoped_internal:
                    key = (row["dataset_version_id"], row["variant_id"], row["scope"])
                    if key not in allowed:
                        try:
                            require_run_disclosure(
                                db,
                                key[0],
                                key[1],
                                allow_internal_educational_use=True,
                                run_disclosure_scope=key[2],
                                allow_synthetic=execution.adapter.synthetic,
                            )
                        except MobiusError as exc:
                            if exc.code not in {"SOURCE_REQUIRED", "NOT_AVAILABLE"}:
                                raise
                            allowed[key] = False
                        else:
                            allowed[key] = True
                    if not allowed[key]:
                        continue
                items.append(HistoricalRun.model_validate(dict(row)))
                if len(items) > limit:
                    break
    return HistoricalRunPage(
        items=items[:limit],
        next_cursor=_encode_cursor(items[limit - 1]) if len(items) > limit else None,
    )


def _require_graph_export(
    db: Connection, graph: dict[str, Any], processes: list[GraphProcess]
) -> None:
    """Full graph downloads require both pinned and current redistribution rights."""
    provenance = graph.get("closure_provenance")
    permissions = provenance.get("source_permissions") if isinstance(provenance, dict) else None
    if not isinstance(permissions, dict) or not permissions:
        raise MobiusError("GRAPH_UNAVAILABLE", "No pinned graph rights are available", 409)
    pinned_source_ids = {str(source.id) for p in processes for source in p.exchange_sources}
    if pinned_source_ids != set(permissions):
        raise MobiusError("GRAPH_UNAVAILABLE", "Pinned graph source coverage is incomplete", 409)
    if any(
        not isinstance(rights, dict)
        or any(rights.get(key) is not True for key in ("store", "transform", "redistribute"))
        for rights in permissions.values()
    ):
        raise MobiusError("GRAPH_EXPORT_WITHHELD", "Graph sources restrict redistribution", 409)
    current = db.execute(
        text("""
            SELECT count(*) FROM mobius.source s
            JOIN mobius.licence l ON l.id = s.licence_id
            WHERE s.id = ANY(CAST(:ids AS uuid[])) AND l.may_store_values
              AND l.may_transform_values AND l.may_redistribute_values
        """),
        {"ids": sorted(pinned_source_ids)},
    ).scalar_one()
    if current != len(permissions):
        raise MobiusError("GRAPH_EXPORT_WITHHELD", "Graph sources restrict redistribution", 409)


@router.get("/runs/{run_id}/graph", response_model=HistoricalRunGraph)
def historical_graph(
    run_id: UUID,
    request: Request,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    dataset_version: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
) -> HistoricalRunGraph:
    """Export the immutable provider topology of a successful, disclosable run."""
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    with database(execution) as db:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        row = verified_run_snapshot(
            db,
            run_id,
            allow_internal_educational_use=allowed_internal,
            internal_auth_denied=auth_denied,
            allow_synthetic=execution.adapter.synthetic,
        )
        snapshot = row["snapshot"]
        if dataset_version is not None and dataset_version != row["dataset_version"]:
            raise MobiusError("VERSION_MISMATCH", "Run belongs to a different dataset", 409)
        graph = snapshot.get("product_system")
        scenario = snapshot.get("scenario")
        variant = snapshot.get("variant")
        boundary = snapshot.get("boundary")
        digest = snapshot.get("model_content_sha256")
        if (
            row["status"] != "succeeded"
            or not isinstance(graph, dict)
            or not graph.get("processes")
            or not isinstance(digest, str)
            or not re.fullmatch(r"[a-f0-9]{64}", digest)
            or graph.get("model_content_sha256") != digest
            or not isinstance(scenario, dict)
            or not isinstance(variant, dict)
            or variant.get("functional_unit") not in ("vehicle_km", "passenger_km", "tonne_km")
            or not isinstance(boundary, str)
        ):
            raise MobiusError("GRAPH_UNAVAILABLE", "Run has no complete pinned graph record", 409)
        try:
            processes = [GraphProcess.model_validate(p) for p in graph["processes"]]
        except (TypeError, ValidationError) as exc:
            raise MobiusError(
                "GRAPH_UNAVAILABLE", "Pinned graph schema is unsupported", 409
            ) from exc
        codes = {p.code for p in processes}
        root = graph.get("root")
        if (
            not isinstance(root, str)
            or root not in codes
            or len(codes) != len(processes)
            or any(
                not link.cutoff and link.provider not in codes
                for p in processes
                for link in p.inputs
            )
        ):
            raise MobiusError("GRAPH_UNAVAILABLE", "Pinned graph topology is incomplete", 409)
        _require_graph_export(db, graph, processes)
        public_graph = [p.model_dump(mode="json") for p in processes]
        return HistoricalRunGraph(
            run_id=run_id,
            variant_id=row["variant_id"],
            dataset_version=row["dataset_version"],
            snapshot_hash=row["snapshot_hash"],
            model_content_sha256=digest,
            graph_content_sha256=snapshot_hash({"root": root, "processes": public_graph}),
            root_process=root,
            boundary=boundary,
            functional_unit=variant["functional_unit"],
            historical_archive=has_unresolved_composition(db, row["variant_id"]),
            characterisation=result_method_metadata(snapshot)["characterisation"],
            inventory_completeness=compute_inventory_completeness(snapshot),
            use_boundary=(
                "graph"
                if any(p.stage == "use" for p in processes)
                else "foreground_scenario"
                if snapshot.get("fuel_boundary_contract")
                else "unavailable"
            ),
            scenario_assumption_codes=sorted(
                code for code in scenario.get("user_assumptions") or [] if isinstance(code, str)
            ),
            processes=processes,
        )
