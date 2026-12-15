"""Loopback-only, non-persistent screening viewer. Never mount in the public API."""

import hmac
import json
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any, Literal, cast
from uuid import UUID, uuid4

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, text
from starlette.middleware.base import RequestResponseEndpoint

from app.config import get_settings
from app.engine_adapter import CalculationError
from app.errors import MobiusError
from app.execution import (
    ExecutionService,
    build_payload,
    calculate_isolated,
    require_run_disclosure,
    resolve_snapshot,
)
from app.run_store import Claim
from app.schemas import Scenario

HOST = "127.0.0.1"
PORT = 8793
ORIGIN = f"http://{HOST}:{PORT}"
DATASET = "mobius-canonical-candidate-v1"
DATASET_ID = UUID("f6b47ad0-6039-23c3-9e78-f69b3821c3c0")
ACCEPTED_FINGERPRINT = "4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56"


class DemoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variant_id: UUID
    lifetime_km: float = Field(default=150000, gt=0, le=1000000, allow_inf_nan=False)
    years: int = Field(default=15, ge=1, le=50)
    hydrogen_pathway: Literal["green", "grey", "blue"] | None = None


@contextmanager
def read_only_connection(service: ExecutionService) -> Iterator[Connection]:
    """Require the existing low-privilege research login and read-only session."""
    with service.db() as db:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        db.execute(text("SET LOCAL default_transaction_read_only = on"))
        authorized = db.execute(
            text("""
            SELECT current_user = session_user
                AND NOT rolsuper AND NOT rolbypassrls
                AND pg_has_role(current_user, 'mobius_team_researcher', 'MEMBER')
                AND current_setting('default_transaction_read_only') = 'on'
                AND current_setting('transaction_read_only') = 'on'
            FROM pg_roles WHERE rolname = current_user
            """)
        ).scalar_one_or_none()
        if authorized is not True:
            raise HTTPException(403, "Authorized read-only research login required")
        yield db


def require_accepted_pins(pins: dict[str, str], row_count: int) -> None:
    """Match accepted identities and graph pins; not a full release digest check."""
    expected = cast(
        dict[str, str],
        json.loads(Path(__file__).with_name("internal_demo_pins.json").read_text(encoding="utf-8")),
    )
    if row_count != 100 or len(expected) != 100 or pins != expected:
        raise HTTPException(409, "Candidate vehicle identities or graph pins changed")


def catalogue(db: Connection) -> list[dict[str, Any]]:
    rows = (
        db.execute(
            text("""
            SELECT v.id, v.make, v.model, v.variant, v.powertrain_code, v.subcategory_code,
                   ps.model_content_sha256
            FROM mobius.vehicle_variant v
            JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
            JOIN mobius.vehicle_product_system ps ON ps.variant_id = v.id
            WHERE d.id = :id AND d.label = :label AND d.status = 'draft'
              AND NOT d.is_synthetic AND NOT d.research_reference_only
              AND ps.model_content_sha256 ~ '^[0-9a-f]{64}$'
            ORDER BY v.powertrain_code, v.make, v.model, v.variant, v.id
        """),
            {"id": DATASET_ID, "label": DATASET},
        )
        .mappings()
        .all()
    )
    require_accepted_pins(
        {str(row["id"]): row["model_content_sha256"] for row in rows},
        len(rows),
    )
    return [
        {key: value for key, value in row.items() if key != "model_content_sha256"} for row in rows
    ]


