"""GET /health: liveness plus what the deployment has (no auth, no secrets: booleans only)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text

from priorauth.api.deps import settings_dep
from priorauth.api.models import HealthChecks, HealthResponse
from priorauth.config import Settings
from priorauth.storage import open_database
from priorauth.tracing import app_version

router = APIRouter(tags=["health"])


def _database_ok(request: Request, settings: Settings) -> bool:
    state = request.app.state
    try:
        if state.runtime is not None:
            db = state.runtime.db
        else:  # do not build the graph for a health check; open the database once
            if state.health_db is None:
                state.health_db = open_database(settings)
            db = state.health_db
        if db is None:
            return False
        with db.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001  a health check reports, it never fails
        return False


def _tesseract_ok() -> bool:
    try:
        from priorauth.intake.text import tesseract_available
    except ImportError:
        return False
    try:
        return bool(tesseract_available())
    except Exception:  # noqa: BLE001
        return False


@router.get("/health", response_model=HealthResponse)
def health(request: Request, settings: Annotated[Settings, Depends(settings_dep)]):
    checks = HealthChecks(
        database=_database_ok(request, settings),
        tesseract=_tesseract_ok(),
        gemini_key=settings.gemini_api_key is not None,
    )
    return HealthResponse(
        status="ok" if checks.database else "degraded", version=app_version(), checks=checks
    )
