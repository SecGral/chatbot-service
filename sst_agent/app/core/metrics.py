import os
import time

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from prometheus_client.multiprocess import MultiProcessCollector
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

_multiprocess_dir = os.getenv("PROMETHEUS_MULTIPROC_DIR")
if _multiprocess_dir:
    os.makedirs(_multiprocess_dir, exist_ok=True)

HTTP_REQUESTS_TOTAL = Counter(
    "misak_http_requests_total",
    "Total de solicitudes HTTP procesadas",
    ["service", "method", "path", "status"],
)
HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "misak_http_request_duration_seconds",
    "Duracion de las solicitudes HTTP en segundos",
    ["service", "method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)


def _registry():
    if _multiprocess_dir:
        registry = CollectorRegistry()
        MultiProcessCollector(registry)
        return registry
    return REGISTRY


class MetricsMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, service_name):
        super().__init__(app)
        self.service_name = service_name

    async def dispatch(self, request, call_next):
        if request.url.path == "/metrics":
            return await call_next(request)

        started = time.perf_counter()
        status = "500"
        try:
            response = await call_next(request)
            status = str(response.status_code)
            return response
        finally:
            route = request.scope.get("route")
            path = getattr(route, "path", request.url.path)
            HTTP_REQUESTS_TOTAL.labels(
                service=self.service_name,
                method=request.method,
                path=path,
                status=status,
            ).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(
                service=self.service_name,
                method=request.method,
                path=path,
            ).observe(time.perf_counter() - started)


def init_metrics(app, service_name):
    app.add_middleware(MetricsMiddleware, service_name=service_name)

    @app.get("/metrics", include_in_schema=False)
    def misak_metrics():
        return Response(
            generate_latest(_registry()),
            headers={"Content-Type": CONTENT_TYPE_LATEST},
        )

    return app
