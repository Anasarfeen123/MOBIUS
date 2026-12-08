"""Liveness and dependency reachability."""

import os
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import Engine, create_engine, text

from app import __version__
from app import execution as execution_module
from app.config import get_settings
from app.errors import MobiusError
from app.execution import ExecutionService, get_execution, internal_access_authorized
from app.production_model import load_product_system, model_content_hash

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
    engine_obj: Engine, engine: str, version: str
) -> tuple[bool, bool, bool, list[str], list[str]]:
    """Inspect published/pinned production readiness and internal research readiness."""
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
                               v.dataset_version_id, d.status AS dataset_status,
                               d.research_reference_only
                        FROM mobius.vehicle_product_system ps
                        JOIN mobius.vehicle_variant v ON v.id = ps.variant_id
                        JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
                        WHERE d.status IN ('published', 'draft') AND NOT d.is_synthetic
                          AND NOT ps.synthetic
                          AND ps.engine::text = :engine AND ps.engine_version = :version
                          AND ps.model_content_sha256 IS NOT NULL
                    """),
                    {"engine": engine, "version": version},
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
                    valid_internal += 1
                    if row["dataset_status"] == "published" and not row["research_reference_only"]:
                        valid_published += 1
                except Exception as exc:
                    msg = (
                        exc.message
                        if isinstance(exc, MobiusError)
                        else f"Invalid product system {row['model_ref']}: {exc}"
                    )
                    int_validation_errors.append(msg)
                    if row["dataset_status"] == "published":
                        pub_validation_errors.append(msg)
    except Exception:
        db_err = ["The database cannot be read"]
        return False, False, False, db_err, db_err
    pub_blockers = []
    if not published:
        pub_blockers.append("No dataset version is published")
    if not valid_published:
        pub_blockers.append(
            f"No vehicle in a published dataset has a valid pinned product system for "
            f"{engine} {version}"
        )
        pub_blockers.extend(pub_validation_errors[:3])
    int_blockers = []
    if not valid_internal:
        int_blockers.append(
            f"No non-synthetic vehicle has a valid pinned product system for {engine} {version}"
        )
        int_blockers.extend(int_validation_errors[:3])
    return bool(published), bool(valid_published), bool(valid_internal), pub_blockers, int_blockers


@router.get("/health", response_model=Health)
def health(
    request: Request,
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
    internal_methods = approved_sets
    if internal_configured and not execution.adapter.synthetic:
        internal_methods = execution_module.load_characterisation(include_research=True)
    internal_auth_ok = internal_access_authorized(request, execution)
    published_ok = False
    pinned_ok = False
    pinned_internal_ok = False
    blockers: list[str] = []
    internal_blockers: list[str] = []
    if not execution.adapter.synthetic:
        blockers = [*readiness.blockers]
        internal_blockers = [*readiness.blockers]
        if not method_approved:
            msg = "No characterisation method is approved in api/app/engine/characterisation.toml"
            blockers.append(msg)
        if not internal_methods:
            internal_blockers.append(
                "No approved or explicitly enabled research characterisation method is configured"
            )
        if db:
            published_ok, pinned_ok, pinned_internal_ok, data_pub_blockers, data_int_blockers = (
                _data_status(execution.engine, execution.adapter.kind, execution.adapter.version)
            )
            blockers += data_pub_blockers
            internal_blockers += data_int_blockers
        else:
            blockers.append("The database cannot be read")
            internal_blockers.append("The database cannot be read")
        if internal_configured and not internal_auth_ok:
            internal_blockers.append(
                "Internal educational mode requires local loopback or valid X-Mobius-Internal-Token"
            )

    prod_exec = bool(
        not execution.adapter.synthetic
        and db
        and readiness.production_executable
        and bool(internal_methods)
        and published_ok
        and pinned_ok
        and not blockers
    )
    internal_exec = bool(
        not execution.adapter.synthetic
        and internal_configured
        and internal_auth_ok
        and db
        and readiness.production_executable
        and bool(internal_methods)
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
