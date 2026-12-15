"""Stored results, immutable reruns, comparison and sensitivity endpoints."""

from collections import OrderedDict
from copy import deepcopy
from inspect import signature
from math import isfinite
from threading import Lock
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import Connection, text

from app.aggregate_research import validate_model
from app.calc.breakeven import Outcome, breakeven, numerical_breakeven
from app.calc.fuel_boundary import grid_trajectory_settings
from app.calc.sensitivity import ParameterRange, tornado
from app.engine_adapter import CalculationError
from app.errors import MobiusError
from app.execution import (
    QUALITY_ATTRIBUTION_VERSION,
    ExecutionService,
    active_characterisation_sets,
    build_scientific_suitability,
    calculate_isolated,
    compute_inventory_completeness,
    enforce_internal_auth_state,
    get_execution,
    merge_inventory_completeness,
    merge_scientific_suitability,
    require_consistent_composition,
    require_run_disclosure,
    result_method_metadata,
    run_failure,
    scenario_limitations_with_codes,
)
from app.production_model import (
    factor_sets_match,
    load_characterisation,
    model_content_hash,
)
from app.provenance.snapshot import snapshot_hash
from app.routers.catalog import _run_status
from app.run_store import enqueue
from app.schemas import Comparison, PairOfRuns, Run, RunResult, Tornado

router = APIRouter(tags=["analysis"])
Execution = Annotated[ExecutionService, Depends(get_execution)]

SYNTHETIC_INPUTS = {
    "BEV": {"grid_ef", "eta_batt", "eta_chg", "lambda_td", "battery_ef"},
    "ICE_PETROL": {"fe_test", "k_rw", "ef_fuel", "ncv", "density"},
}


VEHICLE_SPECIFIC_PARAMETERS = frozenset(
    {"fe_test", "eta_batt", "battery_kwh", "battery_ef", "uf_ev", "kerb_weight_kg"}
)


def _applies(snapshot: dict[str, Any], code: str) -> bool:
    if code == "lifetime_km":
        return True
    if snapshot["synthetic"]:
        return code in SYNTHETIC_INPUTS.get(snapshot["variant"]["powertrain_code"], set())
    return code in snapshot.get("applicable_parameter_codes", snapshot["parameters"])


def _supported_range(
    code: str,
    ev: dict[str, Any],
    ice: dict[str, Any],
    *,
    allow_internal_educational_use: bool = False,
) -> tuple[dict[str, Any] | None, str | None]:
    """Resolve a sourced range for the solver inputs that consume this code."""
    active = [s for s in (ev, ice) if _applies(s, code)]
    if not active:
        return None, "Not used by this calculation"
    if len(active) == 2 and code in VEHICLE_SPECIFIC_PARAMETERS:
        return None, "Vehicle-specific input requires independent perturbation"
    definitions = [s.get("parameter_defs", {}).get(code) for s in active]
    if any(d is None for d in definitions):
        return None, "No sourced range for an applicable vehicle"
    defs = [d for d in definitions if d is not None]
    if any(d.get("low") is None or d.get("high") is None for d in defs):
        return None, "No distinct sourced range"
    try:
        bounds = [(float(d["low"]), float(d["high"])) for d in defs]
    except (TypeError, ValueError):
        return None, "Invalid sourced range"
    if any(not isfinite(lo) or not isfinite(hi) for lo, hi in bounds):
        return None, "Non-finite sourced range"
    if any(lo >= hi for lo, hi in bounds):
        return None, "No distinct sourced range"
    if len(defs) == 2:
        if defs[0]["unit"] != defs[1]["unit"]:
            return None, "Shared parameter units differ"
        if defs[0].get("measurement_basis") != defs[1].get("measurement_basis"):
            return None, "Shared parameter measurement bases differ"
    for snapshot, definition in zip(active, defs, strict=True):
        if not snapshot["synthetic"]:
            if definition.get("source_id") is None:
                return None, "No source linked for an applicable vehicle"
            permissions = definition.get("source_permissions") or {}
            required_perms = (
                ("store", "transform")
                if allow_internal_educational_use
                else ("store", "transform", "display")
            )
            if not all(permissions.get(name) is True for name in required_perms):
                return None, "Source permission unavailable for an applicable vehicle"
    try:
        baselines = [
            float(s["scenario"]["lifetime_km"] if code == "lifetime_km" else s["parameters"][code])
            for s in active
        ]
    except (KeyError, TypeError, ValueError):
        return None, "No valid effective baseline"
    if any(not isfinite(base) for base in baselines):
        return None, "Non-finite effective baseline"
    if len(baselines) == 2 and not abs(baselines[0] - baselines[1]) <= 1e-9 * max(
        1, *map(abs, baselines)
    ):
        return None, "Shared effective baselines differ"
    low, high = max(lo for lo, _ in bounds), min(hi for _, hi in bounds)
    if low >= high:
        return None, "Sourced ranges do not overlap"
    if not low <= baselines[0] <= high:
        return None, "Effective base is outside sourced range"
    return {**defs[0], "low": low, "high": high, "base": baselines[0]}, None


