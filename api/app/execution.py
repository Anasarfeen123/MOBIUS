"""Pinned request resolution, isolated engine execution and one PostgreSQL worker."""

import asyncio
import hashlib
import hmac
import logging
import multiprocessing as mp
import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from math import isfinite
from threading import BoundedSemaphore, Lock
from typing import TYPE_CHECKING, Any, Literal, cast
from uuid import UUID

from fastapi import Request
from sqlalchemy import Connection, Engine, create_engine, text

from app import __version__
from app.aggregate_research import LIMITATIONS as AGGREGATE_LIMITATIONS
from app.aggregate_research import MODEL_PREFIX, resolve_aggregate_snapshot
from app.calc.fuel_boundary import (
    GRID_DECLINE_RATES,
    GRID_TRAJECTORY_VERSION,
    grid_trajectory_settings,
    resolve_fuel_boundary_contract,
)
from app.calc.quality import FIELDS as QUALITY_FIELDS
from app.calc.quality import quality_shares
from app.canonical_release import is_canonical_release_enabled
from app.config import get_settings
from app.engine.base import STAGES
from app.engine_adapter import (
    Calculated,
    CalculationAdapter,
    CalculationError,
    ProductionAdapter,
    ProductionNumpyAdapter,
    SyntheticMatrixAdapter,
)
from app.errors import MobiusError
from app.parameter_resolution import (
    canonical_parameter,
    cohort_for_variant,
    normalize_required_parameters,
    resolve_scoped_parameters,
    should_use_scoped_resolution,
    validate_powertrain_parameter_units,
)
from app.production_model import (
    BOUND_PARAMETERS,
    FULL_CHAIN_BOUND_PARAMETERS,
    OPTIONAL_SENSITIVITY_PARAMETERS,
    check_characterisation,
    load_product_system,
    model_content_hash,
)
from app.production_model import (
    load_characterisation as load_characterisation,
)
from app.production_model import (
    load_research_characterisation as load_research_characterisation,
)
from app.production_model import (
    select_characterisation_sets as select_characterisation_sets,
)
from app.provenance.snapshot import snapshot_hash
from app.run_store import Claim, claim_next, fail, recover_stale, retry, succeed
from app.schemas import RunResult, Scenario
from app.validation_modes import (
    ESSENTIAL_SPEC_ALIASES,
    SpecificationResolutionService,
    ValidationMode,
    validate_variant_for_mode,
)

if TYPE_CHECKING:
    from app.engine.hybrid_result import HybridMethodEquivalenceEvidence

log = logging.getLogger(__name__)


_INTERNAL_AUTH_MSG = (
    "Internal educational dataset requires local loopback or valid X-Mobius-Internal-Token"
)
QUALITY_ATTRIBUTION_VERSION = "stage-parameter-v2"


_QUALITY_RANK = {
    "verification": {"verified": 0, "unverified": 1},
    "origin": {"india": 0, "foreign_or_generic": 1},
    "transformation": {"none": 0, "derived": 1, "adapted": 2},
    "estimation_basis": {"measured": 0, "declared": 1, "estimated": 2},
    "publication_status": {"published": 0, "reviewed": 1, "draft": 2, "placeholder": 3},
}


def _aggregate_use_phase_quality(
    indexed: Mapping[str, Mapping[str, Any]],
    powertrain_code: str,
    user_assumptions: set[str],
) -> dict[str, str] | None:
    """Aggregate use-stage quality strictly from use-stage parameters, never chassis specs."""
    use_codes = BOUND_PARAMETERS.get(powertrain_code, ())
    qualities: list[dict[str, str]] = []
    primary_code = "grid_ef" if powertrain_code == "BEV" else "ef_fuel"
    primary_source_type: str | None = None
    for code in use_codes:
        if code in user_assumptions:
            qualities.append(
                {
                    "source_type": "team",
                    "verification": "unverified",
                    "origin": "india",
                    "transformation": "none",
                    "estimation_basis": "estimated",
                    "publication_status": "draft",
                }
            )
            continue
        item = indexed.get(code)
        if not item:
            continue
        q = {
            k: str(item[k])
            for k in QUALITY_FIELDS
            if item.get(k) is not None and str(item[k]).strip() != ""
        }
        if len(q) != len(QUALITY_FIELDS):
            return None
        if code == primary_code:
            primary_source_type = q["source_type"]
        qualities.append(q)
    if not qualities:
        return None
    agg: dict[str, str] = {}
    for q_field, ranks in _QUALITY_RANK.items():
        agg[q_field] = max((q[q_field] for q in qualities), key=lambda v: ranks.get(v, 99))
    if any(q["source_type"] == "team" for q in qualities):
        agg["source_type"] = "team"
    elif primary_source_type is not None:
        agg["source_type"] = primary_source_type
    else:
        agg["source_type"] = qualities[0]["source_type"]
    return agg


def _enforce_product_system_licences(
    product_system: dict[str, Any], *, allow_internal_educational_use: bool
) -> bool:
    """Check every primary and supporting source permission in a pinned product system."""
    nonredistributable = False
    closure_prov = product_system.get("closure_provenance", {})
    for perm in closure_prov.get("source_permissions", {}).values():
        if not perm["store"] or not perm["transform"]:
            raise MobiusError(
                "SOURCE_REQUIRED",
                f"Product-system source {perm['citation_key']} forbids storage or transformation",
                409,
            )
        if not perm["redistribute"]:
            nonredistributable = True
            if not allow_internal_educational_use:
                raise MobiusError(
                    "SOURCE_REQUIRED",
                    f"Product-system source {perm['citation_key']} does not permit disclosure",
                    409,
                )
    return nonredistributable


def run_failure(db: Connection, run_id: UUID, *, allow_internal: bool) -> dict[str, Any]:
    """Read stored diagnostics only with both request and database authorization."""
    if (
        allow_internal
        and db.execute(
            text("SELECT has_column_privilege(current_user, 'mobius.calc_run', 'error', 'SELECT')")
        ).scalar_one()
    ):
        error = db.execute(
            text("SELECT error FROM mobius.calc_run WHERE id = :id"), {"id": run_id}
        ).scalar_one_or_none()
        if isinstance(error, dict):
            return error
    return {"code": "RUN_FAILED", "message": "Calculation failed"}


def _snapshot_consumed_dependencies(
    snapshot: Mapping[str, Any] | None,
) -> tuple[list[str] | None, list[str] | None]:
    """Extract consumed specification and parameter codes from a run snapshot."""
    if snapshot is None:
        return None, None
    spec_codes: set[str] = set()
    specs_map = snapshot.get("specifications")
    if isinstance(specs_map, Mapping):
        spec_codes.update(str(k) for k in specs_map)
    param_codes: set[str] = set()
    prov = snapshot.get("parameter_provenance")
    if isinstance(prov, Mapping):
        for entry in prov.values():
            if not isinstance(entry, Mapping):
                continue
            orig = entry.get("original_code")
            if not orig:
                continue
            if str(entry.get("resolution_tier") or "").startswith("vehicle_specification"):
                spec_codes.add(str(orig))
            else:
                param_codes.add(str(orig))
    app_codes = snapshot.get("applicable_parameter_codes")
    if isinstance(app_codes, list):
        for code in app_codes:
            if not isinstance(prov, Mapping) or code not in prov:
                param_codes.add(str(code))
    return sorted(spec_codes), sorted(param_codes)


_DEFAULT_CONSUMED_SPEC_CODES: tuple[str, ...] = tuple(
    sorted(
        {
            "kerb_weight_kg",
            "materials_kg_co2e",
            "components_kg_co2e",
            "assembly_kg_co2e",
            "distribution_kg_co2e",
            "maintenance_kg_per_km",
            "eol_kg_co2e",
            "eol_credit_kg_co2e",
            "energy_consumption_wh_per_km",
            "arai_fuel_efficiency_kmpl",
            "arai_fuel_efficiency_km_per_kg",
            *(alias for aliases in ESSENTIAL_SPEC_ALIASES.values() for alias in aliases),
        }
    )
)


def require_run_disclosure(
    db: Connection,
    version_id: UUID,
    variant_id: UUID,
    *,
    allow_internal_educational_use: bool = False,
    internal_auth_denied: bool = False,
    run_disclosure_scope: str | None = None,
    allow_synthetic: bool = False,
    snapshot: Mapping[str, Any] | None = None,
    require_store: bool = True,
) -> None:
    """Fail closed before exposing a stored production snapshot or derived result."""
    if run_disclosure_scope == "public":
        # The policy checks every licence against the full version. Avoid
        # repeating those reads through per-row RLS for an explicitly public run.
        public = db.execute(
            text("""
                SELECT mobius.public_run_allowed(dataset_version_id, id)
                FROM mobius.vehicle_variant
                WHERE id = :variant AND dataset_version_id = :version
            """),
            {"variant": variant_id, "version": version_id},
        ).scalar_one_or_none()
        if public is True:
            return

    consumed_specs, consumed_params = _snapshot_consumed_dependencies(snapshot)
    if consumed_specs is not None:
        # Never trust an incomplete snapshot to omit mandatory calculation specs.
        consumed_specs = sorted(set(consumed_specs) | set(_DEFAULT_CONSUMED_SPEC_CODES))
    use_snapshot_specs = consumed_specs is not None
    use_snapshot_params = consumed_params is not None
    vehicle_store_clause = "vl.may_store_values IS DISTINCT FROM TRUE OR " if require_store else ""

    store_clause = "l.may_store_values IS DISTINCT FROM TRUE OR " if require_store else ""
    row = (
        db.execute(
            text(f"""
            WITH RECURSIVE proc_closure(id) AS (
                SELECT p.id
                FROM mobius.vehicle_product_system ps
                JOIN mobius.vehicle_variant vv ON vv.id = ps.variant_id
                JOIN mobius.process p
                  ON p.dataset_version_id = vv.dataset_version_id
                 AND p.code = ps.model_ref
                WHERE ps.variant_id = :variant
                UNION
                SELECT e.provider_id
                FROM mobius.exchange e
                JOIN proc_closure pc ON pc.id = e.process_id
                WHERE e.provider_id IS NOT NULL
            )
            SELECT d.is_synthetic,
                   d.research_reference_only,
                   mobius.public_run_allowed(d.id, v.id) AS public_allowed,
                   (v.source_id IS NULL
                    OR {vehicle_store_clause}vl.may_transform_values IS DISTINCT FROM TRUE)
                       AS vehicle_unusable,
                   (v.source_id IS NULL OR vl.may_redistribute_values IS DISTINCT FROM TRUE)
                       AS vehicle_nonredistributable,
                   EXISTS (
                       SELECT 1 FROM mobius.parameter p
                       LEFT JOIN mobius.source s ON s.id = p.source_id
                       LEFT JOIN mobius.licence l ON l.id = s.licence_id
                       WHERE p.dataset_version_id = d.id AND p.source_id IS NOT NULL
                         AND (
                             (
                                 :use_snapshot_params
                                 AND p.code = ANY(CAST(:consumed_params AS text[]))
                             )
                             OR (
                                 NOT :use_snapshot_params
                                 AND p.code NOT LIKE 'research-benchmark-%'
                             )
                         )
                         AND ({store_clause}l.may_transform_values IS DISTINCT FROM TRUE)
                   ) AS param_unusable,
                   EXISTS (
                       SELECT 1 FROM mobius.parameter p
                       LEFT JOIN mobius.source s ON s.id = p.source_id
                       LEFT JOIN mobius.licence l ON l.id = s.licence_id
                       WHERE p.dataset_version_id = d.id AND p.source_id IS NOT NULL
                         AND (
                             (
                                 :use_snapshot_params
                                 AND p.code = ANY(CAST(:consumed_params AS text[]))
                             )
                             OR (
                                 NOT :use_snapshot_params
                                 AND p.code NOT LIKE 'research-benchmark-%'
                             )
                         )
                         AND l.may_redistribute_values IS DISTINCT FROM TRUE
                   ) AS param_nonredistributable,
                   EXISTS (
                       SELECT 1 FROM mobius.vehicle_specification vs
                       LEFT JOIN mobius.source s ON s.id = vs.source_id
                       LEFT JOIN mobius.licence l ON l.id = s.licence_id
                       WHERE vs.variant_id = v.id AND vs.source_id IS NOT NULL
                         AND (
                             (
                                 :use_snapshot_specs
                                 AND vs.code = ANY(CAST(:consumed_specs AS text[]))
                             )
                             OR (
                                 NOT :use_snapshot_specs AND (
                                     vs.code = ANY(CAST(:default_specs AS text[]))
                                     OR (
                                         vs.code IN ('battery_kwh', 'battery_capacity_kwh')
                                         AND NOT EXISTS (
                                             SELECT 1 FROM mobius.vehicle_product_system ps
                                             WHERE ps.variant_id = v.id
                                         )
                                     )
                                 )
                             )
                         )
                         AND ({store_clause}l.may_transform_values IS DISTINCT FROM TRUE)
                   ) AS spec_unusable,
                   EXISTS (
                       SELECT 1 FROM mobius.vehicle_specification vs
                       LEFT JOIN mobius.source s ON s.id = vs.source_id
                       LEFT JOIN mobius.licence l ON l.id = s.licence_id
                       WHERE vs.variant_id = v.id AND vs.source_id IS NOT NULL
                         AND (
                             (
                                 :use_snapshot_specs
                                 AND vs.code = ANY(CAST(:consumed_specs AS text[]))
                             )
                             OR (
                                 NOT :use_snapshot_specs AND (
                                     vs.code = ANY(CAST(:default_specs AS text[]))
                                     OR (
                                         vs.code IN ('battery_kwh', 'battery_capacity_kwh')
                                         AND NOT EXISTS (
                                             SELECT 1 FROM mobius.vehicle_product_system ps
                                             WHERE ps.variant_id = v.id
                                         )
                                     )
                                 )
                             )
                         )
                         AND l.may_redistribute_values IS DISTINCT FROM TRUE
                   ) AS spec_nonredistributable,
                   EXISTS (
                       SELECT 1 FROM mobius.vehicle_composition vc
                       LEFT JOIN mobius.source s ON s.id = vc.source_id
                       LEFT JOIN mobius.licence l ON l.id = s.licence_id
                       WHERE vc.variant_id = v.id AND vc.source_id IS NOT NULL
                         AND ({store_clause}l.may_transform_values IS DISTINCT FROM TRUE)
                   ) AS comp_unusable,
                   EXISTS (
                       SELECT 1 FROM mobius.vehicle_composition vc
                       LEFT JOIN mobius.source s ON s.id = vc.source_id
                       LEFT JOIN mobius.licence l ON l.id = s.licence_id
                       WHERE vc.variant_id = v.id AND vc.source_id IS NOT NULL
                         AND l.may_redistribute_values IS DISTINCT FROM TRUE
                   ) AS comp_nonredistributable,
                   EXISTS (
                       SELECT 1 FROM mobius.exchange e
                       JOIN proc_closure pc ON pc.id = e.process_id
                       JOIN mobius.exchange_source es ON es.exchange_id = e.id
                       JOIN mobius.source s ON s.id = es.source_id
                       JOIN mobius.licence l ON l.id = s.licence_id
                       WHERE ({store_clause}l.may_transform_values IS DISTINCT FROM TRUE)
                   ) AS exchange_unusable,
                   EXISTS (
                       SELECT 1 FROM mobius.exchange e
                       JOIN proc_closure pc ON pc.id = e.process_id
                       JOIN mobius.exchange_source es ON es.exchange_id = e.id
                       JOIN mobius.source s ON s.id = es.source_id
                       JOIN mobius.licence l ON l.id = s.licence_id
                       WHERE l.may_redistribute_values IS DISTINCT FROM TRUE
                   ) AS exchange_nonredistributable
            FROM mobius.vehicle_variant v
            JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
            LEFT JOIN mobius.source vs ON vs.id = v.source_id
            LEFT JOIN mobius.licence vl ON vl.id = vs.licence_id
            WHERE v.id = :variant AND d.id = :version
        """),
            {
                "variant": variant_id,
                "version": version_id,
                "use_snapshot_specs": use_snapshot_specs,
                "consumed_specs": consumed_specs or [],
                "default_specs": list(_DEFAULT_CONSUMED_SPEC_CODES),
                "use_snapshot_params": use_snapshot_params,
                "consumed_params": consumed_params or [],
            },
        )
        .mappings()
        .first()
    )
    if row is None or row["research_reference_only"]:
        raise MobiusError("SOURCE_REQUIRED", "Run sources do not permit numerical disclosure", 409)
    if row["is_synthetic"]:
        if allow_synthetic:
            return
        raise MobiusError("NOT_AVAILABLE", "Run does not exist", 404)
    if (
        row["vehicle_unusable"]
        or row["param_unusable"]
        or row["spec_unusable"]
        or row["comp_unusable"]
        or row["exchange_unusable"]
    ):
        raise MobiusError(
            "SOURCE_REQUIRED", "Run sources do not permit storage and transformation", 409
        )
    if not allow_internal_educational_use and (
        run_disclosure_scope != "public"
        or not row["public_allowed"]
        or row["vehicle_nonredistributable"]
        or row["param_nonredistributable"]
        or row["spec_nonredistributable"]
        or row["comp_nonredistributable"]
        or row["exchange_nonredistributable"]
    ):
        if internal_auth_denied:
            raise MobiusError(
                "INTERNAL_ACCESS_DENIED",
                _INTERNAL_AUTH_MSG,
                403,
            )
        raise MobiusError("SOURCE_REQUIRED", "Run sources do not permit numerical disclosure", 409)


