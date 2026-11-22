from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

CORRELATION_HEADER = "X-Correlation-ID"
API_KEY_HEADER = "X-API-Key"
_correlation_id: ContextVar[str] = ContextVar("correlation_id", default="")
_api_key: ContextVar[str] = ContextVar("api_key", default="")


def current_correlation_id() -> str:
    return _correlation_id.get()


def new_correlation_id() -> str:
    return str(uuid4())


def current_api_key() -> str:
    return _api_key.get()


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Accept or create a correlation ID and echo it on every response.

    The caller's API key is captured as well so downstream service calls keep
    the same principal and authorization context without re-prompting the client.
    """

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        correlation_id = request.headers.get(CORRELATION_HEADER, "").strip() or new_correlation_id()
        correlation_token = _correlation_id.set(correlation_id)
        api_key_token = _api_key.set(request.headers.get(API_KEY_HEADER, ""))
        try:
            response = await call_next(request)
            response.headers[CORRELATION_HEADER] = correlation_id
            return response
        finally:
            _api_key.reset(api_key_token)
            _correlation_id.reset(correlation_token)
