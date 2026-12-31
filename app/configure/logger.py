"""Structured application logs. Event names are constants, never request data."""

import json
import logging
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4

from fastapi import Request

_request: ContextVar[Request | None] = ContextVar("log_request", default=None)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        request = _request.get()
        scope = request.scope if request else {}
        # Included routers can expose the unprefixed route on scope["route"].
        route = scope.get("fastapi", {}).get("effective_route_context") or scope.get("route")
        event = {
            "date": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "event": record.msg,
            "request_id": request.state.request_id if request else None,
            "method": scope.get("method"),
            "route": getattr(route, "path_format", None),
            "function": f"{record.name}.{record.funcName}",
            "endpoint": getattr(scope.get("endpoint"), "__name__", None),
        }
        # Never serialize the request, exceptions, or arbitrary LogRecord extras.
        for key in ("status_code", "duration_ms", "error_type", "aws_error_code"):
            if hasattr(record, key):
                event[key] = getattr(record, key)
        return json.dumps(event, separators=(",", ":"))


def configure_logging() -> None:
    logger = logging.getLogger("app")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)


logger = logging.getLogger(__name__)


async def log_request(request: Request, call_next):
    context = request.scope.get("aws.context")
    request_id = getattr(context, "aws_request_id", None) or str(uuid4())
    request.state.request_id = request_id
    token = _request.set(request)
    start = perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        try:
            logger.log(
                logging.ERROR if status_code >= 500 else logging.INFO,
                "request_completed",
                extra={
                    "status_code": status_code,
                    "duration_ms": round((perf_counter() - start) * 1000, 2),
                },
            )
        finally:
            _request.reset(token)