def _child_calculate(adapter: CalculationAdapter, snapshot: dict[str, Any], pipe: Any) -> None:
    try:
        pipe.send(("ok", adapter.calculate(snapshot)))
    except CalculationError as exc:
        pipe.send((exc.code, exc.message))
    except Exception as exc:
        pipe.send(("ENGINE_ERROR", f"Engine failed: {type(exc).__name__}"))
    finally:
        pipe.close()


def calculate_isolated(
    adapter: CalculationAdapter, snapshot: dict[str, Any], timeout_s: float
) -> Calculated:
    """Run adapter in a killable child. A timeout cannot later publish a result."""
    if timeout_s <= 0:
        raise ValueError("engine timeout must be positive")
    context = mp.get_context("spawn")
    parent, child = context.Pipe(duplex=False)
    process = context.Process(target=_child_calculate, args=(adapter, snapshot, child))
    process.start()
    child.close()
    try:
        if not parent.poll(timeout_s):
            raise CalculationError("ENGINE_TIMEOUT", "Engine execution timed out")
        code, value = parent.recv()
        if code != "ok":
            raise CalculationError(code, value)
        return cast(Calculated, value)
    except EOFError as exc:
        raise CalculationError("ENGINE_ERROR", "Engine process exited without a result") from exc
    finally:
        if process.is_alive():
            process.terminate()
        process.join(timeout=2)
        if process.is_alive():
            process.kill()
            process.join(timeout=2)
        parent.close()


def check_variant_required_specs(
    db: Connection,
    *,
    variant_id: UUID,
    dataset_version_id: UUID,
    subcategory_code: str,
    powertrain_code: str,
    kerb_weight_kg: float | None,
    dataset_status: str,
    internal_mode: bool,
) -> tuple[str | None, str | None]:
    """Return `(error_reason, spec_code)` if mandatory specs are missing or ineligible."""
    if not internal_mode:
        missing_spec = db.execute(
            text(
                "SELECT code FROM mobius.missing_required_vehicle_specs(:version) "
                "WHERE variant_id = :variant LIMIT 1"
            ),
            {"version": dataset_version_id, "variant": variant_id},
        ).scalar_one_or_none()
        if missing_spec is not None:
            return f"Required vehicle evidence missing: {missing_spec}", str(missing_spec)
        return None, None

    req_specs = db.execute(
        text(
            "SELECT required_specifications FROM mobius.category_profile_production "
            "WHERE subcategory_code = :sub AND powertrain_code = :pt"
        ),
        {"sub": subcategory_code, "pt": powertrain_code},
    ).scalar_one_or_none()
    if req_specs is None and not (
        subcategory_code == "CAR_COMPACT_SUV" and powertrain_code in ("ICE_PETROL", "BEV")
    ):
        req_specs = db.execute(
            text(
                "SELECT required_specifications FROM mobius.category_profile "
                "WHERE subcategory_code = :sub AND powertrain_code = :pt"
            ),
            {"sub": subcategory_code, "pt": powertrain_code},
        ).scalar_one_or_none()
    if req_specs is None:
        return "Category parameter profile is missing", None

    missing_internal = db.execute(
        text("""
            SELECT req.code
            FROM unnest(CAST(:reqs AS text[])) AS req(code)
            LEFT JOIN mobius.vehicle_specification s
              ON s.variant_id = :variant AND s.code = req.code
            LEFT JOIN mobius.source src ON src.id = s.source_id
            LEFT JOIN mobius.licence l ON l.id = src.licence_id
            WHERE s.id IS NULL
               OR s.source_id IS NULL OR nullif(s.locator, '') IS NULL
               OR l.may_store_values IS DISTINCT FROM true
               OR l.may_transform_values IS DISTINCT FROM true
               OR NOT mobius.is_permitted_internal_research_spec(
                   :dataset_status,
                   s.quality,
                   s.assumption_note,
                   s.evidence_class,
                   s.source_observation_status,
                   s.derivation_status,
                   s.evidence_grade,
                   s.legacy_classification_exempt
               )
                OR (
                    req.code = 'kerb_weight_kg'
                    AND (
                        CAST(:kerb AS double precision) IS NULL
                        OR CAST(:kerb AS double precision) <> s.value
                    )
                )
            LIMIT 1
        """),
        {
            "reqs": req_specs,
            "variant": variant_id,
            "kerb": kerb_weight_kg,
            "dataset_status": dataset_status,
        },
    ).scalar_one_or_none()
    if missing_internal is not None:
        return f"Required vehicle evidence missing: {missing_internal}", str(missing_internal)
    return None, None


def fetch_variant_specifications(
    db: Connection, *, variant_id: UUID, dataset_status: str
) -> list[Any]:
    """Load variant specifications with exact-OEM and internal-research predicate flags."""
    return list(
        db.execute(
            text("""
                SELECT v.code, v.value, v.unit_symbol, v.quality, v.source_id, v.locator,
                       v.assumption_note, v.evidence_class, v.source_observation_status,
                       v.derivation_status, v.evidence_grade, v.legacy_classification_exempt,
                       mobius.is_exact_verified_vehicle_spec(
                           v.quality, v.evidence_class, v.source_observation_status,
                           v.derivation_status, v.evidence_grade, v.legacy_classification_exempt
                       ) AS is_exact_oem_verified,
                       mobius.is_permitted_internal_research_spec(
                           :dataset_status, v.quality, v.assumption_note, v.evidence_class,
                           v.source_observation_status, v.derivation_status,
                           v.evidence_grade, v.legacy_classification_exempt
                       ) AS is_internal_permitted,
                       s.citation_key, s.title, s.publisher, s.edition,
                       l.code AS licence_code, l.may_store_values, l.may_transform_values,
                       l.may_redistribute_values,
                       EXISTS (
                           SELECT 1 FROM mobius.source_document sd WHERE sd.source_id = s.id
                       ) AS has_source_document
                FROM mobius.vehicle_specification v
                LEFT JOIN mobius.source s ON s.id = v.source_id
                LEFT JOIN mobius.licence l ON l.id = s.licence_id
                WHERE v.variant_id = :id
            """),
            {"id": variant_id, "dataset_status": dataset_status},
        )
        .mappings()
        .all()
    )


def classify_effective_spec_disposition(
    spec: Mapping[str, Any] | Any,
    *,
    visible: bool,
    is_synthetic: bool,
    internal_draft_ok: bool,
) -> tuple[str, bool, str | None]:
    """Return (effective_disposition, verification_passed, disposition_reason) for a spec."""
    if not visible:
        return (
            "restricted_evidence",
            False,
            "Source licence restricts redistribution, storage, or transformation",
        )
    if is_synthetic:
        return ("synthetic_fixture", True, None)
    if spec["source_id"] is None or not spec["locator"]:
        return (
            "missing_mandatory_evidence",
            False,
            "Missing verified source link or locator",
        )
    is_exact = bool(spec["is_exact_oem_verified"])
    is_internal = bool(spec["is_internal_permitted"])
    is_legacy_exempt = (
        bool(spec.get("legacy_classification_exempt"))
        if isinstance(spec, Mapping)
        else bool(getattr(spec, "legacy_classification_exempt", False))
    )
    if is_legacy_exempt:
        if is_exact:
            return ("legacy_exemption", True, "Legacy classification exemption")
        return (
            "rejected_unsuitable",
            False,
            "Legacy specification failed scientific verification gate",
        )
    if is_exact:
        return ("verified_exact_declaration", True, None)
    if internal_draft_ok and is_internal:
        grade = str(spec["evidence_grade"] or "")
        ev_class = str(spec["evidence_class"] or "")
        if grade in ("model_family_range", "historical_literature_proxy") or ev_class in (
            "proxy",
            "research_proxy",
        ):
            return (
                "research_proxy",
                True,
                "Permitted for authorized internal research only (research proxy)",
            )
        return (
            "verified_estimate",
            True,
            "Permitted for authorized internal research only (verified estimate)",
        )
    grade = str(spec["evidence_grade"] or "")
    ev_class = str(spec["evidence_class"] or "")
    if ev_class in ("oem_declared", "exact") or grade in (
        "exact_oem_declaration",
        "oem_brochure_exact",
        "homologation_exact",
    ):
        return (
            "unverified_declaration",
            False,
            "Raw exact declaration failed authoritative verification gate",
        )
    return (
        "rejected_unsuitable",
        False,
        "Specification failed authoritative scientific verification gate",
    )


def check_variant_all_specs(
    specs: list[Any], *, allow_internal: bool, synthetic: bool = False
) -> str | None:
    """Return error reason if any attached specification fails provenance or evidence gates."""
    if not specs:
        return "Vehicle specifications are missing"
    if synthetic:
        return None
    for spec_row in specs:
        q: dict[str, Any] = spec_row["quality"] if isinstance(spec_row["quality"], dict) else {}
        if spec_row["source_id"] is None or not spec_row["locator"] or not q:
            return "Vehicle specifications need verified sources"
        if spec_row["may_store_values"] is not True or spec_row["may_transform_values"] is not True:
            return (
                f"Vehicle specification {spec_row['code']} source forbids storage or transformation"
            )
        is_exact_oem = bool(spec_row["is_exact_oem_verified"])
        is_permitted_research_est = bool(allow_internal and spec_row["is_internal_permitted"])
        if not is_exact_oem and not is_permitted_research_est:
            return f"Vehicle specification {spec_row['code']} requires exact verified OEM evidence"
    return None


ARCHIVED_COMPOSITION_REASON = (
    "Archived composition has a material link outside this dataset version"
)


def has_unresolved_composition(db: Connection, variant_id: UUID) -> bool:
    """An inaccessible provider also prevents validation of a versioned composition."""
    return bool(
        db.execute(
            text("""
            SELECT EXISTS (
                SELECT FROM mobius.vehicle_composition c
                JOIN mobius.vehicle_variant v ON v.id = c.variant_id
                LEFT JOIN mobius.process p ON p.id = c.material_process_id
                WHERE c.variant_id = :id
                  AND p.dataset_version_id IS DISTINCT FROM v.dataset_version_id
            )
        """),
            {"id": variant_id},
        ).scalar_one()
    )


def require_consistent_composition(db: Connection, variant_id: UUID) -> None:
    if has_unresolved_composition(db, variant_id):
        raise MobiusError("SOURCE_REQUIRED", ARCHIVED_COMPOSITION_REASON, 409)


def variant_readiness_blocker(db: Connection, *, row: Any, allow_internal: bool) -> str | None:
    """Verify non-synthetic variant sources, specs, mass balance, and boundaries."""
    dataset_status = str(row["dataset_status"])
    internal_mode = allow_internal and dataset_status == "draft"
    if has_unresolved_composition(db, row["variant_id"]):
        return ARCHIVED_COMPOSITION_REASON
    if (
        row["vehicle_source_id"] is None
        or row["vehicle_store"] is not True
        or row["vehicle_transform"] is not True
    ):
        return "Vehicle source does not permit internal storage and transformation"
    if not internal_mode and row["vehicle_value_disclosure"] is not True:
        return "Vehicle source does not permit numerical disclosure"

    req_err, _ = check_variant_required_specs(
        db,
        variant_id=row["variant_id"],
        dataset_version_id=row["dataset_version_id"],
        subcategory_code=str(row["subcategory_code"]),
        powertrain_code=str(row["powertrain_code"]),
        kerb_weight_kg=row["kerb_weight_kg"],
        dataset_status=dataset_status,
        internal_mode=internal_mode,
    )
    if req_err is not None:
        return req_err

    specs = fetch_variant_specifications(
        db, variant_id=row["variant_id"], dataset_status=dataset_status
    )
    spec_err = check_variant_all_specs(specs, allow_internal=allow_internal, synthetic=False)
    if spec_err is not None:
        return spec_err

    kerb = row["kerb_weight_kg"]
    comp_stats = (
        db.execute(
            text(
                "SELECT composition_row_count AS cnt, composition_kg AS total_mass "
                "FROM mobius.v_composition_balance WHERE variant_id = :id"
            ),
            {"id": row["variant_id"]},
        )
        .mappings()
        .first()
    )
    comp_mass = comp_stats["total_mass"] if comp_stats is not None else None
    if (
        comp_stats is None
        or comp_stats["cnt"] == 0
        or kerb is None
        or comp_mass is None
        or abs(float(comp_mass) - float(kerb)) > 0.03 * float(kerb)
    ):
        return "Vehicle composition fails mass balance"

    bad_comp = db.execute(
        text(
            "SELECT count(*) FROM mobius.vehicle_composition c "
            "LEFT JOIN mobius.source s ON s.id = c.source_id "
            "LEFT JOIN mobius.licence l ON l.id = s.licence_id "
            "WHERE c.variant_id = :id AND ("
            "  c.source_id IS NULL OR nullif(c.locator, '') IS NULL "
            "  OR l.may_store_values IS DISTINCT FROM true "
            "  OR l.may_transform_values IS DISTINCT FROM true "
            "  OR (NOT :internal_mode AND l.may_redistribute_values IS DISTINCT FROM true)"
            ")"
        ),
        {"id": row["variant_id"], "internal_mode": internal_mode},
    ).scalar_one()
    if bad_comp:
        return "Vehicle composition needs permitted source links"

    boundary_problem = db.execute(
        text("SELECT problem FROM mobius.boundary_violations(:version) LIMIT 1"),
        {"version": row["dataset_version_id"]},
    ).scalar_one_or_none()
    if boundary_problem is not None:
        return "Dataset has incompatible process boundaries"
    return None