def perturb_snapshots(
    ev: dict[str, Any], ice: dict[str, Any], code: str, value: float
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Apply a single sourced value to each solver input, validating scenario & fuel bounds."""
    if code in VEHICLE_SPECIFIC_PARAMETERS and _applies(ev, code) and _applies(ice, code):
        raise MobiusError("VALIDATION_ERROR", "Vehicle-specific inputs require independent ranges", 422)
    if not isfinite(value):
        raise MobiusError("VALIDATION_ERROR", f"{code} must be finite", 422)
    if code == "lifetime_km" and value <= 0:
        raise MobiusError("VALIDATION_ERROR", "lifetime_km must be positive", 422)
    if code in {"eta_chg", "k_rw"} and not 0 < value <= 1:
        raise MobiusError("VALIDATION_ERROR", f"{code} must be within (0, 1]", 422)
    if code in {"lambda_td", "e20_fe_penalty_e20_tuned"} and not 0 <= value < 1:
        raise MobiusError("VALIDATION_ERROR", f"{code} must be within [0, 1)", 422)
    if (
        code in {"grid_coal_share", "e20_ethanol_share", "cast_al_recycled_share", "uf_ev"}
        and not 0 <= value <= 1
    ):
        raise MobiusError("VALIDATION_ERROR", f"{code} must be within [0, 1]", 422)
    if (
        code
        in {
            "eta_batt",
            "fe_test",
            "ncv",
            "density",
            "ethanol_lhv_mj_per_l",
            "ethanol_density_kg_per_l",
        }
        and value <= 0
    ):
        raise MobiusError("VALIDATION_ERROR", f"{code} must be positive", 422)
    if (
        code
        in {
            "grid_ef",
            "battery_ef",
            "battery_kwh",
            "ef_fuel",
            "gasoline_wtt_g_co2e_per_mj",
            "ethanol_wtt_g_co2e_per_mj",
            "ethanol_iluc_kg_co2e_per_l",
            "coal_mining_ch4_per_mwh",
            "coal_transport_per_mwh",
            "grid_ch4_per_kwh",
            "grid_n2o_per_kwh",
            "h2_wtt_kg_co2e_per_kg",
        }
        and value < 0
    ):
        raise MobiusError("VALIDATION_ERROR", f"{code} cannot be negative", 422)

    modified = []
    applied = False
    for original in (ev, ice):
        clone = deepcopy(original)
        if _applies(original, code):
            if code == "lifetime_km":
                clone["scenario"]["lifetime_km"] = value
            elif code in clone["parameters"]:
                clone["parameters"][code] = value
                overrides = clone["scenario"].setdefault("overrides", {})
                if isinstance(overrides, dict):
                    overrides[code] = value
                fb_contract = clone.get("fuel_boundary_contract")
                if isinstance(fb_contract, dict) and code in {
                    "gasoline_wtt_g_co2e_per_mj",
                    "ethanol_wtt_g_co2e_per_mj",
                    "ethanol_lhv_mj_per_l",
                    "ethanol_iluc_kg_co2e_per_l",
                    "grid_coal_share",
                }:
                    fb_contract[code] = value
                    if code == "ethanol_iluc_kg_co2e_per_l":
                        clone["scenario"]["iluc_kg_co2e_per_l_ethanol"] = value
            else:
                raise MobiusError(
                    "SOURCE_REQUIRED", "Parameter has no engine input", 409, {"code": code}
                )
            applied = True
        modified.append(clone)
    if not applied:
        raise MobiusError("SOURCE_REQUIRED", "Parameter has no engine input", 409, {"code": code})
    return modified[0], modified[1]


def stored_run(db: Connection, run_id: UUID) -> dict[str, Any]:
    row = (
        db.execute(
            text("""
            SELECT r.id, r.variant_id, r.dataset_version_id, r.status, r.snapshot,
                   r.snapshot_hash, r.engine, d.label AS dataset_version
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
    return dict(row)


def stored_result(
    db: Connection,
    run_id: UUID,
    execution: ExecutionService,
    *,
    allow_internal_educational_use: bool = False,
    internal_auth_denied: bool = False,
    allow_historical_engine: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    run = stored_run(db, run_id)
    require_run_disclosure(
        db,
        run["dataset_version_id"],
        run["variant_id"],
        allow_internal_educational_use=allow_internal_educational_use,
        internal_auth_denied=internal_auth_denied,
        run_disclosure_scope=run["snapshot"].get("disclosure_scope"),
        allow_synthetic=execution.adapter.synthetic,
    )
    same_engine = (
        run["engine"] == execution.adapter.kind
        and run["snapshot"].get("versions", {}).get("engine") == execution.adapter.version
    )
    same_data_mode = bool(run["snapshot"].get("synthetic")) == execution.adapter.synthetic
    archival_read = allow_historical_engine and run["status"] == "succeeded"
    if not same_data_mode or not (same_engine or archival_read):
        raise MobiusError("VERSION_MISMATCH", "Run belongs to a different engine mode", 409)
    if run["status"] in ("queued", "running"):
        raise MobiusError(
            "RUN_NOT_READY", "Calculation is not complete", 409, {"status": run["status"]}
        )
    if run["status"] == "failed":
        detail = {
            "cause": run_failure(
                db,
                run_id,
                allow_internal=allow_internal_educational_use or execution.adapter.synthetic,
            )
        }
        raise MobiusError("RUN_FAILED", "Calculation failed", 409, detail)
    row = (
        db.execute(
            text("""
            SELECT id, payload, total_kg_co2e, eol_credit_kg_co2e
            FROM mobius.result WHERE run_id = :id
        """),
            {"id": run_id},
        )
        .mappings()
        .first()
    )
    if row is None or row["payload"] is None:
        raise MobiusError("RESULT_MISSING", "Completed run has no full result", 500)
    if not allow_internal_educational_use and row["payload"].get("disclosure_scope") not in {
        None,
        "public",
    }:
        raise MobiusError("NOT_AVAILABLE", "Run does not exist", 404)
    research_scenario, classification, limitation_codes, limitations = (
        scenario_limitations_with_codes(run["snapshot"])
    )
    completeness = row["payload"].get("inventory_completeness") or compute_inventory_completeness(
        run["snapshot"]
    )
    hybrid_detail = row["payload"].get("hybrid_detail")
    if run["engine"] == "hybrid" and hybrid_detail is None:
        hrow = (
            db.execute(
                text("""
                    SELECT engine_kind::text AS engine_kind, hybrid_engine_version,
                           component_versions, numpy_kg_co2e, openlca_kg_co2e,
                           execution_plan_sha256, export_hashes, characterisation_sha256,
                           characterisation_method, dataset_version_id::text AS dataset_version_id,
                           functional_unit, demand, stage_contributions,
                           unharmonized_exchanges, missing_stages
                    FROM mobius.hybrid_result_detail WHERE result_id = :rid
                """),
                {"rid": row["id"]},
            )
            .mappings()
            .first()
        )
        if hrow is not None:
            hybrid_detail = dict(hrow)
    suitability = row["payload"].get("scientific_suitability") or build_scientific_suitability(
        run["snapshot"],
        completeness=completeness,
        fuel_boundary=row["payload"].get("fuel_boundary"),
        hybrid_detail=hybrid_detail,
    )
    method_metadata = result_method_metadata(run["snapshot"], hybrid_detail)
    method_metadata["versions"] = {
        **(row["payload"].get("versions") or {}),
        **method_metadata["versions"],
    }
    payload = {
        **row["payload"],
        "disclosure_scope": row["payload"].get(
            "disclosure_scope", run["snapshot"].get("disclosure_scope", "public")
        ),
        "research_scenario": row["payload"].get("research_scenario", research_scenario),
        "scenario_classification": row["payload"].get("scenario_classification", classification),
        "limitations": row["payload"].get("limitations", limitations),
        "limitation_codes": row["payload"].get(
            "limitation_codes",
            limitation_codes if "limitations" not in row["payload"] else [],
        ),
        "inventory_completeness": completeness,
        "scientific_suitability": suitability,
        **method_metadata,
        **({"hybrid_detail": hybrid_detail} if hybrid_detail is not None else {}),
    }
    try:
        validated = RunResult.model_validate(payload)
    except ValueError as exc:
        raise MobiusError(
            "RESULT_INVALID", "Stored result failed contract validation", 500
        ) from exc
    if (
        validated.run_id != run_id
        or validated.variant_id != run["variant_id"]
        or validated.snapshot_hash != run["snapshot_hash"]
        or validated.dataset_version != run["dataset_version"]
        or validated.engine != run["engine"]
        or snapshot_hash(run["snapshot"]) != run["snapshot_hash"]
        or not (abs(validated.total_kg_co2e - row["total_kg_co2e"]) <= 1e-6)
        or not (abs(validated.eol_credit_kg_co2e - row["eol_credit_kg_co2e"]) <= 1e-6)
    ):
        raise MobiusError("RESULT_INVALID", "Stored result and run disagree", 500)
    stages = (
        db.execute(
            text("SELECT stage, kg_co2e FROM mobius.result_stage WHERE result_id = :id"),
            {"id": row["id"]},
        )
        .mappings()
        .all()
    )
    stored = {item["stage"]: item["kg_co2e"] for item in stages}
    expected_stages = {stage.stage for stage in validated.stages}
    if (
        set(stored) != expected_stages
        or len(stored) != 7
        or any(not (abs(stored[stage.stage] - stage.kg_co2e) <= 1e-6) for stage in validated.stages)
    ):
        raise MobiusError("RESULT_INVALID", "Stored stages and payload disagree", 500)
    return run, payload


def _apply_restricted_cache_headers(
    response: Response,
    *,
    restricted: bool,
) -> None:
    if restricted:
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
        response.headers["Vary"] = "Cookie, Authorization, X-Mobius-Internal-Token"


@router.get("/runs/{run_id}/results", response_model=RunResult)
def result(
    run_id: UUID, request: Request, response: Response, execution: Execution
) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    with execution.db() as db:
        run, payload = stored_result(
            db,
            run_id,
            execution,
            allow_internal_educational_use=allowed_internal,
            internal_auth_denied=auth_denied,
            allow_historical_engine=True,
        )
        _apply_restricted_cache_headers(
            response,
            restricted=(
                payload.get("disclosure_scope") != "public"
                or bool(run["snapshot"].get("disclosure_scope") != "public")
                or allowed_internal
            ),
        )
        return payload


@router.post("/runs/{run_id}/rerun", status_code=202, response_model=Run)
def rerun(run_id: UUID, request: Request, execution: Execution) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    with execution.engine.begin() as db:
        run = stored_run(db, run_id)
        require_run_disclosure(
            db,
            run["dataset_version_id"],
            run["variant_id"],
            allow_internal_educational_use=allowed_internal,
            internal_auth_denied=auth_denied,
            run_disclosure_scope=run["snapshot"].get("disclosure_scope"),
            allow_synthetic=execution.adapter.synthetic,
        )
        require_consistent_composition(db, run["variant_id"])
        snapshot = run["snapshot"]
        if snapshot_hash(snapshot) != run["snapshot_hash"]:
            raise MobiusError("SNAPSHOT_CORRUPT", "Stored snapshot hash does not match", 409)
        if str(run["dataset_version_id"]) != snapshot.get("dataset_version_id"):
            raise MobiusError("SNAPSHOT_CORRUPT", "Snapshot dataset identity differs", 409)
        if run["dataset_version"] != snapshot.get("dataset_version"):
            raise MobiusError("VERSION_MISMATCH", "Historical dataset label changed", 409)
        if run["engine"] != execution.adapter.kind or (
            snapshot.get("versions", {}).get("engine") != execution.adapter.version
        ):
            raise MobiusError("VERSION_MISMATCH", "Historical engine version unavailable", 409)
        snapshot_qa = snapshot.get("versions", {}).get("quality_attribution")
        if snapshot_qa is not None and snapshot_qa != QUALITY_ATTRIBUTION_VERSION:
            raise MobiusError(
                "VERSION_MISMATCH",
                "Historical quality-attribution semantics incompatible",
                409,
            )
        if snapshot_qa is None:
            orig_qs = db.execute(
                text("SELECT quality_shares FROM mobius.result WHERE run_id = :id"),
                {"id": run_id},
            ).scalar_one_or_none()
            if (
                not isinstance(orig_qs, dict)
                or orig_qs.get("attribution_basis")
                not in {"positive_contributions", "absolute_negative_contributions"}
                or "positive_total_kg_co2e" not in orig_qs
            ):
                raise MobiusError(
                    "VERSION_MISMATCH",
                    "Historical pre-positive-contribution quality attribution semantics "
                    "cannot be reproduced unambiguously; stored result remains intact",
                    409,
                )
        if bool(snapshot.get("synthetic")) != execution.adapter.synthetic:
            raise MobiusError("VERSION_MISMATCH", "Historical engine mode unavailable", 409)
        if aggregate := snapshot.get("aggregate_product_system"):
            if not allowed_internal or not execution.allow_research_characterisation:
                raise MobiusError(
                    "SOURCE_REQUIRED", "ITF reruns require internal research access", 409
                )
            try:
                validate_model(aggregate, snapshot["model_content_sha256"])
            except (KeyError, TypeError, ValueError) as exc:
                raise MobiusError(
                    "SNAPSHOT_CORRUPT", "ITF aggregate model pin differs", 409
                ) from exc
        elif not snapshot.get("synthetic"):
            ps = snapshot.get("product_system")
            fs = snapshot.get("characterisation_set")
            if ps is None or fs is None:
                raise MobiusError("SOURCE_REQUIRED", "Historical snapshot lacks pinned model", 409)
            if (
                not ps.get("model_content_sha256")
                or not snapshot.get("model_content_sha256")
                or not snapshot.get("characterisation_sha256")
                or not snapshot.get("characterisation")
                or not fs.get("method")
                or not fs.get("version")
            ):
                raise MobiusError(
                    "SNAPSHOT_CORRUPT",
                    "Historical snapshot is missing mandatory model or factor integrity fields",
                    409,
                )
            if fs.get("method") != snapshot.get("characterisation"):
                raise MobiusError("SNAPSHOT_CORRUPT", "Historical snapshot method mismatch", 409)
            if ps.get("model_content_sha256") != snapshot.get("model_content_sha256") or (
                model_content_hash(ps) != ps.get("model_content_sha256")
            ):
                raise MobiusError(
                    "SNAPSHOT_CORRUPT", "Historical product system hash mismatch", 409
                )
            if snapshot_hash(fs) != snapshot["characterisation_sha256"]:
                raise MobiusError("SNAPSHOT_CORRUPT", "Historical factor set hash mismatch", 409)
            approved = getattr(execution.adapter, "approved_factor_sets", None)
            if approved is None:
                approved = load_characterisation()
            current = approved.get(fs.get("method"))
            research_sets: dict[str, Any] = {}
            if current is None and (
                allowed_internal and snapshot.get("disclosure_scope") == "internal_educational"
            ):
                research_opt = bool(
                    getattr(execution, "allow_research_characterisation", False)
                    or getattr(execution.adapter, "research_factor_sets", None)
                )
                _, research_sets = active_characterisation_sets(
                    allow_internal_educational_use=True,
                    allow_research_characterisation=research_opt,
                    adapter=execution.adapter,
                )
                current = research_sets.get(fs.get("method"))
            if not factor_sets_match(current, fs):
                raise MobiusError(
                    "VERSION_MISMATCH",
                    "Historical characterisation method or factor set changed",
                    409,
                )
        new_id, digest = enqueue(
            db, run["dataset_version_id"], run["variant_id"], snapshot, run["engine"]
        )
        if digest != run["snapshot_hash"]:
            raise MobiusError("SNAPSHOT_CORRUPT", "Rerun hash changed", 409)
    with execution.db() as db:
        return _run_status(
            db,
            new_id,
            allow_internal_educational_use=allowed_internal,
            internal_auth_denied=auth_denied,
            allow_synthetic=execution.adapter.synthetic,
        )


def _pair(
    db: Connection,
    ids: tuple[UUID, UUID],
    execution: ExecutionService,
    *,
    allow_internal_educational_use: bool = False,
    internal_auth_denied: bool = False,
) -> tuple[tuple[dict[str, Any], dict[str, Any]], tuple[dict[str, Any], dict[str, Any]]]:
    first = stored_result(
        db,
        ids[0],
        execution,
        allow_internal_educational_use=allow_internal_educational_use,
        internal_auth_denied=internal_auth_denied,
    )
    second = stored_result(
        db,
        ids[1],
        execution,
        allow_internal_educational_use=allow_internal_educational_use,
        internal_auth_denied=internal_auth_denied,
    )
    a_pt = first[0]["snapshot"]["variant"]["powertrain_code"]
    b_pt = second[0]["snapshot"]["variant"]["powertrain_code"]
    if a_pt == "BEV" and b_pt != "BEV":
        ev, ice = first, second
    elif b_pt == "BEV" and a_pt != "BEV":
        ev, ice = second, first
    else:
        ev, ice = first, second
    reasons = []
    if ids[0] == ids[1]:
        reasons.append("requires two distinct runs")
    a, b = ev[0]["snapshot"], ice[0]["snapshot"]
    a_aggregate = a.get("aggregate_product_system")
    b_aggregate = b.get("aggregate_product_system")
    powertrains = {a["variant"]["powertrain_code"], b["variant"]["powertrain_code"]}
    if a_aggregate or b_aggregate:
        if (
            not a_aggregate
            or not b_aggregate
            or a_aggregate["comparison_group"] != b_aggregate["comparison_group"]
            or "BEV" not in powertrains
            or len(powertrains) != 2
        ):
            reasons.append("requires the same ITF representative EV and conventional service pair")
    for field in ("subcategory_code", "functional_unit"):
        if a["variant"][field] != b["variant"][field]:
            reasons.append(f"{field} differs")
    for field in ("dataset_version_id", "boundary", "characterisation"):
        if a[field] != b[field]:
            reasons.append(f"{field} differs")
    a_fs = a.get("characterisation_set")
    b_fs = b.get("characterisation_set")
    a_fs_hash = a.get("characterisation_sha256") or (
        snapshot_hash(a_fs) if a_fs is not None else None
    )
    b_fs_hash = b.get("characterisation_sha256") or (
        snapshot_hash(b_fs) if b_fs is not None else None
    )
    if a_fs_hash != b_fs_hash or (a_fs or {}).get("version") != (b_fs or {}).get("version"):
        reasons.append("characterisation_set differs")
    # Only parameters applicable to both powertrains are shared assumptions.
    # Efficiency, fuel economy and battery inputs belong to each vehicle and may legitimately differ.
    a_applicable = set(a.get("applicable_parameter_codes", a["parameters"]))
    b_applicable = set(b.get("applicable_parameter_codes", b["parameters"]))
    for code in sorted((a_applicable & b_applicable) - VEHICLE_SPECIFIC_PARAMETERS):
        if a["parameters"].get(code) != b["parameters"].get(code):
            reasons.append(f"shared parameter {code} differs")
    if a["versions"]["engine"] != b["versions"]["engine"]:
        reasons.append("engine versions differ")
    for field in (
        "lifetime_km",
        "years",
        "full_chain",
        "occupancy",
    ):
        if a["scenario"][field] != b["scenario"][field]:
            reasons.append(f"scenario.{field} differs")
    # A controlled vehicle comparison must not silently mix applicable scenarios.
    # Scenario-to-scenario analysis is a separate operation, not a vehicle ranking.
    grid_powertrains = {"BEV", "PHEV"}
    petrol_powertrains = {"ICE_PETROL", "HEV", "FFV", "PHEV"}
    if powertrains & grid_powertrains:
        try:
            if grid_trajectory_settings(a) != grid_trajectory_settings(b):
                reasons.append("scenario.grid_trajectory differs")
        except (TypeError, ValueError):
            reasons.append("scenario.grid_trajectory is invalid")
    conditional_fields = []
    if powertrains <= grid_powertrains:
        conditional_fields.extend([("battery_replacement", 0), ("cell_country", "IN")])
    if powertrains <= petrol_powertrains:
        conditional_fields.append(("blend", "E0"))
    if powertrains == {"FCEV"}:
        conditional_fields.append(("hydrogen_pathway", None))
    for field, default in conditional_fields:
        if a["scenario"].get(field, default) != b["scenario"].get(field, default):
            reasons.append(f"scenario.{field} differs")
    if (a.get("validation_mode") or a["scenario"].get("validation_mode")) != (
        b.get("validation_mode") or b["scenario"].get("validation_mode")
    ):
        reasons.append("validation_mode differs")
    a_fb = a.get("fuel_boundary_contract") or {}
    b_fb = b.get("fuel_boundary_contract") or {}
    if a_fb.get("mode", "legacy_ttw") != b_fb.get("mode", "legacy_ttw"):
        reasons.append("fuel_boundary_contract.mode differs")
    for field in ("ar6_edition", "grid_ch4_boundary_mode"):
        if a_fb.get(field) != b_fb.get(field):
            reasons.append(f"fuel_boundary_contract.{field} differs")
    if reasons:
        raise MobiusError("NOT_COMPARABLE", "Runs cannot be compared", 409, {"reasons": reasons})
    # Database V13 guard supplies an additional independent taxonomy check.
    db.execute(
        text("SELECT mobius.assert_comparable(:ev, :ice)"),
        {"ev": ev[0]["variant_id"], "ice": ice[0]["variant_id"]},
    ).scalar_one()
    return ev, ice


def _call_pair(
    db: Connection,
    ids: tuple[UUID, UUID],
    execution: ExecutionService,
    *,
    allow_internal_educational_use: bool = False,
    internal_auth_denied: bool = False,
) -> tuple[tuple[dict[str, Any], dict[str, Any]], tuple[dict[str, Any], dict[str, Any]]]:
    params = signature(_pair).parameters
    if "allow_internal_educational_use" in params:
        return _pair(
            db,
            ids,
            execution,
            allow_internal_educational_use=allow_internal_educational_use,
            internal_auth_denied=internal_auth_denied,
        )
    if internal_auth_denied:
        raise MobiusError(
            "INTERNAL_ACCESS_DENIED",
            "Internal educational dataset requires local loopback or valid X-Mobius-Internal-Token",
            403,
        )
    return _pair(db, ids, execution)


def _curve(run: dict[str, Any], payload: dict[str, Any]) -> list[tuple[float, float]]:
    years = int(payload["scenario"]["years"])
    annual = payload.get("annual_use_kg_co2e")
    if not isinstance(annual, list) or len(annual) != years:
        raise MobiusError("RESULT_INVALID", "Annual use series is missing", 500)
    distance = float(payload["lifetime_km"])
    fixed = float(payload["fixed_kg_co2e"])
    maintenance = next(
        item["kg_co2e"] for item in payload["stages"] if item["stage"] == "maintenance"
    )
    points = [(0.0, fixed)]
    running = fixed
    for year, use in enumerate(annual, 1):
        running += float(use) + maintenance / years
        points.append((distance * year / years, running))
    if abs(points[-1][1] - payload["total_kg_co2e"]) > 1e-6:
        raise MobiusError("RESULT_INVALID", "Cumulative endpoint differs from total", 500)
    return points


@router.post("/comparisons", response_model=Comparison)
def comparison(
    body: PairOfRuns, request: Request, response: Response, execution: Execution
) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    with execution.db() as db:
        ev, ice = _call_pair(
            db,
            body.run_ids,
            execution,
            allow_internal_educational_use=allowed_internal,
            internal_auth_denied=auth_denied,
        )
    ev_run, ev_result = ev
    ice_run, ice_result = ice
    _apply_restricted_cache_headers(
        response,
        restricted=(
            ev_result.get("disclosure_scope") != "public"
            or ice_result.get("disclosure_scope") != "public"
            or allowed_internal
        ),
    )
    # A comparison changes with the runs' suitability, so it is never cached anywhere.
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    ev_curve, ice_curve = _curve(ev_run, ev_result), _curve(ice_run, ice_result)
    comp_suitability = merge_scientific_suitability(
        ev_result.get("scientific_suitability"),
        ice_result.get("scientific_suitability"),
        comparable=True,
    )
    breakeven_available = bool(comp_suitability.get("breakeven_suitable", False))
    scenario = ev_result["scenario"]
    if not breakeven_available:
        # Arithmetic still compares; a crossover distance would be a claim the evidence can't carry.
        be = None
    elif (
        scenario.get("grid_scenario", "constant") == "constant"
        and ice_result["scenario"].get("grid_scenario", "constant") == "constant"
        and not scenario.get("battery_replacement", 0)
        and not ice_result["scenario"].get("battery_replacement", 0)
    ):
        be = breakeven(
            ev_result["fixed_kg_co2e"],
            ev_result["per_km_kg_co2e"],
            ice_result["fixed_kg_co2e"],
            ice_result["per_km_kg_co2e"],
            ev_result["lifetime_km"],
        )
    else:
        be = numerical_breakeven(ev_curve, ice_curve)
    illustrative = ev_result["illustrative"] or ice_result["illustrative"]
    research_scenario = bool(
        ev_result.get("research_scenario") or ice_result.get("research_scenario")
    )
    classification = (
        "illustrative_synthetic"
        if illustrative
        else ("internal_research_scenario" if research_scenario else "validated_production")
    )
    limitations = list(
        dict.fromkeys([*ev_result.get("limitations", []), *ice_result.get("limitations", [])])
    )
    limitation_codes = list(
        dict.fromkeys(
            [*ev_result.get("limitation_codes", []), *ice_result.get("limitation_codes", [])]
        )
    )
    comp_completeness = merge_inventory_completeness(
        ev_result.get("inventory_completeness"),
        ice_result.get("inventory_completeness"),
    )
    comp_suitability = merge_scientific_suitability(
        ev_result.get("scientific_suitability"),
        ice_result.get("scientific_suitability"),
        comparable=True,
    )
    if research_scenario and comp_suitability.get("breakeven_suitable", True):
        comp_suitability["breakeven_suitable"] = False
    if comp_completeness and not comp_completeness.get("breakeven_suitable", True):
        comp_suitability["breakeven_suitable"] = False
    breakeven_definitive = bool(comp_suitability.get("breakeven_suitable", True))
    unavailable_reason = (
        None
        if breakeven_definitive
        else "; ".join(comp_suitability.get("reasons") or [])
        or "Break-even is not scientifically suitable for this pair."
    )
    if breakeven_definitive and be is not None:
        breakeven_payload = {
            "outcome": be.outcome,
            "d_star_km": be.d_star_km,
            "within_lifetime": be.within_lifetime,
            "crossovers_km": be.crossovers_km,
        }
    else:
        breakeven_payload = {
            "outcome": Outcome.UNAVAILABLE,
            "d_star_km": None,
            "within_lifetime": None,
            "crossovers_km": (),
        }
    return {
        "run_ids": [ev_run["id"], ice_run["id"]],
        "comparable": True,
        "reasons": [],
        "difference_kg_co2e": ev_result["total_kg_co2e"] - ice_result["total_kg_co2e"],
        "breakeven": breakeven_payload,
        "cumulative": [
            {"variant_id": str(ev_run["variant_id"]), "points": ev_curve},
            {"variant_id": str(ice_run["variant_id"]), "points": ice_curve},
        ],
        "illustrative": illustrative,
        "research_scenario": research_scenario,
        "scenario_classification": classification,
        "limitations": limitations,
        "limitation_codes": limitation_codes,
        "inventory_completeness": comp_completeness,
        "scientific_suitability": comp_suitability,
        "breakeven_definitive": breakeven_definitive,
        "breakeven_available": breakeven_definitive,
        "breakeven_unavailable_reason": unavailable_reason,
    }


# A tornado depends only on the two runs' stored snapshots and the engine, so it is computed once
# per pair; reopening Results reuses it instead of re-running every range.
_TORNADO_CACHE: OrderedDict[tuple[str, ...], dict[str, Any]] = OrderedDict()
_TORNADO_CACHE_SIZE = 64
_TORNADO_LOCKS: dict[tuple[str, ...], Lock] = {}
_TORNADO_LOCKS_GUARD = Lock()


@router.post("/sensitivity/tornado", response_model=Tornado)
def sensitivity(
    body: PairOfRuns, request: Request, response: Response, execution: Execution
) -> dict[str, Any]:
    allowed_internal, auth_denied = enforce_internal_auth_state(request, execution)
    # Authenticate and enforce disclosure / comparability BEFORE inspecting _TORNADO_CACHE.
    with execution.db() as db:
        ev, ice = _call_pair(
            db,
            body.run_ids,
            execution,
            allow_internal_educational_use=allowed_internal,
            internal_auth_denied=auth_denied,
        )
        require_consistent_composition(db, ev[0]["variant_id"])
        require_consistent_composition(db, ice[0]["variant_id"])
    _apply_restricted_cache_headers(
        response,
        restricted=(
            ev[1].get("disclosure_scope") != "public"
            or ice[1].get("disclosure_scope") != "public"
            or allowed_internal
        ),
    )
    a, b = ev[0]["snapshot"], ice[0]["snapshot"]
    fs_sig = tuple(
        sorted(
            {
                str(
                    s.get("characterisation_sha256")
                    or (
                        snapshot_hash(s["characterisation_set"])
                        if s.get("characterisation_set") is not None
                        else ""
                    )
                )
                for s in (a, b)
            }
        )
    )
    key = (
        *sorted(str(run_id) for run_id in body.run_ids),
        execution.adapter.kind,
        execution.adapter.version,
        *fs_sig,
    )
    with _TORNADO_LOCKS_GUARD:
        pair_lock = _TORNADO_LOCKS.setdefault(key, Lock())
    # Concurrent requests for one pair wait for the first instead of computing it again.
    with pair_lock:
        cached = _TORNADO_CACHE.get(key)
        if cached is not None:
            _TORNADO_CACHE.move_to_end(key)
            return cached
        result = _tornado(
            body,
            execution,
            ev=ev,
            ice=ice,
            allow_internal_educational_use=allowed_internal,
        )
        _TORNADO_CACHE[key] = result
        if len(_TORNADO_CACHE) > _TORNADO_CACHE_SIZE:
            _TORNADO_CACHE.popitem(last=False)
        return result


def _tornado(
    body: PairOfRuns,
    execution: Execution,
    *,
    ev: tuple[dict[str, Any], dict[str, Any]] | None = None,
    ice: tuple[dict[str, Any], dict[str, Any]] | None = None,
    allow_internal_educational_use: bool = False,
) -> dict[str, Any]:
    if ev is None or ice is None:
        with execution.db() as db:
            ev, ice = _call_pair(
                db,
                body.run_ids,
                execution,
                allow_internal_educational_use=allow_internal_educational_use,
            )
    a, b = ev[0]["snapshot"], ice[0]["snapshot"]
    if a["versions"]["engine"] != execution.adapter.version:
        raise MobiusError("VERSION_MISMATCH", "Pinned engine unavailable", 409)
    ranges = []
    excluded = []
    definitions = {**b.get("parameter_defs", {}), **a.get("parameter_defs", {})}
    for code in sorted(
        set(definitions)
        | set(a.get("excluded_parameter_codes", []))
        | set(b.get("excluded_parameter_codes", []))
    ):
        if code in set(a["scenario"].get("user_assumptions", [])) | set(
            b["scenario"].get("user_assumptions", [])
        ):
            excluded.append({"code": code, "reason": "User assumption"})
            continue
        definition, reason = _supported_range(
            code,
            a,
            b,
            allow_internal_educational_use=allow_internal_educational_use,
        )
        if definition is None:
            excluded.append({"code": code, "reason": reason})
            continue
        ranges.append(
            ParameterRange(
                code,
                definition["label"],
                definition["unit"],
                definition["base"],
                definition["low"],
                definition["high"],
            )
        )
    if not ranges:
        raise MobiusError("SOURCE_REQUIRED", "No defensible parameter ranges", 409)

    def difference_at(code: str, value: float) -> float:
        modified = perturb_snapshots(a, b, code, value)
        # Queued runs go first: the worker only tries the shared lock, so a long sensitivity
        # holding it would starve new runs. Take the lock per calculation pair instead.
        while execution.process_once():
            pass
        try:
            with execution.calculation_guard():
                ev_calc = calculate_isolated(execution.adapter, modified[0], execution.timeout_s)
                ice_calc = calculate_isolated(execution.adapter, modified[1], execution.timeout_s)
        except CalculationError as exc:
            status = 504 if exc.code == "ENGINE_TIMEOUT" else 503
            raise MobiusError(exc.code, exc.message, status) from exc
        return ev_calc.engine_result.total_kg_co2e - ice_calc.engine_result.total_kg_co2e

    stored_difference = ev[1]["total_kg_co2e"] - ice[1]["total_kg_co2e"]
    baseline, bars = tornado(ranges, difference_at, stored_difference)
    ev_res, _ev_class, ev_codes, ev_lims = scenario_limitations_with_codes(a)
    ice_res, _ice_class, ice_codes, ice_lims = scenario_limitations_with_codes(b)
    research_scenario = ev_res or ice_res
    classification = (
        "illustrative_synthetic"
        if a["synthetic"] or b["synthetic"]
        else ("internal_research_scenario" if research_scenario else "validated_production")
    )
    limitations = list(dict.fromkeys([*ev_lims, *ice_lims]))
    limitation_codes = list(dict.fromkeys([*ev_codes, *ice_codes]))
    return {
        "baseline_difference": baseline,
        "bars": [
            {
                "code": bar.code,
                "label": bar.label,
                "unit": bar.unit,
                "low_value": bar.low_value,
                "high_value": bar.high_value,
                "low_difference": bar.low_difference - baseline,
                "high_difference": bar.high_difference - baseline,
            }
            for bar in bars
        ],
        "illustrative": a["synthetic"],
        "research_scenario": research_scenario,
        "scenario_classification": classification,
        "limitations": limitations,
        "limitation_codes": limitation_codes,
        "inventory_completeness": merge_inventory_completeness(
            ev[1].get("inventory_completeness"),
            ice[1].get("inventory_completeness"),
        ),
        "scientific_suitability": merge_scientific_suitability(
            ev[1].get("scientific_suitability"),
            ice[1].get("scientific_suitability"),
            comparable=True,
        ),
        "excluded": excluded,
    }