def create_demo(service: ExecutionService, password: str) -> FastAPI:
    """Separate app: no worker, no database writes, no export or public cache."""
    if not password or service.adapter.synthetic or service.adapter.kind != "numpy-fallback":
        raise ValueError("An authenticated non-synthetic NumPy demo is required")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    basic = HTTPBasic()

    def authorize(credentials: Annotated[HTTPBasicCredentials, Depends(basic)]) -> None:
        if credentials.username != "mobius" or not hmac.compare_digest(
            credentials.password.encode(), password.encode()
        ):
            raise HTTPException(
                401, "Internal demo login required", headers={"WWW-Authenticate": "Basic"}
            )

    @app.middleware("http")
    async def local_only(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if (
            request.client is None
            or request.client.host != HOST
            or request.headers.get("host") != f"{HOST}:{PORT}"
            or any(h in request.headers for h in ("forwarded", "x-forwarded-for", "x-real-ip"))
            or (request.method != "GET" and request.headers.get("origin") != ORIGIN)
        ):
            return Response(status_code=403, headers={"Cache-Control": "no-store"})
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        return response

    @app.get("/", dependencies=[Depends(authorize)], response_class=HTMLResponse)
    def index() -> str:
        return Path(__file__).with_name("internal_demo.html").read_text(encoding="utf-8")

    @app.get("/api/catalogue", dependencies=[Depends(authorize)])
    def vehicles() -> list[dict[str, Any]]:
        with read_only_connection(service) as db:
            return catalogue(db)

    @app.post("/api/calculate", dependencies=[Depends(authorize)])
    def calculate(body: DemoRequest) -> dict[str, Any]:
        try:
            with read_only_connection(service) as db:
                rows = catalogue(db)
                selected = next((row for row in rows if row["id"] == body.variant_id), None)
                if selected is None:
                    raise HTTPException(404, "Vehicle is outside the canonical candidate")
                if selected["powertrain_code"] == "FCEV":
                    if body.hydrogen_pathway is None:
                        raise HTTPException(422, "Select an explicit hydrogen pathway")
                    if body.hydrogen_pathway == "blue" and not selected[
                        "subcategory_code"
                    ].startswith("CAR_"):
                        raise HTTPException(422, "Blue hydrogen is not supported for this category")
                elif body.hydrogen_pathway is not None:
                    raise HTTPException(422, "Hydrogen pathway applies only to FCEVs")
                scenario = Scenario.model_validate(
                    {
                        "dataset_version": DATASET,
                        "lifetime_km": body.lifetime_km,
                        "years": body.years,
                        "grid_scenario": "constant",
                        "blend": "E0",
                        "full_chain": False,
                        "occupancy": 1,
                        "battery_replacement": 0,
                        "cell_country": "IN",
                        "validation_mode": "HACKATHON",
                        "hydrogen_pathway": body.hydrogen_pathway,
                    }
                )
                version, snapshot = resolve_snapshot(
                    db,
                    body.variant_id,
                    scenario,
                    service.adapter,
                    allow_internal_educational_use=True,
                    allow_research_characterisation=True,
                )
                if version != DATASET_ID or snapshot.get("validation_mode") != "HACKATHON":
                    raise HTTPException(409, "Unexpected dataset or validation mode")
                if snapshot.get("disclosure_scope") != "internal_educational":
                    raise HTTPException(409, "Expected internal screening disclosure")
                try:
                    require_run_disclosure(
                        db,
                        version,
                        body.variant_id,
                        allow_internal_educational_use=True,
                        snapshot=snapshot,
                        require_store=False,
                    )
                except MobiusError as exc:
                    raise HTTPException(exc.status_code, exc.message) from exc
            with service.calculation_lock:
                result = calculate_isolated(service.adapter, snapshot, service.timeout_s)
            payload = build_payload(Claim(uuid4(), uuid4(), 1, snapshot), result)
            return {
                key: payload[key]
                for key in (
                    "total_kg_co2e",
                    "stages",
                    "eol_credit_kg_co2e",
                    "functional_unit",
                    "lifetime_km",
                    "engine",
                    "limitations",
                    "limitation_codes",
                    "validation_warnings",
                    "research_scenario",
                    "scientific_suitability",
                    "fuel_boundary",
                    "snapshot_hash",
                )
                if key in payload
            }
        except (MobiusError, CalculationError) as exc:
            raise HTTPException(409, f"Screening calculation rejected: {exc.code}") from None

    return app


def main() -> None:
    settings = get_settings()
    if settings.canonical_release_enabled or settings.engine != "numpy":
        raise SystemExit("Require canonical activation disabled and NumPy engine")
    service = ExecutionService.production(
        settings.database_url,
        settings.engine_timeout_s,
        "numpy",
        allow_internal_educational_use=True,
        allow_research_characterisation=True,
        pool_size=1,
        max_overflow=0,
    )
    try:
        with read_only_connection(service) as db:
            catalogue(db)
        password = secrets.token_urlsafe(24)
        print(f"Internal screening viewer: {ORIGIN}", flush=True)
        print("Local login: mobius", flush=True)
        print(f"One-process viewer password: {password}", flush=True)
        print(f"Last accepted fingerprint (reference only): {ACCEPTED_FINGERPRINT}", flush=True)
        uvicorn.run(
            create_demo(service, password),
            host=HOST,
            port=PORT,
            proxy_headers=False,
            access_log=False,
            log_level="warning",
            limit_concurrency=8,
        )
    finally:
        service.engine.dispose()


if __name__ == "__main__":
    main()
