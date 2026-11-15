"""
RESERVA Application Factory
Entrypoint for the FastAPI application.
"""
import os
import sys
import zoneinfo
import asyncio
from contextlib import asynccontextmanager
from typing import AsyncGenerator
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.core.config import settings
from app.core.exceptions import ReservaException, reserva_exception_handler
from app.db.session import engine, async_session_factory
from app.api.v1.router import api_v1_router
from app.api.v1.health import router as health_router
from app.workers.hold_cleaner import run_hold_expiration_loop

# Configure Windows IANA timezone data directory if needed
if sys.platform == "win32" and not zoneinfo.TZPATH:
    pg_tz = r"C:\Program Files\PostgreSQL\18\share\timezone"
    if os.path.isdir(pg_tz):
        zoneinfo.reset_tzpath([pg_tz])

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Application lifespan manager.
    Initializes async resources and background workers on startup,
    and cleanly disposes them on shutdown.
    """
    # Startup: Start hold cleaner background worker
    stop_event = asyncio.Event()
    cleaner_task = asyncio.create_task(
        run_hold_expiration_loop(async_session_factory, stop_event, interval_seconds=60)
    )
    app.state.hold_cleaner_stop = stop_event
    app.state.hold_cleaner_task = cleaner_task

    yield

    # Shutdown: Stop hold cleaner worker cleanly
    stop_event.set()
    cleaner_task.cancel()
    try:
        await asyncio.wait_for(cleaner_task, timeout=5.0)
    except (asyncio.CancelledError, asyncio.TimeoutError):
        pass

    # Dispose engine connection pool cleanly
    await engine.dispose()


def create_application() -> FastAPI:
    """Factory function creating and configuring the FastAPI app."""
    application = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        description="Smart Sports Facility Booking & Management Platform API",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # 1. CORS Middleware Configuration
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-CSRF-Token", "Content-Type"],
    )

    # 2. RFC 9457 Exception Handlers
    application.add_exception_handler(ReservaException, reserva_exception_handler)

    # 3. Mount Routers
    # Direct /health probe for Docker/K8s/load-balancer health checks
    application.include_router(health_router)
    # Master v1 API router (/api/v1)
    application.include_router(api_v1_router)

    @application.get("/", tags=["Root"])
    async def root():
        return {
            "name": settings.PROJECT_NAME,
            "version": settings.VERSION,
            "environment": settings.ENVIRONMENT,
            "docs": "/docs",
            "health": "/health",
            "api_v1": "/api/v1"
        }

    return application

app = create_application()

