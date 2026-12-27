"""Liveness and dependency reachability."""

import os
from time import monotonic
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import QueuePool

from app import __version__
from app import execution as execution_module
from app.config import get_settings
from app.execution import (
    ExecutionService,
    active_characterisation_sets,
    get_execution,
    internal_access_authorized,
)
from app.production_model import load_research_characterisation as load_research_characterisation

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
        if os.environ.get("MOBIUS_DATABASE_URL") and engine_obj.url != make_url(url):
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
                text("SELECT count(*) FROM mobius.v_public_dataset_catalogue")
            ).scalar_one()
            summary = execution_module.evaluate_pinned_variants(
                conn,
                engine_kind=engine,
                engine_version=version,
                approved_sets=approved_sets,
                research_sets=research_sets,
                include_internal=include_internal,
                first_valid_only=True,
            )
            valid_published = summary["valid_published"]
            valid_internal = summary["valid_internal"]
            pub_validation_errors = summary["pub_validation_errors"]
            int_validation_errors = summary["int_validation_errors"]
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


# How long a full pool may count as ready after the last successful check.
READY_BUSY_SECONDS = 120.0
_last_ready = float("-inf")


def _pool_full(engine_obj: Engine) -> bool:
    pool = getattr(engine_obj, "pool", None)
    if not isinstance(pool, QueuePool):
        return False
    limit = pool.size() + max(pool._max_overflow, 0)
    return pool._max_overflow >= 0 and pool.checkedout() >= limit


@router.get("/readyz", response_class=Response, include_in_schema=False)
def ready(execution: Annotated[ExecutionService, Depends(get_execution)]) -> Response:
    """Ready when the database answers. A full pool that answered recently is busy, not down:
    queueing the probe behind slow reads made the host restart a working server."""
    global _last_ready
    if _pool_full(execution.engine) and monotonic() - _last_ready < READY_BUSY_SECONDS:
        return Response(status_code=204, headers={"Cache-Control": "no-store"})
    try:
        with execution.db() as db:
            db.execute(text("SELECT id FROM mobius.dataset_version LIMIT 0"))
    except Exception:
        return Response(status_code=503, headers={"Cache-Control": "no-store"})
    _last_ready = monotonic()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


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
    approved_sets, research_sets = active_characterisation_sets(
        allow_internal_educational_use=bool(internal_configured and internal_auth_ok),
        allow_research_characterisation=research_char_configured,
        adapter=execution.adapter,
        research_loader=load_research_characterisation,
    )
    method_approved = bool(approved_sets) if not execution.adapter.synthetic else False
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
