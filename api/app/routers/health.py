"""Liveness and dependency reachability."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import create_engine, text

from app import __version__
from app.config import get_settings
from app.execution import ExecutionService, get_execution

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
    # Why a real (non-synthetic) run cannot run yet, in plain words; empty when it can.
    production_blockers: list[str] = []


def _db_ok(url: str) -> bool:
    try:
        eng = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 2})
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def _data_blockers(url: str, engine: str, version: str) -> list[str]:
    """What the database still lacks for a real run on this engine."""
    try:
        eng = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 2})
        with eng.connect() as conn:
            published = conn.execute(
                text(
                    "SELECT count(*) FROM mobius.dataset_version "
                    "WHERE status = 'published' AND NOT is_synthetic"
                )
            ).scalar_one()
            pinned = conn.execute(
                text("""
                    SELECT count(*) FROM mobius.vehicle_product_system ps
                    JOIN mobius.vehicle_variant v ON v.id = ps.variant_id
                    JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
                    WHERE d.status = 'published' AND NOT d.is_synthetic AND NOT ps.synthetic
                      AND ps.engine::text = :engine AND ps.engine_version = :version
                      AND ps.model_content_sha256 IS NOT NULL
                """),
                {"engine": engine, "version": version},
            ).scalar_one()
    except Exception:
        return ["The database cannot be read"]
    blockers = []
    if not published:
        blockers.append("No dataset version is published")
    if not pinned:
        blockers.append(
            f"No vehicle in a published dataset has a product system pinned for {engine} {version}"
        )
    return blockers


@router.get("/health", response_model=Health)
def health(execution: Annotated[ExecutionService, Depends(get_execution)]) -> Health:
    settings = get_settings()
    db = _db_ok(settings.database_url)
    readiness = execution.adapter.readiness()
    reachable = readiness.synthetic_executable or readiness.production_executable
    blockers: list[str] = []
    if not execution.adapter.synthetic:
        blockers = [*readiness.blockers]
        if db:
            blockers += _data_blockers(
                settings.database_url, execution.adapter.kind, execution.adapter.version
            )
    return Health(
        status="ok" if db and reachable else "degraded",
        version=__version__,
        database=db,
        engine=execution.adapter.kind,
        engine_reachable=reachable,
        engine_transport_reachable=readiness.transport_reachable,
        adapter_available=readiness.adapter_available,
        engine_version_compatible=readiness.version_compatible,
        product_system_available=readiness.product_system_available,
        production_executable=readiness.production_executable,
        synthetic_executable=readiness.synthetic_executable,
        production_blockers=blockers,
    )