def evaluate_pinned_variants(
    db: Connection,
    *,
    engine_kind: str,
    engine_version: str,
    approved_sets: dict[str, dict[str, Any]],
    research_sets: dict[str, dict[str, Any]],
    include_internal: bool,
    dataset_version_id: UUID | None = None,
    first_valid_only: bool = False,
    first_valid_draft_per_dataset: bool = False,
) -> dict[str, Any]:
    """Validate pinned product systems and variant spec/source/mass readiness.

    ``first_valid_only`` is for callers that only need to know whether any vehicle is ready
    (``/health``): every published row is still checked, but internal drafts stop at the first
    valid one. Loading and hashing each product system is slow, and a signed-in session can see
    hundreds of drafts. The per-dataset sets are then incomplete, so do not use them.

    ``first_valid_draft_per_dataset`` keeps the complete set of eligible draft datasets
    for the catalogue, without counting every eligible vehicle in each draft."""
    rows = (
        db.execute(
            text("""
                SELECT ps.variant_id, ps.model_ref, ps.model_content_sha256,
                       ps.characterisation, v.dataset_version_id,
                       d.status AS dataset_status,
                       v.subcategory_code, v.powertrain_code, v.kerb_weight_kg,
                       v.source_id AS vehicle_source_id,
                       vl.may_store_values AS vehicle_store,
                       vl.may_transform_values AS vehicle_transform,
                       vl.may_redistribute_values AS vehicle_value_disclosure
                FROM mobius.vehicle_product_system ps
                JOIN mobius.vehicle_variant v ON v.id = ps.variant_id
                JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
                LEFT JOIN mobius.source vs ON vs.id = v.source_id
                LEFT JOIN mobius.licence vl ON vl.id = vs.licence_id
                WHERE (mobius.public_dataset_allowed(d.id)
                       OR (:include_internal AND d.status = 'draft'))
                  AND NOT d.is_synthetic
                  AND NOT d.research_reference_only AND NOT ps.synthetic
                  AND ps.engine::text = :engine AND ps.engine_version = :version
                  AND ps.model_content_sha256 IS NOT NULL
                  AND (CAST(:dataset_version_id AS uuid) IS NULL
                       OR v.dataset_version_id = CAST(:dataset_version_id AS uuid))
            """),
            {
                "engine": engine_kind,
                "version": engine_version,
                "include_internal": include_internal,
                "dataset_version_id": dataset_version_id,
            },
        )
        .mappings()
        .all()
    )
    valid_published_datasets: set[UUID] = set()
    valid_internal_datasets: set[UUID] = set()
    valid_published = 0
    valid_internal = 0
    pub_validation_errors: list[str] = []
    int_validation_errors: list[str] = []
    if first_valid_only:
        rows = sorted(rows, key=lambda r: r["dataset_status"] != "published")
    # With no enabled method no draft can pass, so /health need not load any of them to say so.
    usable_sets = {**research_sets, **approved_sets}
    for row in rows:
        if first_valid_only and row["dataset_status"] != "published":
            if not include_internal or valid_internal:
                break
            if not usable_sets:
                int_validation_errors.append(
                    f"No enabled characterisation method matches {row['characterisation']}"
                )
                break
        if (
            first_valid_draft_per_dataset
            and row["dataset_status"] == "draft"
            and (
                row["dataset_version_id"] in valid_internal_datasets
                or row["characterisation"] not in usable_sets
            )
        ):
            continue
        try:
            loaded = load_product_system(db, row["dataset_version_id"], row["model_ref"])
            if model_content_hash(loaded) != row["model_content_sha256"]:
                raise MobiusError(
                    "VERSION_MISMATCH",
                    f"Pinned hash mismatch for {row['model_ref']}",
                    409,
                )
            prov = loaded.get("closure_provenance") or {}
            if (
                prov.get("placeholder_processes")
                or prov.get("unverified_processes")
                or prov.get("unsourced_elementary")
            ):
                raise MobiusError(
                    "SOURCE_REQUIRED",
                    f"Product system {row['model_ref']} has unverified or placeholder provenance",
                    409,
                )
            for perm in (prov.get("source_permissions") or {}).values():
                if not perm.get("store") or not perm.get("transform"):
                    raise MobiusError(
                        "SOURCE_REQUIRED",
                        f"Product system {row['model_ref']} source forbids storage "
                        "or transformation",
                        409,
                    )
                if row["dataset_status"] == "published" and not perm.get("redistribute"):
                    raise MobiusError(
                        "SOURCE_REQUIRED",
                        f"Product system {row['model_ref']} source forbids public redistribution",
                        409,
                    )
            method_name = row["characterisation"]
            if row["dataset_status"] == "published":
                if approved_sets:
                    check_characterisation(loaded, approved_sets.get(method_name), method_name)
                pub_blocker = variant_readiness_blocker(db, row=row, allow_internal=False)
                if pub_blocker is not None:
                    raise MobiusError("SOURCE_REQUIRED", pub_blocker, 409)
                valid_published += 1
                valid_published_datasets.add(row["dataset_version_id"])
            if include_internal:
                if usable_sets:
                    check_characterisation(loaded, usable_sets.get(method_name), method_name)
                else:
                    raise MobiusError(
                        "SOURCE_REQUIRED",
                        f"No enabled characterisation method matches {method_name}",
                        409,
                    )
                int_blocker = variant_readiness_blocker(db, row=row, allow_internal=True)
                if int_blocker is not None:
                    raise MobiusError("SOURCE_REQUIRED", int_blocker, 409)
                valid_internal += 1
                valid_internal_datasets.add(row["dataset_version_id"])
        except Exception as exc:
            msg = (
                exc.message
                if isinstance(exc, MobiusError)
                else "Product system could not be validated"
            )
            if include_internal:
                int_validation_errors.append(msg)
            if row["dataset_status"] == "published":
                pub_validation_errors.append(
                    "Pinned hash mismatch for a published product system"
                    if msg.startswith("Pinned hash mismatch")
                    else "Published product system failed readiness checks"
                )
    return {
        "valid_published": valid_published,
        "valid_internal": valid_internal,
        "valid_published_datasets": valid_published_datasets,
        "valid_internal_datasets": valid_internal_datasets,
        "pub_validation_errors": pub_validation_errors,
        "int_validation_errors": int_validation_errors,
    }


def supported_methods(adapter: Any) -> set[str] | None:
    """Methods this adapter can solve, or None when it does not declare factor sets."""
    if getattr(adapter, "synthetic", False):
        return None
    approved = getattr(adapter, "approved_factor_sets", None)
    research = getattr(adapter, "research_factor_sets", None)
    if approved is None and research is None:
        return None
    return {*getattr(adapter, "approved_methods", ()), *(approved or {}), *(research or {})}


