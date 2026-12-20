import logging
import time
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse
from prometheus_client import Histogram

log = logging.getLogger("app")

REQUEST_SECONDS = Histogram(
    "http_request_duration_seconds",
    "Request time by route",
    ["method", "route", "status"],
    buckets=(0.01, 0.05, 0.1, 0.2, 0.5, 1, 5),
)


async def log_requests(request: Request, call_next):
    request_id = str(uuid.uuid4())
    start = time.perf_counter()
    error_type = None
    try:
        response = await call_next(request)
    except Exception as exc:
        error_type = type(exc).__name__
        response = JSONResponse({"detail": "internal error"}, status_code=500)

    # Log the route template, not the URL, so IDs and search terms stay out.
    route = request.scope.get("route")
    path = getattr(route, "path", "unmatched")
    seconds = time.perf_counter() - start
    REQUEST_SECONDS.labels(request.method, path, response.status_code).observe(seconds)
    fields = {
        "request_id": request_id,
        "method": request.method,
        "route": path,
        "status": response.status_code,
        "duration_ms": round(seconds * 1000, 1),
    }
    if error_type:
        fields["error_type"] = error_type
    level = logging.ERROR if response.status_code >= 500 else logging.INFO
    log.log(level, "request", extra=fields)

    response.headers["X-Request-ID"] = request_id
    response.headers["Cache-Control"] = "no-store"
    return response
