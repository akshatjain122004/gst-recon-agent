"""Request-id middleware, request logging and the global error handler."""

import logging
import time
import uuid

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import request_id_var

log = logging.getLogger("app.request")

REQUEST_ID_HEADER = "x-request-id"


class RequestContextMiddleware:
    """Request id, request log line, and the global handler for unhandled errors.

    Starlette's own ServerErrorMiddleware sits outside every user middleware, so it would
    run after the request id is gone. Catching here keeps the id on the 500 response.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope["headers"]).get(REQUEST_ID_HEADER.encode(), b"").decode()
        # Accept a caller's id only if it looks like one; never log arbitrary header text.
        ok = incoming.isascii() and incoming.isalnum() and len(incoming) <= 64
        request_id = incoming if ok else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                status_code = message["status"]
                response_started = True
                message.setdefault("headers", []).append(
                    (REQUEST_ID_HEADER.encode(), request_id.encode())
                )
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            log.exception("unhandled error", extra={"path": scope["path"]})
            if response_started:
                raise
            await _internal_error_response()(scope, receive, send_wrapper)
        finally:
            log.info(
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            request_id_var.reset(token)


def _internal_error_response() -> JSONResponse:
    # Never echo exception text to the client: it can contain client data or SQL.
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": request_id_var.get()},
    )


def install_error_handling(app: FastAPI) -> None:
    app.add_middleware(RequestContextMiddleware)
