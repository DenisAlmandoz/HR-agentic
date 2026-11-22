from collections.abc import Awaitable, Callable

from fastapi import FastAPI

from hr_services_common.contracts import ReadyResponse, StatusResponse

ReadyCheck = Callable[[], Awaitable[dict[str, str]]]


def add_health_routes(
    app: FastAPI,
    *,
    service: str,
    version: str = "1.0.0",
    ready_check: ReadyCheck | None = None,
) -> None:
    """Register liveness/readiness probes under versioned and legacy paths."""

    async def check() -> dict[str, str]:
        return await ready_check() if ready_check else {}

    @app.get("/api/v1/health", response_model=StatusResponse, tags=["system"])
    async def health_v1() -> StatusResponse:
        return StatusResponse(status="ok")

    @app.get("/healthz", response_model=StatusResponse, tags=["system"], include_in_schema=False)
    async def health_legacy() -> StatusResponse:
        return StatusResponse(status="ok")

    @app.get("/api/v1/ready", response_model=ReadyResponse, tags=["system"])
    async def ready_v1() -> ReadyResponse:
        return ReadyResponse(status="ready", service=service, version=version, dependencies=await check())

    @app.get("/readyz", response_model=ReadyResponse, tags=["system"], include_in_schema=False)
    async def ready_legacy() -> ReadyResponse:
        return ReadyResponse(status="ready", service=service, version=version, dependencies=await check())
