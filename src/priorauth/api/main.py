"""The FastAPI app. For now only POST /cases (P-12); /health, auth (X-API-Key), CORS and
rate limits come with the rest of Chapter 9 and the Chapter 13 checklist.

Run: uvicorn priorauth.api.main:app --reload --port 8080
"""

from __future__ import annotations

from fastapi import FastAPI

from priorauth.api.errors import install_error_handlers
from priorauth.api.routes import cases


def create_app() -> FastAPI:
    app = FastAPI(title="PriorAuth Intelligence API")
    install_error_handlers(app)
    app.include_router(cases.router)
    return app


app = create_app()
