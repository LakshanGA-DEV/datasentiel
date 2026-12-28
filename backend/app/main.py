"""HTTP application: ``uvicorn app.main:app``."""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import errors, logs
from .config import get_settings
from .routers import analyses, auth, datasets, documents, system
from .schemas import ErrorResponse
from .security import has_valid_credentials

log = logging.getLogger("datasentinel.access")

#: Largest body for requests that are not file uploads.
SMALL_BODY = 4 * 1024 * 1024
_UPLOAD = re.compile(r"^/api/v1/datasets(/[^/]+/versions)?/?$")
_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"cache-control", b"no-store"),
    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"),
]
_DOCS = "/api/v1/docs"
#: The interactive reference comes from this server as well and may load nothing else.
_DOCS_POLICY = (
    b"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    b"connect-src 'self'; frame-ancestors 'none'"
)
_DOCS_PAGE = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>DataSentinel API</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:,"><link rel="stylesheet" href="{_DOCS}/files/swagger-ui.css"></head>
<body><div id="swagger-ui"></div>
<script src="{_DOCS}/files/swagger-ui-bundle.js"></script><script src="{_DOCS}/files/start.js"></script></body></html>
"""


class _BodyTooLarge(Exception):
    pass


class RequestGuard:
    """Body-size limit, request id, security headers and one log line per request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        upload = scope["method"] == "POST" and _UPLOAD.match(scope["path"]) is not None
        limit = get_settings().max_upload_bytes + 1024 * 1024 if upload else SMALL_BODY
        started, status, received = time.perf_counter(), 500, 0
        too_large = answered = False

        async def limited_receive() -> Message:
            nonlocal received, too_large
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                too_large = True
                raise _BodyTooLarge
            return message

        async def marked_send(message: Message) -> None:
            nonlocal status, answered
            if message["type"] == "http.response.start":
                answered = True
                status = message["status"]
                present = {name.lower() for name, _ in message["headers"]}
                docs = [(b"content-security-policy", _DOCS_POLICY)] if scope["path"] == _DOCS else []
                present |= {name for name, _ in docs}
                message["headers"] = [
                    *message["headers"],
                    *docs,
                    *((n, v) for n, v in _HEADERS if n not in present),
                    (b"x-request-id", request_id.encode()),
                ]
            await send(message)

        async def app_send(message: Message) -> None:
            # The framework turns our exception into its own answer; drop that.
            if not too_large or answered:
                await marked_send(message)

        async def refuse(status: int, code: str, message: str) -> None:
            body = json.dumps({"error": {"code": code, "message": message, "request_id": request_id}}).encode()
            await marked_send(
                {
                    "type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                (b"connection", b"close")],
                }
            )  # fmt: skip
            await marked_send({"type": "http.response.body", "body": body})

        async def refuse_size() -> None:
            await refuse(413, "limit_exceeded", f"The request is larger than the limit of {limit // 1024**2} MB.")

        declared = dict(scope["headers"]).get(b"content-length", b"0")
        try:
            if declared.isdigit() and int(declared) > limit:
                await refuse_size()
            elif upload and not await run_in_threadpool(has_valid_credentials, HTTPConnection(scope)):
                await refuse(401, "unauthorized", "Sign in or send a valid API key.")
            else:
                await self.app(scope, limited_receive, app_send)
                if too_large and not answered:
                    await refuse_size()
        except _BodyTooLarge:
            if not answered:
                await refuse_size()
        finally:
            log.info(
                "request",
                extra={
                    "request_id": request_id, "method": scope["method"], "path": scope["path"], "status": status,
                    "ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )  # fmt: skip


def create_app() -> FastAPI:
    settings = get_settings()
    logs.configure(settings.log_level)
    app = FastAPI(
        title="DataSentinel API",
        version="1.1.0",
        description=(
            "Data reliability checks for machine learning datasets.\n\n"
            "Authenticate with `Authorization: Bearer <API key>`. Every error has the same shape: "
            '`{"error": {"code", "message", "details", "request_id"}}`.'
        ),
        openapi_url="/api/v1/openapi.json",
        docs_url=None,
        redoc_url=None,
        responses={422: {"model": ErrorResponse}, 401: {"model": ErrorResponse}},
    )
    errors.install(app)
    app.mount(f"{_DOCS}/files", StaticFiles(directory=Path(__file__).parent / "static" / "swagger-ui"))

    @app.get(_DOCS, include_in_schema=False)
    def docs() -> HTMLResponse:
        return HTMLResponse(_DOCS_PAGE)

    app.include_router(system.health)
    for module in (auth, datasets, documents, analyses, system):
        app.include_router(module.router, prefix="/api/v1")
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-DataSentinel-Client"],
        )  # fmt: skip
    app.add_middleware(RequestGuard)
    return app


app = create_app()
