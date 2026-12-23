"""One error shape for every failure:

{"error": {"code": "...", "message": "...", "details": [...], "request_id": "..."}}
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError
from starlette.exceptions import HTTPException

from datasentinel_engine.errors import EngineError, LimitExceededError

log = logging.getLogger("datasentinel.api")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.headers = status, code, message, headers


def not_found(what: str) -> ApiError:
    return ApiError(404, "not_found", f"{what} was not found.")


def conflict(message: str) -> ApiError:
    return ApiError(409, "conflict", message)


def _respond(
    request: Request, status: int, code: str, message: str, details: Any = None, headers: dict[str, str] | None = None
) -> JSONResponse:
    error: dict[str, Any] = {"code": code, "message": message}
    if details:
        error["details"] = details
    error["request_id"] = getattr(request.state, "request_id", None)
    return JSONResponse({"error": error}, status_code=status, headers=headers)


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(request: Request, error: ApiError) -> JSONResponse:
        return _respond(request, error.status, error.code, error.message, headers=error.headers)

    @app.exception_handler(EngineError)
    async def engine_error(request: Request, error: EngineError) -> JSONResponse:
        return _respond(request, 413 if isinstance(error, LimitExceededError) else 422, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        # The submitted value is left out: it may be private or a password.
        details = [
            {
                "field": ".".join(str(p) for p in e["loc"] if p not in ("body", "query", "path")),
                "message": str(e["msg"]).removeprefix("Value error, "),
            }
            for e in error.errors()
        ]
        message = f"{details[0]['field']}: {details[0]['message']}" if details else "The request is not valid."
        return _respond(request, 422, "validation_error", message.removeprefix(": "), details)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> JSONResponse:
        codes = {404: "not_found", 405: "method_not_allowed", 413: "limit_exceeded"}
        return _respond(request, error.status_code, codes.get(error.status_code, "http_error"), str(error.detail))

    @app.exception_handler(IntegrityError)
    async def integrity(request: Request, error: IntegrityError) -> JSONResponse:
        diagnosis = getattr(error.orig, "diag", None)
        log.warning("integrity conflict", extra={"constraint": getattr(diagnosis, "constraint_name", None)})
        return _respond(request, 409, "conflict", "This conflicts with something that already exists.")

    @app.exception_handler(OperationalError)
    async def database_down(request: Request, error: OperationalError) -> JSONResponse:
        log.error("database unavailable")
        return _respond(request, 503, "unavailable", "The database is not reachable. Try again shortly.")

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception) -> JSONResponse:
        log.exception("unhandled error")
        return _respond(request, 500, "internal_error", "Something went wrong on the server.")
