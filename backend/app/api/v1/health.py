"""
RESERVA Health & Database Connectivity Verification Endpoint
"""
import asyncio
import time
from datetime import datetime, timezone
from typing import Any, Dict
from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.db.session import get_db, engine

router = APIRouter(prefix="/health", tags=["Health"])

@router.get(
    "",
    summary="Health check & database connectivity probe",
    description="Returns the operational status of the FastAPI backend and verifies async connectivity to PostgreSQL 16."
)
async def health_check(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """
    Performs live verification of:
    1. FastAPI process responsiveness
    2. PostgreSQL 16 connection viability via SELECT 1
    3. Status of required PostgreSQL extensions (btree_gist, pgcrypto)
    """
    t0 = time.perf_counter()
    db_status = "connected"
    extensions: list[str] = []
    error_detail: str | None = None
    http_status = status.HTTP_200_OK

    try:
        # 1. Execute live query with bounded 2-second timeout
        res = await asyncio.wait_for(db.execute(text("SELECT 1;")), timeout=2.0)
        assert res.scalar() == 1

        # 2. Query installed extensions
        ext_res = await asyncio.wait_for(
            db.execute(
                text("SELECT extname FROM pg_extension WHERE extname IN ('btree_gist', 'pgcrypto');")
            ),
            timeout=2.0
        )
        extensions = [row[0] for row in ext_res.fetchall()]

    except Exception as exc:
        db_status = "disconnected"
        error_detail = str(exc)
        http_status = status.HTTP_503_SERVICE_UNAVAILABLE

    latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    overall_status = "healthy" if db_status == "connected" else "degraded"

    payload: Dict[str, Any] = {
        "status": overall_status,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "database": {
            "status": db_status,
            "latency_ms": latency_ms,
            "required_extensions": {
                "btree_gist": "btree_gist" in extensions,
                "pgcrypto": "pgcrypto" in extensions,
            }
        }
    }

    if error_detail:
        payload["database"]["error"] = error_detail

    return JSONResponse(status_code=http_status, content=payload)
