"""Liveness and dependency reachability."""

import os
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import Engine, create_engine, text

from app import __version__
from app import execution as execution_module
from app.config import get_settings
from app.errors import MobiusError
from app.execution import ExecutionService, get_execution, internal_access_authorized
from app.production_model import (
    check_characterisation,
    load_product_system,
    load_research_characterisation,
    model_content_hash,
)

router = APIRouter(tags=["health"])


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    database: bool
    engine: str
    engine_reachable: bool
    engine_transport_reachable: bool = False
    adapter_available: bool = False
    engine_version_compatible: bool = False
    product_system_available: bool = False
    production_executable: bool = False
    synthetic_executable: bool = False
    engine_installed: bool = False
    method_approved: bool = False
    research_characterisation_enabled: bool = False
    database_accessible: bool = False
    published_dataset_available: bool = False
    pinned_product_system_available: bool = False
    valid_product_systems_available: bool = False
    internal_calculation_configured: bool = False
    internal_access_authorized: bool = False
    internal_calculation_executable: bool = False
    # Why a real (non-synthetic) run cannot run yet, in plain words; empty when it can.
    production_blockers: list[str] = []
    internal_blockers: list[str] = []


def _db_ok(engine_obj: Engine, url: str) -> bool:
    try:
        with engine_obj.connect() as conn:
            conn.execute(text("SELECT 1"))
        if (
            os.environ.get("MOBIUS_DATABASE_URL")
            and engine_obj.url.render_as_string(hide_password=False) != url
        ):
            probe = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 2})
            try:
                with probe.connect() as conn:
                    conn.execute(text("SELECT 1"))
            finally:
                probe.dispose()
        return True
    except Exception:
        return False


def _data_status(
    engine_obj: Engine,
    engine: str,
    version: str,
    *,
    approved_sets: dict[str, dict[str, Any]],
    research_sets: dict[str, dict[str, Any]],
    include_internal: bool,
) -> tuple[bool, bool, bool, list[str], list[str]]:
    """Inspect published/pinned production readiness and authorized internal research readiness."""
    try:
        with engine_obj.connect() as conn:
            published = conn.execute(
                text(
                    "SELECT count(*) FROM mobius.dataset_version "
                    "WHERE status = 'published' AND NOT is_synthetic "
                    "AND NOT research_reference_only"
                )
            ).scalar_one()
            rows = (
                conn.execute(
                    text("""
                        SELECT ps.variant_id, ps.model_ref, ps.model_content_sha256,
                               ps.characterisation, v.dataset_version_id,
                               d.status AS dataset_status
                        FROM mobius.vehicle_product_system ps
                        JOIN mobius.vehicle_variant v ON v.id = ps.variant_id
                        JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
                        WHERE (d.status = 'published' OR (:include_internal AND d.status = 'draft'))
                          AND NOT d.is_synthetic
                          AND NOT d.research_reference_only AND NOT ps.synthetic
                          AND ps.engine::text = :engine AND ps.engine_version = :version
                          AND ps.model_content_sha256 IS NOT NULL
                    """),
                    {"engine": engine, "version": version, "include_internal": include_internal},
                )
                .mappings()
                .all()
            )
            valid_published = 0
            valid_internal = 0
            pub_validation_errors: list[str] = []
            int_validation_errors: list[str] = []
            for row in rows:
                try:
                    loaded = load_product_system(conn, row["dataset_version_id"], row["model_ref"])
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
                            f"Product system {row['model_ref']} has unverified or "
                            "placeholder provenance",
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
                                f"Product system {row['model_ref']} source forbids public "
                                "redistribution",
                                409,
                            )
                    method_name = row["characterisation"]
                    if row["dataset_status"] == "published":
                        if approved_sets:
                            check_characterisation(
                                loaded, approved_sets.get(method_name), method_name
                            )
                        valid_published += 1
                    if include_internal:
                        usable_sets = {**research_sets, **approved_sets}
                        if usable_sets:
                            check_characterisation(
                                loaded, usable_sets.get(method_name), method_name
                            )
                        valid_internal += 1
                except Exception as exc:
                    msg = (
                        exc.message
                        if isinstance(exc, MobiusError)
                        else f"Invalid product system {row['model_ref']}: {exc}"
                    )
                    if include_internal:
                        int_validation_errors.append(msg)
                    if row["dataset_status"] == "published":
                        pub_validation_errors.append(msg)
    except Exception:
        db_err = ["The database cannot be read"]
        return False, False, False, db_err, (db_err if include_internal else [])
    pub_blockers = []
    if not published:
        pub_blockers.append("No dataset version is published")
    if not valid_published:
        pub_blockers.append(
            f"No vehicle in a published dataset has a valid pinned product system for "
            f"{engine} {version}"
        )
        pub_blockers.extend(pub_validation_errors[:3])
    int_blockers: list[str] = []
    if include_internal and not valid_internal:
        int_blockers.append(
            f"No non-synthetic vehicle has a valid pinned product system for {engine} {version}"
        )
        int_blockers.extend(int_validation_errors[:3])
    return bool(published), bool(valid_published), bool(valid_internal), pub_blockers, int_blockers