def active_characterisation_sets(
    *,
    allow_internal_educational_use: bool,
    allow_research_characterisation: bool,
    adapter: Any | None = None,
    research_loader: Any | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Resolve active (approved_sets, opt_in_research_sets) consistently across all callers.

    Preserves strict approved-only production gating while respecting test monkeypatches
    of ``execution.load_characterisation`` and ``health.load_research_characterisation``.
    """
    if getattr(adapter, "synthetic", False):
        return {}, {}
    approved_sets = load_characterisation()
    adapter_research = getattr(adapter, "research_factor_sets", None)
    research_opt_in = bool(
        allow_internal_educational_use
        and (
            allow_research_characterisation
            or (isinstance(adapter_research, dict) and adapter_research)
        )
    )
    if not research_opt_in:
        return approved_sets, {}

    try:
        all_with_proposed = load_characterisation(include_research=True)
    except TypeError:
        all_with_proposed = approved_sets
    proposed_and_res = {
        name: cfg for name, cfg in all_with_proposed.items() if name not in approved_sets
    }
    res_loader = research_loader if research_loader is not None else load_research_characterisation
    explicit_research = res_loader()
    research_sets: dict[str, dict[str, Any]] = {**proposed_and_res, **explicit_research}
    if isinstance(adapter_research, dict):
        research_sets.update(adapter_research)
    return approved_sets, research_sets


def resolve_snapshot(
    db: Connection,
    variant_id: UUID,
    scenario: Scenario,
    adapter: CalculationAdapter,
    *,
    allow_internal_educational_use: bool = False,
    allow_research_characterisation: bool = False,
    internal_auth_denied: bool = False,
) -> tuple[UUID, dict[str, Any]]:
    row = (
        db.execute(
            text("""
            SELECT v.id, v.dataset_version_id, v.subcategory_code, v.powertrain_code,
                   v.model, v.variant, v.make, v.model_year, v.sub_type,
                   v.use_profile, v.kerb_weight_kg, v.source_id AS vehicle_source_id,
                   vl.may_store_values AS vehicle_store,
                   vl.may_transform_values AS vehicle_transform,
                   vl.may_redistribute_values AS vehicle_value_disclosure,
                   s.functional_unit, d.label, d.status, d.is_synthetic,
                   d.research_reference_only,
                   ps.engine, ps.engine_version, ps.model_ref,
                   ps.model_content_sha256, ps.boundary,
                   ps.characterisation, ps.synthetic AS model_synthetic
            FROM mobius.vehicle_variant v
            JOIN mobius.subcategory s ON s.code = v.subcategory_code
            JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
            LEFT JOIN mobius.vehicle_product_system ps ON ps.variant_id = v.id
            LEFT JOIN mobius.source vs ON vs.id = v.source_id
            LEFT JOIN mobius.licence vl ON vl.id = vs.licence_id
            WHERE v.id = :id
        """),
            {"id": variant_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise MobiusError("NOT_AVAILABLE", "Variant does not exist", 404)
    if row["label"] != scenario.dataset_version:
        raise MobiusError("VERSION_MISMATCH", "Scenario and variant versions differ", 409)
    if row["research_reference_only"]:
        raise MobiusError(
            "SOURCE_REQUIRED", "Reference-only dataset cannot be used for calculation", 409
        )
    synthetic = bool(row["is_synthetic"])
    if synthetic != adapter.synthetic:
        raise MobiusError("SOURCE_REQUIRED", "Dataset is not eligible for this engine", 409)
    if (
        not synthetic
        and not allow_internal_educational_use
        and not db.execute(
            text("SELECT mobius.public_dataset_allowed(:id)"), {"id": row["dataset_version_id"]}
        ).scalar_one()
    ):
        if internal_auth_denied:
            raise MobiusError(
                "INTERNAL_ACCESS_DENIED",
                _INTERNAL_AUTH_MSG,
                403,
            )
        raise MobiusError("SOURCE_REQUIRED", "Dataset is not eligible for this engine", 409)
    if (
        not synthetic
        and allow_internal_educational_use
        and row["status"] not in {"published", "draft"}
    ):
        raise MobiusError("SOURCE_REQUIRED", "Dataset is not eligible for this engine", 409)
    require_consistent_composition(db, variant_id)
    if str(row["model_ref"] or "").startswith(MODEL_PREFIX):
        return resolve_aggregate_snapshot(
            db,
            variant_id,
            scenario,
            dict(row),
            engine_kind=adapter.kind,
            engine_version=adapter.version,
            research_allowed=allow_internal_educational_use and allow_research_characterisation,
            api_version=__version__,
            quality_version=QUALITY_ATTRIBUTION_VERSION,
        )
    eff_mode: ValidationMode = scenario.validation_mode or get_settings().default_validation_mode
    validation_warnings: list[dict[str, Any]] = []
    superseded_eco_codes: set[str] = set()
    if not synthetic:
        if eff_mode in {"HACKATHON", "RESEARCH"}:
            mode_specs = fetch_variant_specifications(
                db, variant_id=variant_id, dataset_status=str(row["status"])
            )
            if eff_mode == "HACKATHON" and allow_internal_educational_use:
                pt_code = str(row["powertrain_code"])
                eco_spec_code = (
                    "energy_consumption_wh_per_km"
                    if pt_code == "BEV"
                    else (
                        "arai_fuel_efficiency_km_per_kg"
                        if pt_code in {"CNG", "FCEV"}
                        else "arai_fuel_efficiency_kmpl"
                    )
                )
                eco_aliases = set(
                    ESSENTIAL_SPEC_ALIASES.get(
                        "energy_consumption_wh_per_km"
                        if pt_code == "BEV"
                        else "arai_fuel_efficiency_kmpl",
                        (eco_spec_code,),
                    )
                ) | {eco_spec_code}
                resolved_pre, _ = SpecificationResolutionService.resolve_candidates(
                    [
                        {
                            **dict(s),
                            "dataset_version": str(row["label"]),
                            "is_synthetic": False,
                            "source_document_id": "registered"
                            if s.get("has_source_document")
                            else None,
                        }
                        for s in mode_specs
                    ],
                    mode="HACKATHON",
                    redact_restricted=False,
                )
                has_valid_eco = any(
                    c in resolved_pre and resolved_pre[c].calculation_eligible.get("HACKATHON")
                    for c in eco_aliases
                )
                cohort_key = cohort_for_variant(str(row["subcategory_code"]), pt_code)
                if not has_valid_eco:
                    cp = None
                    if cohort_key is not None:
                        cohort_param_code = (
                            f"research-ceew-2025-{cohort_key}-"
                            f"{pt_code.lower().replace('_', '-')}-economy"
                        )
                        cp = (
                            db.execute(
                                text("""
                                    SELECT p.base_value, p.unit_symbol, p.source_id, p.locator,
                                           s.citation_key, l.may_store_values,
                                           l.may_transform_values, l.may_redistribute_values
                                    FROM mobius.parameter p
                                    JOIN mobius.source s ON s.id = p.source_id
                                    JOIN mobius.licence l ON l.id = s.licence_id
                                    WHERE p.dataset_version_id = :dv AND p.code = :code
                                      AND p.verification = 'verified'
                                      AND l.may_store_values AND l.may_transform_values
                                      AND NULLIF(TRIM(p.locator), '') IS NOT NULL
                                """),
                                {"dv": row["dataset_version_id"], "code": cohort_param_code},
                            )
                            .mappings()
                            .first()
                        )
                    if (
                        cp is None
                        and pt_code == "FCEV"
                        and str(row["subcategory_code"]).startswith("CAR_")
                    ):
                        cp = (
                            db.execute(
                                text("""
                                    SELECT p.base_value, p.unit_symbol, p.source_id, p.locator,
                                           s.citation_key, l.may_store_values,
                                           l.may_transform_values, l.may_redistribute_values
                                    FROM mobius.parameter p
                                    JOIN mobius.source s ON s.id = p.source_id
                                    JOIN mobius.licence l ON l.id = s.licence_id
                                    WHERE p.dataset_version_id = :dv
                                      AND p.code = 'research-canonical-mirai-2024-us-xle-economy'
                                      AND p.verification = 'verified'
                                      AND l.may_store_values AND l.may_transform_values
                                      AND NULLIF(TRIM(p.locator), '') IS NOT NULL
                                """),
                                {"dv": row["dataset_version_id"]},
                            )
                            .mappings()
                            .first()
                        )
                    if cp is not None and float(cp["base_value"]) > 0:
                        val = (
                            1000.0 / float(cp["base_value"])
                            if pt_code == "BEV"
                            else float(cp["base_value"])
                        )
                        unit_sym = "Wh/km" if pt_code == "BEV" else str(cp["unit_symbol"])
                        superseded_eco_codes.update(
                            str(s["code"]) for s in mode_specs if str(s["code"]) in eco_aliases
                        )
                        mode_specs = [
                            s for s in mode_specs if str(s["code"]) not in superseded_eco_codes
                        ]
                        mode_specs.append(
                            {
                                "code": eco_spec_code,
                                "value": val,
                                "unit_symbol": unit_sym,
                                "source_id": cp["source_id"],
                                "locator": cp["locator"],
                                "citation_key": cp["citation_key"],
                                "may_store_values": cp["may_store_values"],
                                "may_transform_values": cp["may_transform_values"],
                                "may_redistribute_values": cp["may_redistribute_values"],
                                "evidence_class": "estimated",
                                "evidence_grade": "historical_literature_proxy",
                                "source_observation_status": "source_observation_verified",
                                "derivation_status": "derivation_verified",
                                "legacy_classification_exempt": False,
                                "is_exact_oem_verified": False,
                                "is_internal_permitted": True,
                                "has_source_document": True,
                                "quality": {
                                    "verification": "verified",
                                    "estimation_basis": "estimated",
                                    "spec_grade": "historical_literature_proxy",
                                },
                            }
                        )
            req_specs = db.execute(
                text(
                    "SELECT required_specifications FROM mobius.category_profile_production "
                    "WHERE subcategory_code = :sub AND powertrain_code = :pt"
                ),
                {"sub": row["subcategory_code"], "pt": row["powertrain_code"]},
            ).scalar_one_or_none()
            if req_specs is None and not (
                row["subcategory_code"] == "CAR_COMPACT_SUV"
                and row["powertrain_code"] in ("ICE_PETROL", "BEV")
            ):
                req_specs = db.execute(
                    text(
                        "SELECT required_specifications FROM mobius.category_profile "
                        "WHERE subcategory_code = :sub AND powertrain_code = :pt"
                    ),
                    {"sub": row["subcategory_code"], "pt": row["powertrain_code"]},
                ).scalar_one_or_none()
            bal_row = (
                db.execute(
                    text("""
                        SELECT composition_row_count, rel_error
                        FROM mobius.v_composition_balance
                        WHERE variant_id = :vid
                    """),
                    {"vid": variant_id},
                )
                .mappings()
                .first()
            )
            mass_ok = bool(
                bal_row is not None
                and int(bal_row["composition_row_count"] or 0) > 0
                and bal_row["rel_error"] is not None
                and float(bal_row["rel_error"]) <= 0.03
            )
            bv_count = db.execute(
                text("SELECT count(*) FROM mobius.boundary_violations(:dv)"),
                {"dv": row["dataset_version_id"]},
            ).scalar_one()
            raw_req_specs = list(req_specs or ())
            if row["powertrain_code"] in {"CNG", "FCEV"}:
                raw_req_specs = [
                    "arai_fuel_efficiency_km_per_kg" if c == "arai_fuel_efficiency_kmpl" else c
                    for c in raw_req_specs
                ]
            mode_ok, mode_findings = validate_variant_for_mode(
                dataset_version=str(row["label"]),
                variant_id=str(variant_id),
                powertrain_code=str(row["powertrain_code"]),
                specs=[
                    {
                        **dict(s),
                        "dataset_version": str(row["label"]),
                        "is_synthetic": False,
                        "source_document_id": "registered"
                        if s.get("has_source_document")
                        else None,
                    }
                    for s in mode_specs
                ],
                has_product_system=row["model_ref"] is not None,
                has_compatible_product_system=(
                    row["engine"] == adapter.kind
                    and row["engine_version"] == adapter.version
                    and bool(row["model_synthetic"]) == synthetic
                ),
                unresolved_composition=has_unresolved_composition(db, variant_id),
                mass_balance_ok=mass_ok,
                boundary_ok=int(bv_count or 0) == 0,
                mandatory_codes=raw_req_specs,
                mode=eff_mode,
                is_synthetic=False,
                redact_restricted=not allow_internal_educational_use,
                require_battery_capacity_as_essential=bool(synthetic or row["model_ref"] is None),
            )
            if not mode_ok:
                first_err = next((f for f in mode_findings if f.severity == "ERROR"), None)
                raise MobiusError(
                    "SOURCE_REQUIRED",
                    first_err.message if first_err else "Vehicle evidence failed validation",
                    409,
                )
            validation_warnings = [
                f.as_dict() for f in mode_findings if f.severity in {"WARNING", "INFO"}
            ]
        else:
            req_err, _ = check_variant_required_specs(
                db,
                variant_id=variant_id,
                dataset_version_id=row["dataset_version_id"],
                subcategory_code=str(row["subcategory_code"]),
                powertrain_code=str(row["powertrain_code"]),
                kerb_weight_kg=row["kerb_weight_kg"],
                dataset_status=str(row["status"]),
                internal_mode=bool(allow_internal_educational_use),
            )
            if req_err is not None:
                raise MobiusError("SOURCE_REQUIRED", req_err, 409)
    if not synthetic and (
        row["vehicle_source_id"] is None
        or row["vehicle_store"] is not True
        or row["vehicle_transform"] is not True
    ):
        raise MobiusError(
            "SOURCE_REQUIRED",
            "Vehicle source does not permit internal storage and transformation",
            409,
        )
    if (
        not synthetic
        and not allow_internal_educational_use
        and row["vehicle_value_disclosure"] is not True
    ):
        if internal_auth_denied:
            raise MobiusError(
                "INTERNAL_ACCESS_DENIED",
                _INTERNAL_AUTH_MSG,
                403,
            )
        raise MobiusError(
            "SOURCE_REQUIRED", "Vehicle source does not permit numerical disclosure", 409
        )
    if row["model_ref"] is None:
        raise MobiusError("SOURCE_REQUIRED", "No validated product system is linked", 409)
    if row["model_content_sha256"] is None:
        raise MobiusError("SOURCE_REQUIRED", "Product-system content hash is missing", 409)
    if row["engine"] != adapter.kind or row["engine_version"] != adapter.version:
        raise MobiusError("VERSION_MISMATCH", "Pinned engine identity or version unavailable", 409)
    if bool(row["model_synthetic"]) != synthetic:
        raise MobiusError("VERSION_MISMATCH", "Product-system provenance mismatch", 409)
    product_system: dict[str, Any] | None = None
    factor_set: dict[str, Any] | None = None
    closure_nonredistributable = False
    if not synthetic:
        product_system = load_product_system(db, row["dataset_version_id"], row["model_ref"])
        if model_content_hash(product_system) != row["model_content_sha256"]:
            raise MobiusError("VERSION_MISMATCH", "Product system changed since it was pinned", 409)
        closure_prov = product_system.get("closure_provenance", {})
        if closure_prov.get("placeholder_processes"):
            raise MobiusError(
                "SOURCE_REQUIRED",
                "Product system contains placeholder processes: "
                + ", ".join(closure_prov["placeholder_processes"]),
                409,
            )
        if closure_prov.get("unverified_processes"):
            raise MobiusError(
                "SOURCE_REQUIRED",
                "Product system contains unverified processes: "
                + ", ".join(closure_prov["unverified_processes"]),
                409,
            )
        if closure_prov.get("unsourced_elementary"):
            raise MobiusError(
                "SOURCE_REQUIRED",
                "Product system contains unsourced elementary exchanges",
                409,
            )
        closure_nonredistributable = _enforce_product_system_licences(
            product_system,
            allow_internal_educational_use=allow_internal_educational_use,
        )
        factor_sets, research_sets = active_characterisation_sets(
            allow_internal_educational_use=allow_internal_educational_use,
            allow_research_characterisation=allow_research_characterisation,
            adapter=adapter,
        )
        factor_set = factor_sets.get(row["characterisation"])
        if factor_set is None and research_sets:
            factor_set = research_sets.get(row["characterisation"])
        check_characterisation(product_system, factor_set, row["characterisation"])
    boundary_problem = db.execute(
        text("SELECT problem FROM mobius.boundary_violations(:version) LIMIT 1"),
        {"version": row["dataset_version_id"]},
    ).scalar_one_or_none()
    if boundary_problem is not None:
        raise MobiusError("BOUNDARY_MISMATCH", "Dataset has incompatible process boundaries", 409)
    if scenario.battery_replacement:
        raise MobiusError("SOURCE_REQUIRED", "Battery replacement inventory is unavailable", 409)
    if scenario.cell_country != "IN":
        raise MobiusError(
            "SOURCE_REQUIRED", "Cell manufacturing country inventory is unavailable", 409
        )
    if scenario.occupancy != 1:
        raise MobiusError("SOURCE_REQUIRED", "Occupancy scaling is unavailable", 409)
    if (
        scenario.grid_scenario in {"switch_to_renewables", "high_ambition"}
        and row["powertrain_code"] in {"BEV", "PHEV"}
        and not (eff_mode == "HACKATHON" and (allow_internal_educational_use or synthetic))
    ):
        raise MobiusError(
            "SOURCE_REQUIRED", "Evidence-backed annual grid trajectory is unavailable", 409
        )
    required = db.execute(
        text("""
            SELECT required_parameters FROM mobius.category_profile_production
            WHERE NOT :synthetic AND subcategory_code = :sub AND powertrain_code = :powertrain
            UNION ALL
            SELECT required_parameters FROM mobius.category_profile
            WHERE :synthetic AND subcategory_code = :sub AND powertrain_code = :powertrain
            UNION ALL
            SELECT required_parameters FROM mobius.category_profile
            WHERE NOT :synthetic AND subcategory_code = :sub AND powertrain_code = :powertrain
              AND NOT (subcategory_code = 'CAR_COMPACT_SUV'
                       AND powertrain_code IN ('ICE_PETROL','BEV'))
              AND NOT EXISTS (SELECT 1 FROM mobius.category_profile_production prod
                              WHERE prod.subcategory_code = :sub
                                AND prod.powertrain_code = :powertrain)
        """),
        {
            "sub": row["subcategory_code"],
            "powertrain": row["powertrain_code"],
            "synthetic": synthetic,
        },
    ).scalar_one_or_none()
    if required is None:
        raise MobiusError("SOURCE_REQUIRED", "Category parameter profile is missing", 409)
    # Older city-bus and sedan profiles name hydrogen inputs differently from the engine.
    normalized_required = normalize_required_parameters(
        required, row["powertrain_code"], synthetic=synthetic
    )
    legacy_hydrogen_profile = normalized_required != list(required)
    required = normalized_required
    # Lifetime is shared by the pair and its sourced range drives sensitivity.
    applicable_parameters = set(required) | {"lifetime_km"}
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
            WHERE p.dataset_version_id = :version
        """),
            {"version": row["dataset_version_id"]},
        )
        .mappings()
        .all()
    )
    use_scoped = should_use_scoped_resolution(
        param_rows,
        canonical_enabled=is_canonical_release_enabled(),
        synthetic=synthetic,
    )
    scoped_provenance: dict[str, dict[str, Any]] = {}
    if use_scoped:
        pre_specs = fetch_variant_specifications(
            db, variant_id=variant_id, dataset_status=str(row["status"])
        )
        try:
            indexed, scoped_warnings, scoped_provenance = resolve_scoped_parameters(
                raw_parameters=param_rows,
                vehicle_identity=(str(row["make"]), str(row["model"]), str(row["variant"])),
                variant_specs=pre_specs,
                powertrain_code=str(row["powertrain_code"]),
                subcategory_code=str(row["subcategory_code"]),
                validation_mode=scenario.validation_mode or "HACKATHON",
                allow_internal_educational_use=bool(allow_internal_educational_use),
                user_assumptions=scenario.user_assumptions,
                hydrogen_pathway=scenario.hydrogen_pathway,
            )
        except ValueError as exc:
            raise MobiusError("SOURCE_REQUIRED", str(exc), 409) from exc
        validation_warnings.extend(scoped_warnings)
        if row["powertrain_code"] == "FCEV":
            hydrogen = indexed.get("h2_wtt_kg_co2e_per_kg")
            if (
                hydrogen is None or hydrogen.get("locator") in {None, "", "research_99_coverage"}
            ) and "h2_wtt_kg_co2e_per_kg" not in scenario.user_assumptions:
                india_h2 = sorted(
                    str(r["code"])
                    for r in param_rows
                    if str(r["code"]).startswith("research-canonical-h2-india-")
                )
                partial_h2 = sorted(
                    str(r["code"])
                    for r in param_rows
                    if str(r["code"]).startswith("research-canonical-h2-us-")
                )
                extra_parts = []
                if india_h2:
                    extra_parts.append(
                        " Select an explicit hydrogen_pathway ('grey', 'blue', or 'green' "
                        "where supported) or supply h2_wtt_kg_co2e_per_kg via user_assumptions."
                    )
                if partial_h2:
                    extra_parts.append(
                        f" Only partial US WTG/delivery references exist "
                        f"({', '.join(partial_h2)}); WTG factors are not complete WTT pathways "
                        "and are never summed automatically."
                    )
                raise MobiusError(
                    "SOURCE_REQUIRED",
                    "Hydrogen WTT pathway evidence is missing for a fresh FCEV calculation; "
                    "India green hydrogen threshold is not a full WTT factor."
                    + "".join(extra_parts),
                    409,
                )
    else:
        try:
            canonical_rows = [canonical_parameter(dict(item)) for item in param_rows]
        except ValueError as exc:
            raise MobiusError("SOURCE_REQUIRED", str(exc), 409) from exc
        if len({item["code"] for item in canonical_rows}) != len(canonical_rows):
            raise MobiusError("SOURCE_REQUIRED", "Ambiguous parameter aliases", 409)
        indexed = {item["code"]: item for item in canonical_rows}
        if legacy_hydrogen_profile:
            hydrogen = indexed.get("h2_wtt_kg_co2e_per_kg")
            if hydrogen is None or hydrogen.get("locator") in {None, "", "research_99_coverage"}:
                raise MobiusError(
                    "SOURCE_REQUIRED",
                    "Hydrogen WTT pathway evidence is missing for a fresh FCEV calculation",
                    409,
                )
    try:
        validate_powertrain_parameter_units(row["powertrain_code"], indexed)
    except ValueError as exc:
        raise MobiusError("SOURCE_REQUIRED", str(exc), 409) from exc
    if "grid_ef" not in indexed:
        grid_rows = (
            db.execute(
                text("""
                    SELECT e.amount AS base_value, u.symbol AS mass_unit,
                           ref_unit.symbol AS energy_unit, p.reference_period,
                           p.source_type, p.verification, p.origin,
                           p.transformation, p.estimation_basis, p.publication_status,
                           es.source_id, es.locator, sd.sha256 AS document_sha256,
                           s.citation_key, s.title, s.publisher, s.edition,
                           l.code AS licence_code, l.may_store_values,
                           l.may_transform_values, l.may_redistribute_values
                    FROM mobius.process p
                    JOIN mobius.exchange e ON e.process_id = p.id
                      AND e.is_elementary AND e.flow_code = 'co2_fossil_air'
                    JOIN mobius.unit u ON u.id = e.unit_id
                    JOIN mobius.exchange ref ON ref.process_id = p.id AND ref.is_reference
                    JOIN mobius.unit ref_unit ON ref_unit.id = ref.unit_id
                    JOIN mobius.exchange_source es ON es.exchange_id = e.id AND es.role = 'primary'
                    JOIN mobius.source s ON s.id = es.source_id
                    JOIN mobius.licence l ON l.id = s.licence_id
                    LEFT JOIN mobius.source_document sd ON sd.id = es.source_document_id
                    WHERE p.dataset_version_id = :version
                      AND p.code = 'grid-cea-v22-fy2025-26'
                """),
                {"version": row["dataset_version_id"]},
            )
            .mappings()
            .all()
        )
        if len(grid_rows) == 1:
            grid_row = dict(grid_rows[0])
            if grid_row["mass_unit"] != "kg" or grid_row["energy_unit"] != "kWh":
                raise MobiusError("SOURCE_REQUIRED", "Unsupported grid factor unit", 409)
            indexed["grid_ef"] = {
                **grid_row,
                "code": "grid_ef",
                "original_code": "grid-cea-v22-fy2025-26",
                "description": "CEA FY2025-26 grid emission factor",
                "unit_symbol": "kg CO2/kWh",
                "low_value": None,
                "high_value": None,
            }
    # Every code that is a parameter somewhere: in this dataset or in any category profile.
    known_codes = set(indexed) | set(
        db.execute(
            text(
                "SELECT DISTINCT unnest(required_parameters) FROM mobius.category_profile "
                "UNION SELECT DISTINCT unnest(required_parameters) "
                "FROM mobius.category_profile_production"
            )
        ).scalars()
    )
    scenario_dict = scenario.model_dump(mode="json", exclude_none=True)
    fb_mode, fb_consumed_codes, _ = resolve_fuel_boundary_contract(
        powertrain_code=row["powertrain_code"],
        scenario=scenario_dict,
        indexed_parameters=indexed,
        effective_parameters={code: float(item["base_value"]) for code, item in indexed.items()},
        synthetic=synthetic,
        allow_internal_research=allow_internal_educational_use,
    )
    dataset_indexed = dict(indexed)
    active_bound_map = FULL_CHAIN_BOUND_PARAMETERS if fb_mode != "legacy_ttw" else BOUND_PARAMETERS
    if fb_mode != "legacy_ttw":
        pt_full_codes = set(active_bound_map.get(row["powertrain_code"], ()))
        applicable_parameters |= fb_consumed_codes & pt_full_codes
    opt_sens_codes = (
        set(dataset_indexed) & set(OPTIONAL_SENSITIVITY_PARAMETERS) if not synthetic else set()
    )
    applicable_parameters |= opt_sens_codes

    # Keep unrelated dataset factors out of the snapshot and permission check.
    # Record any dataset parameter known for this powertrain's synthetic/legacy profile that
    # the production model does not consume so tornado sensitivity can explain its exclusion.
    unapplied_model_codes = sorted(
        (
            set(indexed) & {"battery_ef"}
            if not synthetic and row["powertrain_code"] == "BEV"
            else set()
        )
        - set(active_bound_map.get(row["powertrain_code"], ()))
    )
    # An explicit user assumption substitutes for the source value and its range.
    indexed = {
        code: item
        for code, item in indexed.items()
        if code in applicable_parameters and code not in scenario.user_assumptions
    }
    parameters = {code: float(item["base_value"]) for code, item in indexed.items()}
    # A pair shares one scenario, so its overrides can name the other powertrain's parameters
    # (an EV efficiency on the petrol run). Those don't apply to this vehicle and are ignored;
    # a code that is not a parameter at all or is unsupported on this powertrain (such as
    # standalone battery_ef on a production BEV) is refused.
    unknown = set(scenario.overrides) - set(required) - known_codes
    if unknown:
        raise MobiusError(
            "VALIDATION_ERROR", "Unknown parameter overrides", 422, {"codes": sorted(unknown)}
        )
    if not synthetic:
        bound_for_powertrain = (
            set(active_bound_map.get(row["powertrain_code"], ())) | opt_sens_codes
        )
        other_powertrain_bound = {
            code
            for pt, codes in active_bound_map.items()
            if pt != row["powertrain_code"]
            for code in codes
        }
        unsupported_same_vehicle = {
            code
            for code in scenario.overrides
            if code not in (applicable_parameters & bound_for_powertrain)
            and code not in other_powertrain_bound
        }
        if unsupported_same_vehicle:
            raise MobiusError(
                "VALIDATION_ERROR",
                "Override parameter is not consumed by this production model",
                422,
                {"codes": sorted(unsupported_same_vehicle)},
            )
    gaps = []
    for code in required:
        if code not in parameters and code not in scenario.user_assumptions:
            gaps.append(code)
    if gaps:
        raise MobiusError(
            "SOURCE_REQUIRED", "Required parameters are missing", 409, {"codes": sorted(gaps)}
        )
    applied = {
        code: value for code, value in scenario.overrides.items() if code in applicable_parameters
    }
    outside_range = []
    for code, value in applied.items():
        item = indexed.get(code)
        if item is not None:
            low, high = item["low_value"], item["high_value"]
            if (low is not None and value < low) or (high is not None and value > high):
                outside_range.append(code)
    if outside_range:
        rejected = sorted(outside_range)
        raise MobiusError(
            "VALIDATION_ERROR",
            "Override outside source range",
            422,
            {"code": rejected[0], "codes": rejected},
        )
    for code, value in applied.items():
        item = indexed.get(code)
        if item is None and code not in scenario.user_assumptions:
            raise MobiusError(
                "SOURCE_REQUIRED", "Missing parameter needs user assumption", 409, {"code": code}
            )
        parameters[code] = value
    for code, value in parameters.items():
        if (
            not isfinite(value)
            or (code in {"eta_batt", "fe_test", "ncv", "density"} and value <= 0)
            or (code in {"eta_chg", "k_rw"} and not 0 < value <= 1)
            or (code == "uf_ev" and not 0 <= value <= 1)
            or (code == "cast_al_recycled_share" and not 0 <= value <= 1)
            or (code == "lambda_td" and not 0 <= value < 1)
            or (code in {"grid_ef", "battery_ef", "ef_fuel", "h2_wtt_kg_co2e_per_kg"} and value < 0)
        ):
            raise MobiusError(
                "VALIDATION_ERROR", "Invalid effective parameter", 422, {"code": code}
            )
    specs = fetch_variant_specifications(
        db, variant_id=variant_id, dataset_status=str(row["status"])
    )
    if not synthetic and eff_mode in {"HACKATHON", "RESEARCH"}:
        pt_code_eff = str(row["powertrain_code"])
        eco_group = (
            "energy_consumption_wh_per_km" if pt_code_eff == "BEV" else "arai_fuel_efficiency_kmpl"
        )
        eco_consumed = (
            set(ESSENTIAL_SPEC_ALIASES.get(eco_group, ()))
            | {
                "energy_consumption_wh_per_km",
                "arai_fuel_efficiency_kmpl",
                "arai_fuel_efficiency_km_per_kg",
            }
        ) - superseded_eco_codes
        consumed_codes = {
            "kerb_weight_kg",
            "materials_kg_co2e",
            "components_kg_co2e",
            "assembly_kg_co2e",
            "distribution_kg_co2e",
            "maintenance_kg_per_km",
            "eol_kg_co2e",
            "eol_credit_kg_co2e",
        } | eco_consumed
        if row["model_ref"] is None:
            consumed_codes |= {"battery_kwh", "battery_capacity_kwh"}
        specs = [item for item in specs if str(item["code"]) in consumed_codes]
    specifications = {item["code"]: float(item["value"]) for item in specs}
    if any(not isfinite(value) for value in specifications.values()):
        raise MobiusError("VALIDATION_ERROR", "Non-finite vehicle specification", 422)
    if any(
        (code == "battery_kwh" and value <= 0)
        or (code == "eol_credit_kg_co2e" and value > 0)
        or (code.endswith("kg_co2e") and code != "eol_credit_kg_co2e" and value < 0)
        or (code == "maintenance_kg_per_km" and value < 0)
        for code, value in specifications.items()
    ):
        raise MobiusError("VALIDATION_ERROR", "Invalid physical vehicle specification", 422)
    if not specs and (synthetic or eff_mode == "PUBLICATION"):
        raise MobiusError("SOURCE_REQUIRED", "Vehicle specifications are missing", 409)
    if not synthetic and eff_mode == "PUBLICATION":
        for spec_row in specs:
            q: dict[str, Any] = spec_row["quality"] if isinstance(spec_row["quality"], dict) else {}
            if spec_row["source_id"] is None or not spec_row["locator"] or not q:
                raise MobiusError(
                    "SOURCE_REQUIRED", "Vehicle specifications need verified sources", 409
                )
            is_exact_oem = bool(spec_row["is_exact_oem_verified"])
            is_permitted_research_est = bool(
                allow_internal_educational_use and spec_row["is_internal_permitted"]
            )
            if not is_exact_oem and not is_permitted_research_est:
                raise MobiusError(
                    "SOURCE_REQUIRED",
                    f"Vehicle specification {spec_row['code']} requires exact verified OEM "
                    "evidence",
                    409,
                )
    kerb = row["kerb_weight_kg"]
    composition_mass = db.execute(
        text("SELECT composition_kg FROM mobius.v_composition_balance WHERE variant_id = :id"),
        {"id": variant_id},
    ).scalar_one_or_none()
    if kerb is None or composition_mass is None or abs(composition_mass - kerb) > 0.03 * kerb:
        raise MobiusError("SOURCE_REQUIRED", "Vehicle composition fails mass balance", 409)
    if not synthetic:
        unlinked = db.execute(
            text(
                "SELECT count(*) FROM mobius.vehicle_composition "
                "WHERE variant_id = :id AND (source_id IS NULL OR locator IS NULL)"
            ),
            {"id": variant_id},
        ).scalar_one()
        if unlinked:
            raise MobiusError("SOURCE_REQUIRED", "Vehicle composition needs source links", 409)
    composition_rows = (
        db.execute(
            text("""
                SELECT c.component, c.material_process_id, p.code AS process_code,
                       c.mass_kg, c.mass_low_kg, c.mass_high_kg, c.basis,
                       c.origin, c.method_note, c.source_id, c.locator
                FROM mobius.vehicle_composition c
                JOIN mobius.process p ON p.id = c.material_process_id
                WHERE c.variant_id = :id ORDER BY c.component, p.code
            """),
            {"id": variant_id},
        )
        .mappings()
        .all()
    )
    if any(not isfinite(float(item["mass_kg"])) for item in composition_rows):
        raise MobiusError("VALIDATION_ERROR", "Non-finite composition mass", 422)
    composition = [
        {
            **dict(item),
            "material_process_id": str(item["material_process_id"]),
            "source_id": str(item["source_id"]) if item["source_id"] else None,
        }
        for item in composition_rows
    ]
    process_rows = (
        db.execute(
            text("""
                SELECT p.id AS process_id, p.code AS process_code, p.stage,
                       p.boundary, p.gas_basis, p.gwp_set, p.geography,
                       p.reference_period, p.import_basis, p.source_type,
                       p.verification, p.origin, p.transformation,
                       p.estimation_basis, p.publication_status,
                       x.id AS exchange_id, x.direction, x.flow_code,
                       x.amount, u.symbol AS unit, x.provider_id,
                       x.is_cutoff, x.required_boundary_tag,
                       es.source_id, es.locator, sd.sha256 AS document_sha256
                FROM mobius.process p
                LEFT JOIN mobius.exchange x ON x.process_id = p.id
                LEFT JOIN mobius.unit u ON u.id = x.unit_id
                LEFT JOIN mobius.exchange_source es ON es.exchange_id = x.id
                  AND es.role = 'primary'
                LEFT JOIN mobius.source_document sd ON sd.id = es.source_document_id
                WHERE p.id IN (
                    SELECT material_process_id FROM mobius.vehicle_composition
                    WHERE variant_id = :id
                    UNION
                    SELECT id FROM mobius.process
                    WHERE dataset_version_id = :version
                      AND code = 'grid-cea-v22-fy2025-26'
                      AND :powertrain = 'BEV'
                ) ORDER BY p.code, x.id
            """),
            {
                "id": variant_id,
                "version": row["dataset_version_id"],
                "powertrain": row["powertrain_code"],
            },
        )
        .mappings()
        .all()
    )
    if any(
        item["amount"] is not None and not isfinite(float(item["amount"])) for item in process_rows
    ):
        raise MobiusError("VALIDATION_ERROR", "Non-finite process exchange", 422)
    process_inputs = [
        {
            **dict(item),
            **{
                field: str(item[field]) if item[field] is not None else None
                for field in ("process_id", "exchange_id", "provider_id", "source_id")
            },
        }
        for item in process_rows
    ]
    source_ids = {item["source_id"] for item in indexed.values() if item["source_id"] is not None}
    for rows in (specs, composition_rows, process_rows):
        source_ids.update(item["source_id"] for item in rows if item["source_id"] is not None)
    source_documents = (
        db.execute(
            text("""
                SELECT sd.source_id, sd.sha256
                FROM mobius.source_document sd
                WHERE sd.source_id = ANY(:source_ids)
                ORDER BY sd.source_id, sd.sha256
            """),
            {"source_ids": list(source_ids)},
        )
        .mappings()
        .all()
    )
    any_nonredistributable = closure_nonredistributable or (
        not synthetic and row["vehicle_value_disclosure"] is not True
    )
    if not synthetic:
        permissions = (
            db.execute(
                text("""
                SELECT count(*) AS found,
                       bool_and(l.may_store_values AND l.may_transform_values) AS can_use,
                       bool_and(l.may_redistribute_values) AS can_disclose
                FROM mobius.source s JOIN mobius.licence l ON l.id = s.licence_id
                WHERE s.id = ANY(:source_ids)
            """),
                {"source_ids": list(source_ids)},
            )
            .mappings()
            .one()
        )
        if source_ids and (
            permissions["found"] != len(source_ids) or permissions["can_use"] is not True
        ):
            raise MobiusError(
                "SOURCE_REQUIRED",
                "Source licence does not permit internal calculation and transformation",
                409,
            )
        if source_ids and permissions["can_disclose"] is not True:
            any_nonredistributable = True
            if not allow_internal_educational_use:
                if internal_auth_denied:
                    raise MobiusError(
                        "INTERNAL_ACCESS_DENIED",
                        _INTERNAL_AUTH_MSG,
                        403,
                    )
                raise MobiusError(
                    "SOURCE_REQUIRED",
                    "Source licence does not permit this calculation and display",
                    409,
                )
    source_refs = {
        code: {
            "id": str(item["source_id"]),
            "citation_key": item["citation_key"],
            "title": item["title"],
            "publisher": item["publisher"],
            "edition": item["edition"],
            "locator": item["locator"] or "",
            "licence_code": item["licence_code"],
        }
        for code, item in indexed.items()
        if item["source_id"] is not None
    }
    stage_spec_codes = {
        "materials": "materials_kg_co2e",
        "components": "components_kg_co2e",
        "assembly": "assembly_kg_co2e",
        "distribution": "distribution_kg_co2e",
        "maintenance": "maintenance_kg_per_km",
        "end_of_life": "eol_kg_co2e",
    }
    spec_index = {item["code"]: item for item in specs}
    spec_sources = {
        code: {
            "id": str(item["source_id"]),
            "citation_key": item["citation_key"],
            "title": item["title"],
            "publisher": item["publisher"],
            "edition": item["edition"],
            "locator": item["locator"] or "",
            "licence_code": item["licence_code"],
        }
        for code, item in spec_index.items()
        if item["source_id"] is not None
    }
    quality_by_stage = {
        stage: spec_index[code]["quality"]
        for stage, code in stage_spec_codes.items()
        if code in spec_index
    }
    if "use" not in quality_by_stage:
        use_quality = _aggregate_use_phase_quality(
            indexed, row["powertrain_code"], set(scenario.user_assumptions)
        )
        if use_quality is not None:
            quality_by_stage["use"] = use_quality
    parameter_defs = {
        code: {
            "base": float(item["base_value"]),
            "low": item["low_value"],
            "high": item["high_value"],
            "label": item["description"],
            "unit": item["unit_symbol"],
            "source_id": str(item["source_id"]) if item["source_id"] else None,
            "locator": item["locator"],
            "original_code": item["original_code"],
            "effective_code": code,
            "original_unit_symbol": item.get("original_unit_symbol", item["unit_symbol"]),
            "conversion_expression": item.get("conversion_expression"),
            "resolution_tier": item.get("resolution_tier"),
            "applicability": item.get("applicability"),
            "reference_period": item["reference_period"],
            "verification": item["verification"],
            "publication_status": item["publication_status"],
            "source_permissions": {
                "store": item.get("may_store_values"),
                "transform": item.get("may_transform_values"),
                "display": item.get("may_redistribute_values"),
            },
        }
        for code, item in indexed.items()
    }
    specification_metadata = {
        item["code"]: {
            "evidence_class": item["evidence_class"],
            "evidence_grade": item["evidence_grade"],
            "source_observation_status": item["source_observation_status"],
            "derivation_status": item["derivation_status"],
            "verification": (
                item["quality"].get("verification") if isinstance(item["quality"], dict) else None
            ),
            "estimation_basis": (
                item["quality"].get("estimation_basis")
                if isinstance(item["quality"], dict)
                else None
            ),
            "is_exact_oem_spec": (
                item["quality"].get("is_exact_oem_spec")
                if isinstance(item["quality"], dict)
                else None
            ),
            "spec_grade": (
                item["quality"].get("spec_grade") if isinstance(item["quality"], dict) else None
            ),
            "citation_key": item["citation_key"],
            "locator": item["locator"] or "",
        }
        for item in specs
    }
    snapshot = {
        "dataset_version_id": str(row["dataset_version_id"]),
        "dataset_version": row["label"],
        "variant_id": str(variant_id),
        "variant": {
            "powertrain_code": row["powertrain_code"],
            "subcategory_code": row["subcategory_code"],
            "functional_unit": row["functional_unit"],
            "model": row["model"],
            "variant": row["variant"],
            "make": row["make"],
            "model_year": row["model_year"],
            "sub_type": row["sub_type"],
            "use_profile": row["use_profile"],
            "kerb_weight_kg": row["kerb_weight_kg"],
        },
        "scenario": scenario_dict,
        "parameters": parameters,
        # Production runs list only what the calculation reads, so sensitivity never varies
        # a parameter that cannot move the result.
        "applicable_parameter_codes": sorted(
            applicable_parameters
            if synthetic
            else (
                applicable_parameters
                & (set(active_bound_map.get(row["powertrain_code"], ())) | opt_sens_codes)
            )
        ),
        "excluded_parameter_codes": unapplied_model_codes,
        "specifications": specifications,
        "specification_units": {item["code"]: item["unit_symbol"] for item in specs},
        "specification_metadata": specification_metadata,
        "composition": composition,
        "process_inputs": process_inputs,
        "source_documents": [
            {"source_id": str(item["source_id"]), "sha256": item["sha256"]}
            for item in source_documents
        ],
        "quality": quality_by_stage.get("assembly", specs[0]["quality"]),
        "quality_by_stage": quality_by_stage,
        "source_refs": source_refs,
        "spec_sources": spec_sources,
        "parameter_defs": parameter_defs,
        "model_ref": row["model_ref"],
        "model_content_sha256": row["model_content_sha256"],
        "boundary": row["boundary"],
        "characterisation": row["characterisation"],
        "synthetic": synthetic,
        "validation_mode": eff_mode,
        "validation_warnings": validation_warnings,
        "grid_trajectory": {
            "version": GRID_TRAJECTORY_VERSION,
            "grid_scenario": scenario.grid_scenario,
            "annual_decline_rate": GRID_DECLINE_RATES.get(scenario.grid_scenario, 0.0),
            "illustrative": (
                row["powertrain_code"] in {"BEV", "PHEV"}
                and scenario.grid_scenario in {"switch_to_renewables", "high_ambition"}
            ),
            "applies_to_powertrain": row["powertrain_code"] in {"BEV", "PHEV"},
        },
        "disclosure_scope": (
            "public"
            if (synthetic or (row["status"] == "published" and not any_nonredistributable))
            else "internal_educational"
        ),
        "versions": {
            "mobius-api": __version__,
            "engine": adapter.version,
            "quality_attribution": QUALITY_ATTRIBUTION_VERSION,
        },
    }
    if row["powertrain_code"] == "FCEV":
        if "h2_wtt_kg_co2e_per_kg" in scoped_provenance:
            snapshot["hydrogen_pathway_provenance"] = scoped_provenance["h2_wtt_kg_co2e_per_kg"]
        elif "h2_wtt_kg_co2e_per_kg" in scenario.user_assumptions:
            snapshot["hydrogen_pathway_provenance"] = {
                "hydrogen_pathway": "user_assumed",
                "effective_code": "h2_wtt_kg_co2e_per_kg",
                "resolution_tier": "user_assumption",
            }
    if product_system is not None:
        if "cast_al_recycled_share" in parameters:
            wrought_al_kg = sum(
                float(item["mass_kg"])
                for item in composition_rows
                if item["component"] == "wrought_aluminium"
            )
            cast_al_kg = sum(
                float(item["mass_kg"])
                for item in composition_rows
                if item["component"] == "cast_aluminium"
            )
            snapshot["material_composition_summary"] = {
                "wrought_aluminium_kg": wrought_al_kg,
                "cast_aluminium_kg": cast_al_kg,
            }
        snapshot["product_system"] = {
            **product_system,
            "model_content_sha256": row["model_content_sha256"],
        }
        snapshot["characterisation_set"] = factor_set
        if factor_set is not None:
            snapshot["characterisation_sha256"] = snapshot_hash(factor_set)
    full_eff_params = {
        **{code: float(item["base_value"]) for code, item in dataset_indexed.items()},
        **parameters,
    }
    _, _, finalized_contract = resolve_fuel_boundary_contract(
        powertrain_code=row["powertrain_code"],
        scenario=scenario_dict,
        indexed_parameters=dataset_indexed,
        effective_parameters=full_eff_params,
        product_system=snapshot.get("product_system"),
        process_inputs=process_inputs,
        characterisation_set=factor_set,
        synthetic=synthetic,
        allow_internal_research=allow_internal_educational_use,
    )
    snapshot["fuel_boundary_contract"] = finalized_contract
    return row["dataset_version_id"], snapshot


