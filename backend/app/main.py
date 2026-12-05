"""FastAPI application factory, exception handling, CORS, logging, and SPA static serving."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.api.routes import analytics, bonds, demand, health, market_data, pricing
from backend.app.core.config import Settings, get_settings
from backend.app.core.errors import BondIQError
from backend.app.core.logging import configure_logging
from backend.app.schemas.common import ErrorResponse
from backend.app.storage.database import DatabaseManager


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Create and configure the BondIQ FastAPI application."""
    settings = custom_settings or get_settings()
    logger = configure_logging(settings.log_level)
    db = DatabaseManager(settings.database_path)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        logger.info("Initializing BondIQ database at %s", settings.database_path.name)
        db.initialize(seed_demo=settings.seed_demo_on_startup)
        yield
        logger.info("BondIQ shutdown complete.")

    app = FastAPI(
        title="BondIQ Quantitative Fixed-Income API",
        version=settings.app_version,
        description=(
            "High-precision fixed-rate bond pricing, cash-flow scheduling, day-count conventions, "
            "YTM solving, yield stress testing, market-data ingestion, and modelled demand elasticity."
        ),
        openapi_url=f"{settings.api_prefix}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.state.settings = settings
    app.state.db = db

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    @app.middleware("http")
    async def request_logging_middleware(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        logger.info(
            "%s %s -> %s (%.2f ms)",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response

    @app.exception_handler(BondIQError)
    async def bondiq_error_handler(request: Request, exc: BondIQError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorResponse(
                error_code=exc.error_code,
                message=exc.message,
                details=exc.details,
            ).model_dump(),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        safe_errors = [
            {
                "loc": [str(part) for part in err.get("loc", [])],
                "msg": str(err.get("msg", "Invalid input")),
                "type": str(err.get("type", "validation_error")),
            }
            for err in exc.errors()
        ]
        first_msg = safe_errors[0]["msg"] if safe_errors else "Request validation failed."
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=ErrorResponse(
                error_code="REQUEST_VALIDATION_ERROR",
                message=first_msg,
                details={"errors": safe_errors},
            ).model_dump(),
        )

    @app.exception_handler(Exception)
    async def fallback_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error while processing %s", request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=ErrorResponse(
                error_code="INTERNAL_SERVER_ERROR",
                message="An unexpected internal error occurred. Please verify your inputs and try again.",
                details={},
            ).model_dump(),
        )

    # Register versioned /api/v1 routers
    api_prefix = settings.api_prefix
    app.include_router(health.router, prefix=api_prefix)
    app.include_router(bonds.router, prefix=api_prefix)
    app.include_router(pricing.router, prefix=api_prefix)
    app.include_router(pricing.batch_router, prefix=api_prefix)
    app.include_router(analytics.router, prefix=api_prefix)
    app.include_router(market_data.router, prefix=api_prefix)
    app.include_router(demand.router, prefix=api_prefix)

    # Serve production frontend build if present
    dist_dir = Path(settings.frontend_dist_dir)
    if dist_dir.exists() and (dist_dir / "index.html").exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            candidate = (dist_dir / full_path).resolve()
            try:
                candidate.relative_to(dist_dir.resolve())
            except ValueError:
                return FileResponse(dist_dir / "index.html")
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(dist_dir / "index.html")

    return app


app = create_app()
