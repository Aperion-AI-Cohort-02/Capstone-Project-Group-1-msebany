"""Every API error as {"error": {"code": ..., "message": ...}}; never a stack trace.

Validation messages name the field and the rule only, never the value sent, which could be
case data.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

from priorauth.service.uploads import CaseCreationError
from priorauth.storage import StorageError

log = logging.getLogger(__name__)


class ApiError(Exception):
    """An error raised in api/ itself (not by the service layer)."""

    def __init__(self, status: int, code: str, message: str, reason: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.reason = reason  # a machine-readable sub-code, e.g. which password rule failed


def error_body(code: str, message: str, reason: str | None = None) -> dict:
    error = {"code": code, "message": message}
    if reason is not None:
        error["reason"] = reason
    return {"error": error}


def _validation_message(exc: RequestValidationError) -> str:
    parts = []
    for err in exc.errors()[:3]:
        where = ".".join(str(p) for p in err.get("loc", ()) if p != "body")
        msg = str(err.get("msg", "invalid value")).removeprefix("Value error, ")
        parts.append(f"{where}: {msg}" if where else msg)
    return "; ".join(parts) or "Invalid request."


_HTTP_CODES = {
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    406: "not_acceptable",
    413: "too_large",
    415: "unsupported_media_type",
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RateLimitExceeded)
    async def _rate_limited(_: Request, exc: RateLimitExceeded) -> JSONResponse:
        return JSONResponse(
            error_body("rate_limited", f"Too many requests ({exc.detail}). Please wait."),
            status_code=429,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        # Framework errors (unknown path, wrong method): same shape, no framework detail.
        code = _HTTP_CODES.get(exc.status_code, "http_error")
        message = "Not found." if exc.status_code == 404 else code.replace("_", " ").capitalize()
        return JSONResponse(
            error_body(code, message), status_code=exc.status_code, headers=exc.headers
        )

    @app.exception_handler(CaseCreationError)
    async def _case_creation(_: Request, exc: CaseCreationError) -> JSONResponse:
        return JSONResponse(error_body(exc.code, exc.message), status_code=exc.status)

    @app.exception_handler(ApiError)
    async def _api(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(error_body(exc.code, exc.message, exc.reason), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            error_body("invalid_request", _validation_message(exc)), status_code=422
        )

    @app.exception_handler(StorageError)
    async def _storage(_: Request, exc: StorageError) -> JSONResponse:
        log.error("storage error: %s", exc.code)
        return JSONResponse(
            error_body("storage_error", "The files could not be stored. Please try again."),
            status_code=502,
        )

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled error: %s", type(exc).__name__)
        return JSONResponse(
            error_body("internal_error", "Something went wrong. Please try again."),
            status_code=500,
        )