INTERNAL_SESSION_COOKIE = "mobius_internal_session"


def internal_session_cookie_value(token: str) -> str:
    """Derive deterministic HMAC token for HttpOnly browser session cookie."""
    return hmac.new(
        token.encode("utf-8"), b"mobius-internal-session-v1", hashlib.sha256
    ).hexdigest()


def internal_access_authorized(request: Request | None, execution: "ExecutionService") -> bool:
    """Authorize internal educational access via explicit token, HttpOnly session, or loopback."""
    if not getattr(execution, "allow_internal_educational_use", False):
        return False
    token = getattr(execution, "internal_access_token", None)
    if token:
        if request is None:
            return False
        supplied = request.headers.get("x-mobius-internal-token") or ""
        if not supplied:
            auth = request.headers.get("authorization") or ""
            if auth.lower().startswith("bearer "):
                supplied = auth[7:].strip()
        if supplied and hmac.compare_digest(supplied.encode(), token.encode()):
            return True
        cookie_val = request.cookies.get(INTERNAL_SESSION_COOKIE) or ""
        expected_cookie = internal_session_cookie_value(token)
        return bool(cookie_val) and hmac.compare_digest(
            cookie_val.encode(), expected_cookie.encode()
        )
    if get_settings().env == "prod":
        return False
    if request is None:
        return True
    # Reject proxied requests attempting to reach local-only internal endpoints remotely
    for proxy_hdr in ("x-forwarded-for", "x-real-ip", "forwarded"):
        if request.headers.get(proxy_hdr):
            return False
    client_host = request.client.host if request.client else ""
    return client_host in {"127.0.0.1", "::1", "localhost", "testclient"}


