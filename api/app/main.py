"""MOBIUS API entry point."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import RequestResponseEndpoint

from app import __version__
from app.config import get_settings
from app.errors import install_handlers
from app.execution import ExecutionService
from app.routers import analysis, catalog, health, history, owner_catalogue, taxonomy


def create_app(execution: ExecutionService | None = None) -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        stop = asyncio.Event()
        worker = asyncio.create_task(application.state.execution.loop(stop))
        try:
            yield
        finally:
            stop.set()
            await worker

    app = FastAPI(
        title="MOBIUS API",
        version=__version__,
        description="Provenance-first, India-specific automotive LCA. See docs/api-contract.md",
        lifespan=lifespan,
    )
    app.state.execution = execution or ExecutionService.production(
        settings.database_url,
        settings.engine_timeout_s,
        settings.engine,
        allow_internal_educational_use=settings.allow_internal_educational_use,
        allow_research_characterisation=settings.allow_research_characterisation,
        internal_access_token=settings.internal_access_token,
        openlca_url=settings.openlca_url,
        openlca_database=settings.openlca_database,
        openlca_server_version=settings.openlca_server_version,
        openlca_impact_method_id=settings.openlca_impact_method_id,
        openlca_impact_method_name=settings.openlca_impact_method_name,
        openlca_impact_category_id=settings.openlca_impact_category_id,
        hybrid_method_equivalence_path=settings.hybrid_method_equivalence_path,
        hybrid_desktop_parity_verified=settings.hybrid_desktop_parity_verified,
        engine_retries=settings.engine_retries,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
    )
    if execution is None:
        app.state.execution.max_attempts = settings.engine_retries + 1
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def prevent_shared_cache(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        response = await call_next(request)
        if request.url.path.startswith("/api/v1/") or request.url.path == "/health":
            response.headers["Cache-Control"] = "no-store, private"
            response.headers.add_vary_header("Cookie, Authorization, X-Mobius-Internal-Token")
        return response

    install_handlers(app)
    app.include_router(health.router)
    app.include_router(taxonomy.router, prefix="/api/v1")
    app.include_router(catalog.router, prefix="/api/v1")
    app.include_router(history.router, prefix="/api/v1")
    app.include_router(owner_catalogue.router, prefix="/api/v1")
    app.include_router(analysis.router, prefix="/api/v1")
    return app


app = create_app()
