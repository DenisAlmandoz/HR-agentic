from backend.core.errors import HRPlatformError
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from hr_services_common.errors import ServiceError


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HRPlatformError)
    async def platform_error_handler(request: Request, exc: HRPlatformError) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": str(exc)}},
        )

    @app.exception_handler(ServiceError)
    async def service_error_handler(request: Request, exc: ServiceError) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": str(exc)}},
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        del request, exc
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "message": "Unexpected server error"}},
        )