def enforce_internal_auth_state(
    request: Request | None, execution: "ExecutionService"
) -> tuple[bool, bool]:
    """Return (allowed_for_request, server_enabled_but_request_denied)."""
    server_enabled = bool(getattr(execution, "allow_internal_educational_use", False))
    if not server_enabled:
        return False, False
    authorized = internal_access_authorized(request, execution)
    return authorized, (not authorized)


_RECOVERED_LFP_PROCESS = re.compile(
    r"(?:stage-proxy-[0-9a-f]{32}-)?lfp-eol-recovered-materials-verma-2026"
)
_RECOVERED_LFP_FLOWS = frozenset(
    {
        "lfp-hydrometallurgy-output-graphite",
        "lfp-hydrometallurgy-output-lithium-carbonate-crude",
        "lfp-pretreatment-output-aluminium",
        "lfp-pretreatment-output-copper",
        "lfp-pretreatment-output-steel",
    }
)


def _is_tracked_recovered_output(process_code: str, flow_code: str) -> bool:
    """Recognize the exact reviewed recovery tracking process and its canonical clone.

    Only the five documented recovered materials qualify. Unrecovered residues,
    unknown flows, and arbitrary similarly named processes remain cut-offs.
    No avoided burden or substitution credit is granted by this classification.
    """
    return (
        _RECOVERED_LFP_PROCESS.fullmatch(process_code) is not None
        and flow_code in _RECOVERED_LFP_FLOWS
    )


def scenario_limitations_with_codes(
    snapshot: dict[str, Any],
) -> tuple[
    bool,
    Literal["illustrative_synthetic", "internal_research_scenario", "validated_production"],
    list[str],
    list[str],
]:
    """Classify snapshot and derive limitations strictly from its actual pinned evidence."""
    if aggregate := snapshot.get("aggregate_product_system"):
        notes = list(AGGREGATE_LIMITATIONS)
        if aggregate.get("source_fuel") == "Natural Gas (fossil, EU mix)":
            notes.append("The conventional three-wheeler uses the workbook's EU natural-gas proxy.")
        return True, "internal_research_scenario", ["ITF_AGGREGATE_BOUNDARY"], notes
    if snapshot.get("synthetic"):
        return (
            False,
            "illustrative_synthetic",
            ["SYNTHETIC_ILLUSTRATIVE"],
            ["Synthetic illustrative fixture; values do not describe real Indian vehicles."],
        )

    char_name = str(snapshot.get("characterisation") or "")
    factor_set = snapshot.get("characterisation_set") or {}
    scope = str(snapshot.get("disclosure_scope") or "public")
    spec_meta: dict[str, dict[str, Any]] = snapshot.get("specification_metadata") or {}
    product_system = snapshot.get("product_system") or {}
    processes: list[dict[str, Any]] = product_system.get("processes") or []
    process_inputs: list[dict[str, Any]] = snapshot.get("process_inputs") or []
    powertrain = str((snapshot.get("variant") or {}).get("powertrain_code") or "")
    scenario = snapshot.get("scenario") or {}
    params = snapshot.get("parameters") or {}

    codes: list[str] = []
    messages: list[str] = []

    def add_lim(code: str, msg: str) -> None:
        if code not in codes:
            codes.append(code)
            messages.append(msg)

    if scope == "internal_educational":
        add_lim(
            "INTERNAL_NON_REDISTRIBUTABLE",
            "Internal research scenario (non-redistributable draft): "
            "not validated for public or production ranking.",
        )

    ar6_compatible = {"IPCC-AR6-GWP100", "EF 3.1 (IPCC 2021 / AR6)"}
    non_ar6_gwp_sets: set[str] = set()
    for proc in processes:
        gwp = proc.get("gwp_set")
        if (
            proc.get("gas_basis") == "co2e"
            and gwp
            and gwp not in ar6_compatible
            and gwp != char_name
        ):
            non_ar6_gwp_sets.add(str(gwp))
    if not processes:
        for pi in process_inputs:
            gwp = pi.get("gwp_set")
            if (
                pi.get("gas_basis") == "co2e"
                and gwp
                and gwp not in ar6_compatible
                and gwp != char_name
            ):
                non_ar6_gwp_sets.add(str(gwp))
    if "RESEARCH" in char_name.upper() or factor_set.get("research_only") or non_ar6_gwp_sets:
        gwp_detail = f" ({', '.join(sorted(non_ar6_gwp_sets))})" if non_ar6_gwp_sets else ""
        add_lim(
            "MIXED_GWP_CHARACTERISATION",
            f"Uses mixed GWP100 / study-reported factors{gwp_detail} outside formal "
            "AR6 approval in characterisation.toml.",
        )

    kerb_meta = spec_meta.get("kerb_weight_kg") or {}
    if (
        kerb_meta.get("evidence_class") == "model_family_range"
        or kerb_meta.get("evidence_grade") == "model_family_range"
        or kerb_meta.get("spec_grade") == "model_family_range"
    ):
        add_lim(
            "KERB_MASS_MIDPOINT",
            "Kerb mass uses a model-family range midpoint rather than a single-trim OEM kerb mass.",
        )

    fe_meta = spec_meta.get("arai_fuel_efficiency_kmpl") or {}
    if fe_meta and (
        fe_meta.get("evidence_class") in {"estimated", "calculated"}
        or fe_meta.get("evidence_grade") == "historical_literature_proxy"
        or fe_meta.get("spec_grade") == "engineering_estimate"
        or fe_meta.get("is_exact_oem_spec") is False
    ):
        add_lim(
            "HISTORICAL_FE_PROXY",
            "Fuel efficiency uses a historical literature cohort proxy rather than an official "
            "OEM ARAI certificate.",
        )

    batt_meta = spec_meta.get("battery_pack_mass_kg") or {}
    if batt_meta and (
        batt_meta.get("evidence_class") in {"estimated", "calculated"}
        or batt_meta.get("source_observation_status") == "unpinned_external_reference"
        or batt_meta.get("is_exact_oem_spec") is False
    ):
        add_lim(
            "ESTIMATED_BATTERY_MASS",
            "EV traction battery pack mass is an engineering specific-energy derivation "
            "(external reference unpinned locally); not an OEM-declared pack mass.",
        )

    cutoff_flows: list[str] = []
    recovered_flows: list[str] = []
    maintenance_proxy = False
    ev_maintenance_proxy = False
    lfp_recycling_proxy = False

    def record_cutoff(process_code: str, flow_code: str) -> None:
        if _is_tracked_recovered_output(process_code, flow_code):
            recovered_flows.append(flow_code)
        else:
            cutoff_flows.append(flow_code)

    def is_nexon_petrol_maintenance(code: str) -> bool:
        return code == "nexon-petrol-maintenance" or bool(
            re.fullmatch(r"stage-proxy-[0-9a-f]{32}-nexon-petrol-maintenance", code)
        )

    def is_nexon_ev_maintenance(code: str) -> bool:
        return code == "nexon-ev-maintenance" or bool(
            re.fullmatch(r"stage-proxy-[0-9a-f]{32}-nexon-ev-maintenance", code)
        )

    def is_lfp_eol_process(code: str) -> bool:
        return bool(re.fullmatch(r"(?:stage-proxy-[0-9a-f]{32}-)?lfp-eol-.*-verma-2026", code))

    if processes:
        for proc in processes:
            process_code = str(proc.get("code") or "")
            maintenance_proxy |= is_nexon_petrol_maintenance(process_code)
            ev_maintenance_proxy |= is_nexon_ev_maintenance(process_code)
            lfp_recycling_proxy |= is_lfp_eol_process(process_code)
            for item in proc.get("inputs") or []:
                if item.get("cutoff"):
                    record_cutoff(
                        process_code, str(item.get("flow") or item.get("process") or "cutoff")
                    )
    else:
        for pi in process_inputs:
            process_code = str(pi.get("process_code") or "")
            maintenance_proxy |= is_nexon_petrol_maintenance(process_code)
            ev_maintenance_proxy |= is_nexon_ev_maintenance(process_code)
            lfp_recycling_proxy |= is_lfp_eol_process(process_code)
            if pi.get("is_cutoff") and pi.get("flow_code"):
                record_cutoff(process_code, str(pi["flow_code"]))
    if recovered_flows:
        add_lim(
            "RECOVERED_OUTPUT_CREDITS_WITHHELD",
            "Tracks recovered LFP recycling outputs separately; substitution credits "
            "remain withheld pending applicable quality and market evidence.",
        )
    if powertrain == "ICE_DIESEL" and (
        maintenance_proxy
        or bool(
            {"petrol-spark-plugs-cutoff", "petrol-gasoline-fuel-filter-cutoff"}.intersection(
                cutoff_flows
            )
        )
    ):
        add_lim(
            "MAINTENANCE_POWERTRAIN_MISMATCH",
            "Diesel model inherits a petrol maintenance inventory. Its service schedule, "
            "connected replacement burdens and excluded components require diesel-specific "
            "evidence. Do not treat this as a complete diesel maintenance model.",
        )
    elif powertrain in {"CNG", "HEV"} and maintenance_proxy:
        add_lim(
            "MAINTENANCE_POWERTRAIN_MISMATCH",
            f"{powertrain} model inherits a petrol maintenance proxy inventory; "
            "powertrain-specific service intervals and replacement burdens require verification.",
        )
    elif powertrain == "FCEV" and ev_maintenance_proxy:
        add_lim(
            "MAINTENANCE_POWERTRAIN_MISMATCH",
            "FCEV model inherits a BEV maintenance proxy inventory; fuel-cell balance-of-plant "
            "and hydrogen-specific service intervals require verification.",
        )
    if powertrain in {"HEV", "FCEV"} and lfp_recycling_proxy:
        add_lim(
            "BATTERY_RECYCLING_CHEMISTRY_MISMATCH",
            f"{powertrain} model uses an LFP recycling screening template; do not infer "
            "actual vehicle battery chemistry or recycling burdens from this proxy.",
        )
    if powertrain in {"BEV", "PHEV"} and scenario.get("grid_scenario") in {
        "switch_to_renewables",
        "high_ambition",
    }:
        grid_key, rate = grid_trajectory_settings(snapshot)
        name = "Switch to renewables" if grid_key == "switch_to_renewables" else "High ambition"
        label = f"{name} (-{rate:.1%}/yr)".replace(".0%/yr", "%/yr")
        add_lim(
            "ILLUSTRATIVE_GRID_TRAJECTORY",
            f"Illustrative annual grid trajectory ({label} compounded from base grid EF) "
            "is an assumption-based scenario for exploratory comparison, not a verified "
            "national grid forecast.",
        )
    if cutoff_flows:
        unique_cutoffs = sorted(set(cutoff_flows))
        add_lim(
            "MODEL_CUTOFFS",
            f"Contains explicit lifecycle cut-offs ({', '.join(unique_cutoffs)}); "
            "those flows are excluded rather than zero-filled.",
        )

    foreign_procs: list[str] = []
    if processes:
        for proc in processes:
            if (proc.get("quality") or {}).get("origin") == "foreign_or_generic":
                foreign_procs.append(str(proc["code"]))
    else:
        for pi in process_inputs:
            if pi.get("origin") == "foreign_or_generic":
                foreign_procs.append(str(pi["process_code"]))
    if foreign_procs:
        unique_foreign = sorted(set(foreign_procs))
        add_lim(
            "FOREIGN_MATERIAL_PROVIDERS",
            f"Uses foreign or generic screening/material providers ({len(unique_foreign)} "
            f"processes, e.g. {', '.join(unique_foreign[:4])}).",
        )

    if "cast_al_recycled_share" in params:
        rec_pct = float(params["cast_al_recycled_share"]) * 100.0
        prim_pct = 100.0 - rec_pct
        add_lim(
            "METHOD_LIMITED_CAST_AL_SENSITIVITY",
            f"Cast-aluminium secondary (recycled) share is set to {rec_pct:.0f}% "
            f"({prim_pct:.0f}% primary; unverified range 0%-100% secondary; wrought Al remains "
            "separately accounted); NITI aluminium GWP set is unspecified, so this sensitivity "
            "is method-limited outside strict AR6.",
        )

    fb_contract = snapshot.get("fuel_boundary_contract") or {}
    fb_mode = fb_contract.get("mode", "legacy_ttw")
    if fb_mode == "e0_full_chain_research":
        add_lim(
            "FULL_CHAIN_RESEARCH_SCENARIO",
            "Evaluated under E0 + India grid full-chain WTW research boundary (factory-fill fuel "
            "deducted from annual WTT; T&D losses applied once).",
        )
        add_lim(
            "MIXED_GWP_CHARACTERISATION",
            "Full-chain scenario combines CO2-only, AR5 (Abdul-Manan 2022, Mallapragada 2018), and "
            "AR6 (TERI 2026) factors; not formally AR6-harmonized.",
        )
        if powertrain == "BEV" and fb_contract.get("grid_ch4_coal_mining_overlap_unresolved"):
            add_lim(
                "GRID_CH4_COAL_MINING_OVERLAP_UNRESOLVED",
                "TERI 2026 grid CH4 (1.15 g/kWh, from Shet & Moholkar 2025 GREET WTT+TTW) likely "
                "overlaps Mallapragada 2018 coal-mining CH4; overlap uncertainty is explicitly "
                "disclosed pending a stack-only Indian grid CH4 source.",
            )
        if powertrain == "ICE_PETROL":
            add_lim(
                "E0_BASELINE_BENCHMARK",
                "Petrol use phase is evaluated at E0 reference benchmark; India's 2026 retail fuel "
                "is E20 (up to 20% ethanol under S.O. 860(E)).",
            )
    elif fb_mode == "e20_full_chain_research":
        add_lim(
            "FULL_CHAIN_RESEARCH_SCENARIO",
            "Evaluated under volumetric E20 + India grid full-chain WTW research boundary "
            f"(pathway: {fb_contract.get('ethanol_pathway')}).",
        )
        add_lim(
            "MIXED_GWP_CHARACTERISATION",
            "E20 full-chain scenario combines AR5, AR6, and CO2-only factors; not formally "
            "AR6-harmonized.",
        )
        if powertrain == "BEV" and fb_contract.get("grid_ch4_coal_mining_overlap_unresolved"):
            add_lim(
                "GRID_CH4_COAL_MINING_OVERLAP_UNRESOLVED",
                "TERI 2026 grid CH4 (1.15 g/kWh, from Shet & Moholkar 2025 GREET WTT+TTW) likely "
                "overlaps Mallapragada 2018 coal-mining CH4; overlap uncertainty is explicitly "
                "disclosed pending a stack-only Indian grid CH4 source.",
            )
        add_lim(
            "E20_RESEARCH_PATHWAY",
            "Volumetric ethanol blend with "
            f"{fb_contract.get('e20_fe_penalty_basis', 'e20_calibrated')} FE penalty "
            f"({float(fb_contract.get('e20_fe_penalty_e20_tuned', 0.0)) * 100:.1f}% km/L); "
            "molasses proxy only (India grain ethanol WTT unsourced; calibration unverified).",
        )
        add_lim(
            "BIOGENIC_CO2_SEPARATELY_DISCLOSED",
            "Biogenic ethanol tailpipe CO2 is disclosed separately under the IPCC net-zero "
            "convention and omitted from fossil CO2e totals.",
        )
        if fb_contract.get("ethanol_iluc_excluded"):
            add_lim(
                "ILUC_EXCLUDED_DISCLOSURE",
                "Ethanol indirect land-use change (ILUC) is set to 0 kg CO2e/L (excluded) and "
                "must be evaluated as a configurable sensitivity.",
            )
        else:
            add_lim(
                "ILUC_STRESS_SENSITIVITY_ACTIVE",
                f"Includes configurable ethanol ILUC sensitivity of "
                f"{fb_contract.get('ethanol_iluc_kg_co2e_per_l')} kg CO2e/L.",
            )
    else:
        if (
            powertrain == "ICE_PETROL"
            and not scenario.get("full_chain")
            and not params.get("ef_wtt")
        ):
            add_lim(
                "FUEL_CYCLE_BOUNDARY_ASYMMETRY",
                "Petrol use phase covers Tank-to-Wheel (TTW) combustion only (WTT applied only to "
                "initial factory tank fill), whereas EV grid electricity is generation CO2 with "
                "T&D losses; see full-chain WTW sensitivity.",
            )
        if powertrain == "ICE_PETROL" and scenario.get("blend") == "E0":
            add_lim(
                "E0_BASELINE_BENCHMARK",
                "Petrol use phase is evaluated at E0 fossil gasoline benchmark pending verified "
                "Indian sugarcane/grain ethanol WTT and ILUC lifecycle factors for E20.",
            )
        if powertrain == "FCEV":
            h2_prov = snapshot.get("hydrogen_pathway_provenance") or {}
            h2_val = params.get("h2_wtt_kg_co2e_per_kg")
            if h2_prov.get("resolution_tier") == "explicit_hydrogen_pathway":
                add_lim(
                    "HYDROGEN_PATHWAY_SCENARIO",
                    f"Evaluated using explicit modeled hydrogen WTT pathway "
                    f"'{h2_prov.get('hydrogen_pathway')}' ({h2_prov.get('original_code')} = "
                    f"{h2_val} kg CO2e/kg H2; source: {h2_prov.get('citation_key') or 'unknown'} "
                    f"{h2_prov.get('locator') or ''}; zero tailpipe CO2). Modeled scenario only; "
                    "does not represent actual pilot fuel supply measurements.",
                )
            elif "h2_wtt_kg_co2e_per_kg" in scenario.get("user_assumptions", []):
                add_lim(
                    "USER_ASSUMED_HYDROGEN_WTT",
                    f"Evaluated using user-assumed hydrogen WTT factor "
                    f"(h2_wtt_kg_co2e_per_kg = {h2_val} kg CO2e/kg H2; zero tailpipe CO2). "
                    "Modeled assumption only; does not represent actual pilot fuel supply "
                    "measurements.",
                )

    is_research = bool(
        scope == "internal_educational"
        or "RESEARCH" in char_name.upper()
        or factor_set.get("research_only")
        or any(
            code in codes
            for code in (
                "MIXED_GWP_CHARACTERISATION",
                "KERB_MASS_MIDPOINT",
                "HISTORICAL_FE_PROXY",
                "ESTIMATED_BATTERY_MASS",
                "MAINTENANCE_POWERTRAIN_MISMATCH",
                "BATTERY_RECYCLING_CHEMISTRY_MISMATCH",
                "HYDROGEN_PATHWAY_SCENARIO",
                "USER_ASSUMED_HYDROGEN_WTT",
                "ILLUSTRATIVE_GRID_TRAJECTORY",
            )
        )
    )
    if is_research:
        return True, "internal_research_scenario", codes, messages
    return False, "validated_production", [], []


