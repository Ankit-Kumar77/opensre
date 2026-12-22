"""Optional terminal alert intake into the session inbox."""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from config.constants.alert_listener import ALERT_LISTENER_TOKEN_ENV
from core.domain.alerts.inbox import (
    AlertInbox,
    IncomingAlert,
    get_current_inbox,
    set_current_inbox,
)
from core.domain.alerts.notifications import Episode, InvalidNotification, episodes
from infrastructure.observability.errors.sentry import capture_exception
from infrastructure.request_body_limit import RequestBodyLimitMiddleware

logger = logging.getLogger(__name__)

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})

router = APIRouter()


def _current_inbox() -> AlertInbox:
    """The process-wide inbox; hosts may install their own via set_current_inbox."""
    inbox = get_current_inbox()
    if inbox is None:
        inbox = AlertInbox()
        set_current_inbox(inbox)
    return inbox


def require_local_or_token(request: Request) -> JSONResponse | None:
    """Bearer-token auth when configured; otherwise loopback callers only.

    The trust boundary shared by every mutating endpoint behind the alert
    listener (``/alerts``): a
    configured token, or a local caller.
    """
    token = os.environ.get(ALERT_LISTENER_TOKEN_ENV)
    if token:
        supplied = request.headers.get("authorization", "")
        if hmac.compare_digest(supplied.encode(), f"Bearer {token}".encode()):
            return None
        return JSONResponse({"error": "unauthorized"}, status_code=HTTPStatus.UNAUTHORIZED)
    client_host = request.client.host if request.client else ""
    if client_host in _LOOPBACK_HOSTS:
        return None
    return JSONResponse(
        {"error": "set OPENSRE_ALERT_LISTENER_TOKEN to accept non-loopback callers"},
        status_code=HTTPStatus.FORBIDDEN,
    )


@router.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/alerts")
async def receive_alert(request: Request) -> JSONResponse:
    if (auth_error := require_local_or_token(request)) is not None:
        return auth_error

    try:
        declared_length = int(request.headers.get("content-length", 0))
    except ValueError:
        return JSONResponse({"error": "invalid Content-Length"}, status_code=HTTPStatus.BAD_REQUEST)
    if declared_length < 0:
        return JSONResponse({"error": "invalid Content-Length"}, status_code=HTTPStatus.BAD_REQUEST)
    # Size is bounded by RequestBodyLimitMiddleware before this handler runs.
    body = await request.body()

    try:
        data = json.loads(body)
    except ValueError:
        return JSONResponse({"error": "invalid json"}, status_code=HTTPStatus.BAD_REQUEST)

    try:
        if not isinstance(data, dict):
            raise TypeError("alert payload must be a JSON object")
        if data.get("received_at") is None:
            data["received_at"] = datetime.now(UTC)
        alert = IncomingAlert.model_validate(data)
    except (TypeError, ValidationError, ValueError) as exc:
        # Expected client error: log the full detail, return only the exception
        # type (payload field names and model internals stay out of the
        # response), and skip Sentry capture for routine 400s.
        logger.warning("Alert payload rejected (%s): %s", type(exc).__name__, exc)
        return JSONResponse(
            {"error": f"invalid alert payload: {type(exc).__name__}"},
            status_code=HTTPStatus.BAD_REQUEST,
        )

    inbox = _current_inbox()
    accepted = inbox.put(alert)
    payload: dict[str, Any] = {"queued": True, "queue_depth": inbox.qsize}
    if not accepted:
        payload["dropped"] = inbox.dropped
        payload["warning"] = "inbox full, oldest alert dropped"
    return JSONResponse(payload, status_code=HTTPStatus.ACCEPTED)


def build_alert_intake_app() -> FastAPI:
    """Expose only the optional shell webhook and its health probe."""
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.add_middleware(RequestBodyLimitMiddleware)
    app.include_router(router)
    return app


def _authorization(path: Path | None) -> bytes:
    if path is None:
        token = os.environ.get(ALERT_LISTENER_TOKEN_ENV, "")
    else:
        try:
            if not path.is_file():
                raise ValueError("Use a regular file for --token-file.")
            with path.open("rb") as handle:
                data = handle.read(4097)
            if len(data) > 4096:
                raise ValueError("Use a token file of at most 4096 bytes.")
            token = data.decode("ascii").removesuffix("\n").removesuffix("\r")
        except (OSError, UnicodeError) as exc:
            raise ValueError("Cannot read the ASCII bearer token file.") from exc
    if (
        not token
        or not token.isascii()
        or not token.isprintable()
        or any(c.isspace() for c in token)
    ):
        raise ValueError(
            f"Use a nonempty ASCII bearer token without spaces in --token-file or {ALERT_LISTENER_TOKEN_ENV}."
        )
    return f"Bearer {token}".encode()


def build_automation_app(
    match: dict[str, str],
    enqueue: Callable[[tuple[Episode, ...]], int],
    *,
    token_file: Path | None = None,
) -> FastAPI:
    """Accept only authenticated deliveries and acknowledge after durable admission."""
    initial = _authorization(token_file)
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.add_middleware(RequestBodyLimitMiddleware)
    app.get("/healthz")(healthz)

    @app.post("/alerts")
    async def receive(request: Request) -> JSONResponse:
        try:
            expected = (
                initial
                if token_file is None
                else await asyncio.to_thread(_authorization, token_file)
            )
        except ValueError:
            return JSONResponse(
                {"error": "credentials unavailable"}, status_code=HTTPStatus.SERVICE_UNAVAILABLE
            )
        if not hmac.compare_digest(request.headers.get("authorization", "").encode(), expected):
            return JSONResponse({"error": "unauthorized"}, status_code=HTTPStatus.UNAUTHORIZED)
        length = request.headers.get("content-length", "0")
        if not length.isascii() or not length.isdecimal() or len(length) > 16:
            return JSONResponse(
                {"error": "invalid Content-Length"}, status_code=HTTPStatus.BAD_REQUEST
            )
        try:
            async with asyncio.timeout(5):
                body = await request.body()
        except TimeoutError:
            return JSONResponse(
                {"error": "request timed out"}, status_code=HTTPStatus.REQUEST_TIMEOUT
            )
        try:
            batch = episodes(body, match)
        except InvalidNotification:
            return JSONResponse(
                {"error": "invalid Alertmanager delivery"}, status_code=HTTPStatus.BAD_REQUEST
            )
        try:
            count = await asyncio.to_thread(enqueue, batch) if batch else 0
        except Exception as exc:
            logger.exception("Alert admission failed")
            capture_exception(exc)
            return JSONResponse(
                {"error": "queue unavailable"}, status_code=HTTPStatus.SERVICE_UNAVAILABLE
            )
        return JSONResponse({"queued": count}, status_code=HTTPStatus.ACCEPTED)

    return app


__all__ = [
    "build_automation_app",
    "build_alert_intake_app",
    "require_local_or_token",
    "router",
]