@router.get("/health", response_model=Health)
def health(
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
) -> Health:
    settings = get_settings()
    db = _db_ok(execution.engine, settings.database_url)
    readiness = execution.adapter.readiness()
    engine_installed = readiness.adapter_available and readiness.version_compatible
    approved_sets = (
        execution_module.load_characterisation() if not execution.adapter.synthetic else {}
    )
    method_approved = bool(approved_sets) if not execution.adapter.synthetic else False
    internal_configured = bool(getattr(execution, "allow_internal_educational_use", False))
    if internal_configured:
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
        response.headers["Vary"] = "Cookie, Authorization, X-Mobius-Internal-Token"
    internal_auth_ok = internal_access_authorized(request, execution)
    research_char_configured = bool(
        getattr(execution, "allow_research_characterisation", False)
        or getattr(execution.adapter, "research_factor_sets", None)
    )
    research_sets = (
        (
            getattr(execution.adapter, "research_factor_sets", None)
            or load_research_characterisation()
        )
        if (
            not execution.adapter.synthetic
            and internal_configured
            and internal_auth_ok
            and research_char_configured
        )
        else {}
    )
    published_ok = False
    pinned_ok = False
    pinned_internal_ok = False
    blockers: list[str] = []
    internal_blockers: list[str] = []
    if not execution.adapter.synthetic:
        blockers = [*readiness.blockers]
        if not method_approved and (
            "No characterisation method is approved in api/app/engine/characterisation.toml"
            not in blockers
        ):
            msg = "No characterisation method is approved in api/app/engine/characterisation.toml"
            blockers.append(msg)

        if not internal_configured:
            internal_blockers.append("Internal research is disabled on this deployment")
        elif not internal_auth_ok:
            internal_blockers = ["Restricted datasets require an authorized internal session"]
        else:
            if not readiness.adapter_available or not readiness.version_compatible:
                internal_blockers.extend(readiness.blockers)
            if not method_approved and not research_sets:
                internal_blockers.append(
                    "No approved or opt-in research characterisation method is enabled"
                )

        if db:
            published_ok, pinned_ok, pinned_internal_ok, data_pub_blockers, data_int_blockers = (
                _data_status(
                    execution.engine,
                    execution.adapter.kind,
                    execution.adapter.version,
                    approved_sets=approved_sets,
                    research_sets=research_sets,
                    include_internal=internal_configured and internal_auth_ok,
                )
            )
            blockers += data_pub_blockers
            if internal_configured and internal_auth_ok:
                internal_blockers += data_int_blockers
        else:
            blockers.append("The database cannot be read")
            if internal_configured and internal_auth_ok:
                internal_blockers.append("The database cannot be read")

    prod_exec = bool(
        not execution.adapter.synthetic
        and db
        and readiness.production_executable
        and method_approved
        and published_ok
        and pinned_ok
        and not blockers
    )
    internal_exec = bool(
        not execution.adapter.synthetic
        and internal_configured
        and internal_auth_ok
        and db
        and readiness.adapter_available
        and readiness.version_compatible
        and (method_approved or bool(research_sets))
        and pinned_internal_ok
        and not internal_blockers
    )
    product_system_ok = (
        readiness.product_system_available
        if execution.adapter.synthetic
        else (db and readiness.product_system_available and pinned_ok)
    )
    reachable = readiness.synthetic_executable or prod_exec
    return Health(
        status="ok" if db and reachable else "degraded",
        version=__version__,
        database=db,
        engine=execution.adapter.kind,
        engine_reachable=reachable,
        engine_transport_reachable=readiness.transport_reachable,
        adapter_available=readiness.adapter_available,
        engine_version_compatible=readiness.version_compatible,
        product_system_available=product_system_ok,
        production_executable=prod_exec,
        synthetic_executable=readiness.synthetic_executable,
        engine_installed=engine_installed,
        method_approved=method_approved,
        research_characterisation_enabled=bool(research_sets),
        database_accessible=db,
        published_dataset_available=published_ok,
        pinned_product_system_available=pinned_ok,
        valid_product_systems_available=pinned_ok,
        internal_calculation_configured=internal_configured,
        internal_access_authorized=internal_auth_ok,
        internal_calculation_executable=internal_exec,
        production_blockers=blockers,
        internal_blockers=internal_blockers,
    )