def scenario_classification_for_snapshot(
    snapshot: dict[str, Any],
) -> tuple[
    bool,
    Literal["illustrative_synthetic", "internal_research_scenario", "validated_production"],
    list[str],
]:
    """Classify synthetic fixtures vs internal research scenarios vs production runs."""
    research_scenario, classification, _codes, limitations = scenario_limitations_with_codes(
        snapshot
    )
    return research_scenario, classification, limitations


def compute_inventory_completeness(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Compute structured inventory completeness and disclosure metadata from a run snapshot."""
    ps = snapshot.get("product_system") or {}
    processes = ps.get("processes") or []
    process_inputs = snapshot.get("process_inputs") or []
    stage_coverage: dict[str, dict[str, int]] = {}
    connected_flows = 0
    cutoff_flows = 0
    recovered_coproduct_flows = 0
    cutoff_codes: list[str] = []
    foreign_proxies = 0

    def _bump(stage: str, key: str) -> None:
        bucket = stage_coverage.setdefault(
            stage, {"connected": 0, "cutoff": 0, "recovered_coproduct": 0}
        )
        bucket[key] += 1

    if processes:
        for proc in processes:
            pcode = str(proc.get("code") or "")
            stage = str(proc.get("stage") or "unknown")
            if (proc.get("quality") or {}).get("origin") == "foreign_or_generic":
                foreign_proxies += 1
            for item in proc.get("inputs") or []:
                if item.get("cutoff"):
                    flow = str(item.get("flow") or item.get("process") or "cutoff")
                    if _is_tracked_recovered_output(pcode, flow):
                        recovered_coproduct_flows += 1
                        _bump(stage, "recovered_coproduct")
                    else:
                        cutoff_flows += 1
                        _bump(stage, "cutoff")
                        cutoff_codes.append(
                            str(item.get("flow") or item.get("process") or "cutoff")
                        )
                else:
                    connected_flows += 1
                    _bump(stage, "connected")
    else:
        for pi in process_inputs:
            stage = str(pi.get("stage") or "unknown")
            if pi.get("origin") == "foreign_or_generic":
                foreign_proxies += 1
            if pi.get("is_cutoff"):
                pcode = str(pi.get("process_code") or "")
                if _is_tracked_recovered_output(pcode, str(pi.get("flow_code") or "")):
                    recovered_coproduct_flows += 1
                    _bump(stage, "recovered_coproduct")
                else:
                    cutoff_flows += 1
                    _bump(stage, "cutoff")
                    if pi.get("flow_code"):
                        cutoff_codes.append(str(pi["flow_code"]))
            else:
                connected_flows += 1
                _bump(stage, "connected")

    total_flows = connected_flows + cutoff_flows + recovered_coproduct_flows
    research_scenario, _classification, _codes, _limitations = scenario_limitations_with_codes(
        snapshot
    )
    if cutoff_flows > 0 or snapshot.get("aggregate_product_system"):
        status = "PARTIAL"
    elif research_scenario or foreign_proxies > 0 or bool(snapshot.get("synthetic")):
        status = "RESEARCH_PROXY"
    else:
        status = "COMPLETE"

    warning = (
        "Partial inventory — lifecycle emissions exclude unresolved background inputs. "
        "Results are not suitable for definitive environmental comparisons."
        if status == "PARTIAL"
        else None
    )
    return {
        "status": status,
        "connected_flows": connected_flows,
        "cutoff_flows": cutoff_flows,
        "recovered_coproduct_flows": recovered_coproduct_flows,
        "total_flows": total_flows,
        "cutoff_codes": sorted(set(cutoff_codes)),
        "stage_coverage": stage_coverage,
        "breakeven_suitable": status not in ("PARTIAL", "BLOCKED"),
        "comparison_suitable": status not in ("PARTIAL", "BLOCKED"),
        "warning": warning,
    }


def merge_inventory_completeness(*items: dict[str, Any] | None) -> dict[str, Any] | None:
    """Merge EV & ICE completeness blocks conservatively for comparisons and sensitivity."""
    valid = [item for item in items if item is not None]
    if not valid:
        return None
    statuses = [str(item.get("status") or "COMPLETE") for item in valid]
    if "BLOCKED" in statuses:
        status = "BLOCKED"
    elif "PARTIAL" in statuses:
        status = "PARTIAL"
    elif "RESEARCH_PROXY" in statuses:
        status = "RESEARCH_PROXY"
    else:
        status = "COMPLETE"

    merged_stages: dict[str, dict[str, int]] = {}
    cutoff_codes: list[str] = []
    connected = 0
    cutoffs = 0
    recovered = 0
    for item in valid:
        connected += int(item.get("connected_flows") or 0)
        cutoffs += int(item.get("cutoff_flows") or 0)
        recovered += int(item.get("recovered_coproduct_flows") or 0)
        cutoff_codes.extend(str(c) for c in (item.get("cutoff_codes") or []))
        for stg, counts in (item.get("stage_coverage") or {}).items():
            dst = merged_stages.setdefault(
                stg, {"connected": 0, "cutoff": 0, "recovered_coproduct": 0}
            )
            dst["connected"] += int(counts.get("connected") or 0)
            dst["cutoff"] += int(counts.get("cutoff") or 0)
            dst["recovered_coproduct"] += int(counts.get("recovered_coproduct") or 0)

    warning = (
        "Partial inventory — lifecycle emissions exclude unresolved background inputs. "
        "Results are not suitable for definitive environmental comparisons."
        if status == "PARTIAL"
        else None
    )
    return {
        "status": status,
        "connected_flows": connected,
        "cutoff_flows": cutoffs,
        "recovered_coproduct_flows": recovered,
        "total_flows": connected + cutoffs + recovered,
        "cutoff_codes": sorted(set(cutoff_codes)),
        "stage_coverage": merged_stages,
        "breakeven_suitable": status not in ("PARTIAL", "BLOCKED"),
        "comparison_suitable": status not in ("PARTIAL", "BLOCKED"),
        "warning": warning,
    }


def build_scientific_suitability(
    snapshot: dict[str, Any],
    *,
    completeness: dict[str, Any] | None = None,
    fuel_boundary: dict[str, Any] | None = None,
    hybrid_detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify mathematical comparability vs scientific, breakeven, and publication suitability."""
    comp = completeness if completeness is not None else compute_inventory_completeness(snapshot)
    comp_status = str((comp or {}).get("status") or "COMPLETE")
    research_scenario, _classification, limitation_codes, limitations = (
        scenario_limitations_with_codes(snapshot)
    )
    disclosure_scope = str(snapshot.get("disclosure_scope") or "public")
    synthetic = bool(snapshot.get("synthetic"))
    unharmonized = list((hybrid_detail or {}).get("unharmonized_exchanges") or [])

    reasons: list[str] = []
    mathematical_comparable = comp_status != "BLOCKED"
    comparison_suitable = bool((comp or {}).get("comparison_suitable", True))
    breakeven_suitable = bool((comp or {}).get("breakeven_suitable", True))

    if comp_status == "BLOCKED":
        reasons.append("Inventory contains blocking structural errors or missing flows")
    elif comp_status == "PARTIAL":
        reasons.append("Partial inventory excludes unresolved background cut-off flows")
    if research_scenario:
        comparison_suitable = False
        breakeven_suitable = False
        reasons.extend(limitations or ["Internal research draft with mixed/unharmonized inputs"])
    if unharmonized:
        comparison_suitable = False
        breakeven_suitable = False
        reasons.append(f"Hybrid calculation contains {len(unharmonized)} unharmonized exchanges")
    if (
        fuel_boundary
        and not bool(fuel_boundary.get("wtt_boundary_complete", False))
        and str(fuel_boundary.get("mode", "")) == "legacy_ttw"
    ):
        reasons.append("Legacy TTW boundary excludes upstream WTT fuel-cycle emissions")

    publication_eligible = bool(
        not synthetic
        and not research_scenario
        and disclosure_scope == "public"
        and comp_status == "COMPLETE"
        and not unharmonized
        and "MODEL_CUTOFFS" not in limitation_codes
        and "ILLUSTRATIVE_GRID_TRAJECTORY" not in limitation_codes
    )

    if comp_status == "BLOCKED":
        status = "BLOCKED"
    elif research_scenario:
        status = "RESEARCH_ONLY"
    elif not comparison_suitable:
        status = "LIMITED_PARTIAL"
    else:
        status = "SUITABLE"

    return {
        "mathematical_comparable": mathematical_comparable,
        "comparison_suitable": comparison_suitable,
        "breakeven_suitable": breakeven_suitable,
        "publication_eligible": publication_eligible,
        "status": status,
        "reasons": list(dict.fromkeys(reasons)),
    }


def merge_scientific_suitability(
    ev_suit: dict[str, Any] | None,
    ice_suit: dict[str, Any] | None,
    *,
    comparable: bool = True,
    reasons: list[str] | tuple[str, ...] = (),
) -> dict[str, Any]:
    """Combine EV & ICE scientific suitability conservatively for a pairwise comparison."""
    items = [x for x in (ev_suit, ice_suit) if isinstance(x, dict)]
    all_reasons = list(reasons) + [r for item in items for r in (item.get("reasons") or [])]
    if not comparable:
        return {
            "mathematical_comparable": False,
            "comparison_suitable": False,
            "breakeven_suitable": False,
            "publication_eligible": False,
            "status": "INCOMPATIBLE",
            "reasons": list(dict.fromkeys(all_reasons)),
        }
    math_ok = all(bool(item.get("mathematical_comparable", True)) for item in items)
    comp_ok = all(bool(item.get("comparison_suitable", True)) for item in items)
    be_ok = all(bool(item.get("breakeven_suitable", True)) for item in items)
    pub_ok = bool(items) and all(bool(item.get("publication_eligible", False)) for item in items)
    statuses = {str(item.get("status") or "SUITABLE") for item in items}
    if "BLOCKED" in statuses or not math_ok:
        status = "BLOCKED"
    elif "RESEARCH_ONLY" in statuses:
        status = "RESEARCH_ONLY"
    elif "LIMITED_PARTIAL" in statuses or not comp_ok:
        status = "LIMITED_PARTIAL"
    else:
        status = "SUITABLE"
    return {
        "mathematical_comparable": math_ok,
        "comparison_suitable": comp_ok,
        "breakeven_suitable": be_ok,
        "publication_eligible": pub_ok,
        "status": status,
        "reasons": list(dict.fromkeys(all_reasons)),
    }


def result_method_metadata(
    snapshot: dict[str, Any], hybrid_detail: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Project the calculation's pinned method without consulting today's method registry."""
    factors = snapshot.get("characterisation_set") or {}
    hybrid = hybrid_detail or {}
    versions = dict(snapshot.get("versions") or {})
    method = (
        hybrid.get("characterisation_method")
        or snapshot.get("characterisation")
        or versions.get("method")
    )
    if not isinstance(method, str) or not method.strip():
        method = None
    approval = "unknown"
    status = "pinned" if method else "unavailable"
    edition = None
    version = hybrid.get("characterisation_method_version")
    if snapshot.get("synthetic"):
        approval = "illustrative"
        if (
            versions.get("engine") == SyntheticMatrixAdapter.version
            and snapshot.get("model_ref") == "synthetic-seven-stage-v1"
        ):
            method = "synthetic-gwp100"
            version = SyntheticMatrixAdapter.version
            status = "illustrative"
    elif method and factors.get("method") == method:
        version = version or factors.get("version")
        if factors.get("status") in {"approved", "proposed", "research"}:
            approval = factors["status"]
        if factors.get("research_only") and approval == "approved":
            approval = "research"
    if not snapshot.get("synthetic"):
        if method in {"IPCC-AR6-GWP100", "IPCC-AR6-GWP100-2021"}:
            edition = "2021"
        elif method == "IPCC-AR6-GWP100-ERRATA-2025":
            edition = "errata_2025"
    if method is not None:
        versions["method"] = method
    return {
        "versions": versions,
        "characterisation": {
            "method_id": method,
            "edition": edition,
            "version": version if method and isinstance(version, str) else None,
            "approval_status": approval,
            "status": status,
        },
    }


def build_payload(claim: Claim, calculated: Calculated) -> dict[str, Any]:
    snapshot = claim.snapshot
    result = calculated.engine_result
    raw_inputs = [
        {
            **item,
            "contribution_kind": item.get("contribution_kind", "positive"),
            "quality": {k: item["quality"][k] for k in QUALITY_FIELDS if k in item["quality"]}
            if isinstance(item.get("quality"), dict)
            else item.get("quality"),
            "share_of_total": (
                item["value"] / result.total_kg_co2e if abs(result.total_kg_co2e) > 1e-12 else 0.0
            ),
        }
        for item in calculated.inputs
    ]
    shares = quality_shares(
        raw_inputs, result.total_kg_co2e, set(snapshot["scenario"]["user_assumptions"])
    )
    pos_total = float(shares.get("positive_total_kg_co2e") or 0.0)
    inputs = [
        {
            **item,
            "share_of_positive": (
                item["value"] / pos_total if item["value"] >= 0 and pos_total > 0 else None
            ),
        }
        for item in raw_inputs
    ]
    research_scenario, classification, limitation_codes, limitations = (
        scenario_limitations_with_codes(snapshot)
    )
    completeness = compute_inventory_completeness(snapshot)
    fuel_boundary = getattr(calculated, "fuel_boundary", None)
    hybrid_detail = getattr(calculated, "hybrid_detail", None)
    suitability = build_scientific_suitability(
        snapshot,
        completeness=completeness,
        fuel_boundary=fuel_boundary,
        hybrid_detail=hybrid_detail,
    )
    payload = RunResult.model_validate(
        {
            "run_id": claim.id,
            "variant_id": snapshot["variant_id"],
            "snapshot_hash": snapshot_hash(snapshot),
            "dataset_version": snapshot["dataset_version"],
            "engine": result.engine,
            "mode": "live",
            "illustrative": snapshot["synthetic"],
            "disclosure_scope": snapshot.get("disclosure_scope", "public"),
            "research_scenario": research_scenario,
            "scenario_classification": classification,
            "limitations": limitations,
            "limitation_codes": limitation_codes,
            "validation_mode": snapshot.get("validation_mode"),
            "validation_warnings": snapshot.get("validation_warnings", []),
            "inventory_completeness": completeness,
            "scientific_suitability": suitability,
            "functional_unit": snapshot["variant"]["functional_unit"],
            "lifetime_km": snapshot["scenario"]["lifetime_km"],
            "total_kg_co2e": result.total_kg_co2e,
            "stages": [{"stage": stage, "kg_co2e": result.stages[stage]} for stage in STAGES],
            "eol_credit_kg_co2e": result.eol_credit_kg_co2e,
            "fixed_kg_co2e": calculated.fixed_kg_co2e,
            "per_km_kg_co2e": calculated.per_km_kg_co2e,
            "quality_shares": shares,
            "inputs": inputs,
            "scenario": snapshot["scenario"],
            **result_method_metadata(snapshot, hybrid_detail),
            "annual_use_kg_co2e": calculated.annual_use_kg_co2e,
            **({"fuel_boundary": fuel_boundary} if fuel_boundary is not None else {}),
            **({"hybrid_detail": hybrid_detail} if hybrid_detail is not None else {}),
        }
    ).model_dump(mode="json", exclude_none=True)
    return payload


@dataclass
class ExecutionService:
    engine: Engine
    adapter: CalculationAdapter
    timeout_s: float = 120
    poll_s: float = 0.1
    max_attempts: int = 1
    allow_internal_educational_use: bool = False
    allow_research_characterisation: bool = False
    internal_access_token: str | None = None
    calculation_lock: Lock = field(default_factory=Lock)
    # Resolving a snapshot holds a connection for seconds on the hosted database. Two at a time
    # leaves the rest of a small pool for the run worker, page reads and the health probe.
    snapshot_slots: BoundedSemaphore = field(default_factory=lambda: BoundedSemaphore(2))

    @classmethod
    def production(
        cls,
        database_url: str,
        timeout_s: float = 120,
        engine_kind: str = "openlca",
        *,
        allow_internal_educational_use: bool = False,
        allow_research_characterisation: bool = False,
        internal_access_token: str | None = None,
        hybrid_backend: Any = None,
        hybrid_request_builder: Any = None,
        openlca_url: str = "http://localhost:8080",
        openlca_database: str | None = None,
        openlca_server_version: str | None = None,
        openlca_impact_method_id: str | None = None,
        openlca_impact_method_name: str = "IPCC-AR6-GWP100",
        openlca_impact_category_id: str | None = None,
        hybrid_method_equivalence: "HybridMethodEquivalenceEvidence | None" = None,
        hybrid_method_equivalence_path: str | None = None,
        hybrid_desktop_parity_verified: bool = False,
        engine_retries: int = 1,
        pool_size: int | None = None,
        max_overflow: int | None = None,
    ) -> "ExecutionService":
        if engine_kind not in {"openlca", "numpy", "hybrid"}:
            raise ValueError("unsupported engine setting")
        adapter: CalculationAdapter
        factor_sets, research_factor_sets = active_characterisation_sets(
            allow_internal_educational_use=allow_internal_educational_use,
            allow_research_characterisation=allow_research_characterisation,
        )
        research_sets: dict[str, dict[str, Any]] | None = (
            research_factor_sets if research_factor_sets else None
        )
        if engine_kind == "numpy":
            adapter = ProductionNumpyAdapter(
                approved_methods=tuple(factor_sets),
                approved_factor_sets=factor_sets,
                research_factor_sets=research_sets,
            )
        elif engine_kind == "hybrid":
            from app.engine.hybrid_queue import Track3HybridQueueAdapter
            from app.engine.hybrid_runtime import (
                LiveOpenLcaHybridBackend,
                build_hybrid_request_from_snapshot,
                load_hybrid_method_equivalence,
            )

            resolved_eq = hybrid_method_equivalence
            attested_db: str | None = None
            attested_ver: str | None = None
            if hybrid_method_equivalence_path and hybrid_method_equivalence_path.strip():
                loaded_eq = load_hybrid_method_equivalence(
                    hybrid_method_equivalence_path,
                    expected_openlca_database=openlca_database,
                    expected_desktop_version=openlca_server_version,
                    expected_impact_method_id=openlca_impact_method_id,
                    expected_impact_category_id=openlca_impact_category_id,
                )
                if loaded_eq is not None:
                    resolved_eq, attested_db, attested_ver = loaded_eq
            backend = (
                hybrid_backend
                if hybrid_backend is not None
                else LiveOpenLcaHybridBackend(
                    openlca_url=openlca_url,
                    openlca_database=openlca_database,
                    openlca_server_version=openlca_server_version,
                    impact_method_id=openlca_impact_method_id,
                    impact_method_name=openlca_impact_method_name,
                    impact_category_id=openlca_impact_category_id,
                    method_equivalence=resolved_eq,
                    attested_openlca_database=attested_db,
                    attested_desktop_version=attested_ver,
                    desktop_parity_verified=hybrid_desktop_parity_verified,
                    timeout_s=timeout_s,
                    retries=engine_retries if engine_retries in {0, 1} else 1,
                )
            )
            req_builder = (
                hybrid_request_builder
                if hybrid_request_builder is not None
                else (
                    lambda snap: build_hybrid_request_from_snapshot(
                        snap,
                        active_database_name=openlca_database,
                        active_desktop_version=openlca_server_version,
                        impact_method_id=openlca_impact_method_id,
                        impact_method_name=openlca_impact_method_name,
                        impact_category_id=openlca_impact_category_id,
                    )
                )
            )
            adapter = Track3HybridQueueAdapter(
                approved_methods=tuple(factor_sets),
                approved_factor_sets=factor_sets,
                research_factor_sets=research_sets,
                hybrid_backend=backend,
                request_builder=req_builder,
                desktop_parity_verified=hybrid_desktop_parity_verified,
            )
        else:
            adapter = ProductionAdapter(kind="openlca-ipc")
        pool: dict[str, int] = {}
        if pool_size is not None:
            pool["pool_size"] = pool_size
        if max_overflow is not None:
            pool["max_overflow"] = max_overflow
        return cls(
            create_engine(database_url, pool_pre_ping=True, **pool),
            adapter,
            timeout_s,
            allow_internal_educational_use=allow_internal_educational_use,
            allow_research_characterisation=allow_research_characterisation,
            internal_access_token=internal_access_token,
        )

    @contextmanager
    def db(self) -> Iterator[Connection]:
        with self.engine.connect() as connection:
            yield connection

    @contextmanager
    def calculation_guard(self) -> Iterator[None]:
        """Serialize sensitivity with all workers using the same database."""
        with self.engine.connect() as guard:
            guard.execute(text("SELECT pg_advisory_lock(835329071)"))
            try:
                with self.calculation_lock:
                    yield
            finally:
                guard.execute(text("SELECT pg_advisory_unlock(835329071)"))

    def process_once(self) -> bool:
        # One engine execution per database across API processes; the session
        # advisory lock releases on crash or connection loss.
        with self.engine.connect() as guard:
            if not guard.execute(text("SELECT pg_try_advisory_lock(835329071) ")).scalar_one():
                return False
            try:
                # The lock is session-scoped. Use the same connection for the
                # short queue transactions and keep it out of a transaction
                # while the calculation runs.
                guard.commit()
                with self.calculation_lock:
                    return self._process_once_locked(guard)
            finally:
                guard.execute(text("SELECT pg_advisory_unlock(835329071)"))

    def _process_once_locked(self, db: Connection) -> bool:
        with db.begin():
            recover_stale(db, self.max_attempts)
            claim = claim_next(
                db,
                self.timeout_s + 10,
                self.adapter.kind,
                self.adapter.synthetic,
                supported_methods(self.adapter),
            )
        if claim is None:
            return False
        log.info(
            "run claimed id=%s attempt=%s hash=%s engine=%s",
            claim.id,
            claim.attempt,
            snapshot_hash(claim.snapshot),
            self.adapter.kind,
        )
        try:
            if bool(claim.snapshot.get("synthetic")) != self.adapter.synthetic:
                raise CalculationError("VERSION_MISMATCH", "Pinned engine mode unavailable")
            if claim.snapshot["versions"]["engine"] != self.adapter.version:
                raise CalculationError("VERSION_MISMATCH", "Pinned engine version unavailable")
            snapshot_qa = claim.snapshot.get("versions", {}).get("quality_attribution")
            if snapshot_qa is not None and snapshot_qa != QUALITY_ATTRIBUTION_VERSION:
                raise CalculationError(
                    "VERSION_MISMATCH",
                    "Pinned quality-attribution semantics unavailable",
                )
            calculated = calculate_isolated(self.adapter, claim.snapshot, self.timeout_s)
            payload = build_payload(claim, calculated)
            with db.begin():
                succeed(db, claim, calculated.engine_result, payload["quality_shares"], payload)
            log.info("run succeeded id=%s", claim.id)
        except CalculationError as exc:
            with db.begin():
                if exc.code == "ENGINE_TIMEOUT" and claim.attempt < self.max_attempts:
                    retry(db, claim)
                else:
                    fail(db, claim, exc.code, exc.message)
            log.warning("run failed id=%s code=%s", claim.id, exc.code)
        except Exception as exc:
            with db.begin():
                fail(db, claim, "ENGINE_ERROR", "Calculation or persistence failed")
            log.error("run failed id=%s code=ENGINE_ERROR type=%s", claim.id, type(exc).__name__)
        return True

    async def loop(self, stop: asyncio.Event) -> None:
        delay = self.poll_s
        while not stop.is_set():
            try:
                worked = await asyncio.to_thread(self.process_once)
            except Exception as exc:
                log.error("worker polling failed type=%s", type(exc).__name__)
                delay = min(max(delay * 2, 1.0), 10.0)
            else:
                delay = self.poll_s
                if worked:
                    continue
            try:
                await asyncio.wait_for(stop.wait(), timeout=delay)
            except TimeoutError:
                continue


def get_execution(request: Request) -> ExecutionService:
    return cast(ExecutionService, request.app.state.execution)
