from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from backend.core.errors import HRPlatformError


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HRPlatformError)
    async def platform_error_handler(request: Request, exc: HRPlatformError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": str(exc)}},
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "message": "Unexpected server error"}},
        )
