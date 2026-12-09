"""
Structured request logging (issue #11).

One JSON line per request on logger "agriesg.request" (stdout, which Render
keeps), e.g.

  {"event": "request", "method": "POST", "endpoint": "/optimise-basket",
   "path": "/optimise-basket", "status": 200, "latency_ms": 41.7,
   "request_id": "5f0c..."}

`endpoint` is the route template (/foods/{food_id}), so log lines group by
endpoint rather than by food ID. The request id comes from a well-formed
incoming X-Request-ID header or is generated, and is returned in the
X-Request-ID response header so a client report can be matched to its log
line. Bodies, query strings and headers are not logged.
"""

import json
import logging
import re
import sys
import time
import uuid

from fastapi import FastAPI, Request

logger = logging.getLogger("agriesg.request")

_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = getattr(record, "payload", None) or {"message": record.getMessage()}
        return json.dumps(payload, separators=(", ", ": "))


def _request_id(request: Request) -> str:
    incoming = request.headers.get("x-request-id", "")
    return incoming if _VALID_REQUEST_ID.match(incoming) else uuid.uuid4().hex


def _log(request: Request, status: int, started: float, request_id: str) -> None:
    route = request.scope.get("route")
    payload = {
        "event": "request",
        "method": request.method,
        "endpoint": getattr(route, "path", None),
        "path": request.url.path,
        "status": status,
        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        "request_id": request_id,
    }
    logger.info("request", extra={"payload": payload})


def install(app: FastAPI) -> None:
    if not any(isinstance(h.formatter, JsonFormatter) for h in logger.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        request_id = _request_id(request)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            _log(request, 500, started, request_id)
            raise
        response.headers["X-Request-ID"] = request_id
        _log(request, response.status_code, started, request_id)
        return response
