"""
Request metrics for AgriESG API.

Counts requests per endpoint and per day in Upstash Redis (durable,
survives Render restarts). Exposes a token-protected /metrics-internal
endpoint to read the totals.

Author: Esther Oluwasolayimika Olusola

Design notes:
- Health checks, docs and root are EXCLUDED so uptime monitors and
  Render's own probes never inflate usage numbers. Only real product
  endpoints are counted.
- Counting is fire-and-forget in a background task: if Upstash is slow
  or down, API responses are never delayed and never fail because of
  metrics. Failures are logged (logger "agriesg.metrics"), not swallowed.
- Every status is counted, including 5xx, and an unhandled exception is
  counted as a 500 before it propagates, so error rates are visible.
- Endpoints are counted by their route TEMPLATE, not the raw path, so
  /foods/C01 and /foods/P29 both count as one endpoint (foods_food_id)
  instead of spawning a separate counter per food ID.
- Keys:
    m:total                          -> all counted requests ever
    m:status:<class>                 -> by status class: 2xx, 4xx, 5xx
    m:status:<class>:daily:<date>    -> by status class per day
    m:endpoint:<slug>                -> per-endpoint total
    m:daily:<YYYY-MM-DD>             -> all counted requests that day
    m:endpoint:<slug>:daily:<date>   -> per-endpoint per day
"""

import asyncio
import datetime
import logging
import os

import anyio
import anyio.from_thread
import httpx
from fastapi import APIRouter, Header, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware

UPSTASH_URL = os.getenv("UPSTASH_REDIS_REST_URL", "").rstrip("/")
UPSTASH_TOKEN = os.getenv("UPSTASH_REDIS_REST_TOKEN", "")
METRICS_TOKEN = os.getenv("METRICS_TOKEN", "")

# Paths that must NOT count as product usage.
EXCLUDED_PATHS = {
    "/",
    "/health",
    "/ready",
    "/docs",
    "/openapi.json",
    "/redoc",
    "/favicon.ico",
    "/metrics-internal",
}

_HEADERS = {"Authorization": f"Bearer {UPSTASH_TOKEN}"}

logger = logging.getLogger("agriesg.metrics")

# Strong references to in-flight telemetry tasks: asyncio only keeps weak
# references, so an unreferenced task can be garbage-collected mid-flight.
_pending: set[asyncio.Task] = set()


async def _pipeline(commands):
    """Send a batch of Redis commands to Upstash. Never raises; logs failures."""
    if not UPSTASH_URL or not UPSTASH_TOKEN:
        return None
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.post(
                f"{UPSTASH_URL}/pipeline", headers=_HEADERS, json=commands
            )
        if r.status_code >= 400:
            logger.warning("telemetry write failed: Upstash HTTP %s", r.status_code)
            return None
        return r.json()
    except Exception as exc:
        logger.warning("telemetry write failed: %s: %s", type(exc).__name__, exc)
        return None


def _schedule(commands):
    task = asyncio.create_task(_pipeline(commands))
    _pending.add(task)
    task.add_done_callback(_pending.discard)
    return task


def record(commands):
    """
    Fire-and-forget a telemetry write without delaying the response.

    Safe from async code and from sync endpoints, which FastAPI runs in a
    worker thread with no event loop: those hand the write back to the
    server's loop. If no loop is reachable the write is skipped and logged.
    It never raises into the request.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        try:
            return anyio.from_thread.run_sync(_schedule, commands)
        except Exception as exc:
            logger.warning("telemetry not recorded: %s: %s", type(exc).__name__, exc)
            return None
    return _schedule(commands)


def counter_keys(slug: str, status: int, today: str) -> list[str]:
    status_class = f"{status // 100}xx"
    return [
        "m:total",
        f"m:endpoint:{slug}",
        f"m:daily:{today}",
        f"m:endpoint:{slug}:daily:{today}",
        f"m:status:{status_class}",
        f"m:status:{status_class}:daily:{today}",
    ]


def _slug_for(request, path):
    """Build the endpoint slug from the matched route template so path
    params (food IDs) collapse into one counter. Falls back to the raw
    path if no route matched (e.g. 404s)."""
    route = request.scope.get("route")
    template = getattr(route, "path", None) or path
    return (
        template.strip("/")
        .replace("/", "_")
        .replace("{", "")
        .replace("}", "")
        or "root"
    )


class RequestCounterMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        path = request.url.path
        try:
            response = await call_next(request)
        except Exception:
            # An unhandled error becomes a 500; count it, then let it propagate.
            self._count(request, path, 500)
            raise
        self._count(request, path, response.status_code)
        return response

    @staticmethod
    def _count(request, path, status):
        if path in EXCLUDED_PATHS:
            return
        today = datetime.date.today().isoformat()
        keys = counter_keys(_slug_for(request, path), status, today)
        # Fire and forget: never delays or breaks the response.
        record([["INCR", k] for k in keys])


router = APIRouter()


@router.get("/metrics-internal", include_in_schema=False)
async def metrics_internal(x_metrics_token: str = Header(default="")):
    """Private totals reader. Returns 404 (not 401) without the token
    so the endpoint is invisible to anyone probing the API."""
    if not METRICS_TOKEN or x_metrics_token != METRICS_TOKEN:
        raise HTTPException(status_code=404)

    result = await _pipeline([["KEYS", "m:*"]])
    if not result:
        return {"error": "metrics store unavailable"}
    keys = result[0].get("result") or []
    if not keys:
        return {"metrics": {}, "note": "no data yet"}

    values = await _pipeline([["MGET", *keys]])
    if not values:
        return {"error": "metrics store unavailable"}
    counts = {
        k: int(v)
        for k, v in zip(keys, values[0].get("result") or [])
        if v is not None
    }
    return {
        "generated_at": datetime.datetime.utcnow().isoformat() + "Z",
        "totals": {
            k: v for k, v in sorted(counts.items()) if ":daily:" not in k
        },
        "daily": {
            k: v for k, v in sorted(counts.items()) if ":daily:" in k
        },
    }