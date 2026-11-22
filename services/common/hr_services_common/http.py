import asyncio
from typing import Any

import httpx

from hr_services_common.correlation import (
    API_KEY_HEADER,
    CORRELATION_HEADER,
    current_api_key,
    current_correlation_id,
)
from hr_services_common.errors import UpstreamServiceError

RETRYABLE_STATUSES = frozenset({408, 429, 500, 502, 503, 504})


class ServiceHttpClient:
    """HTTPX client with timeouts, bounded exponential backoff and correlation IDs."""

    def __init__(
        self,
        base_url: str,
        *,
        service_name: str,
        timeout: float = 10.0,
        max_retries: int = 3,
        headers: dict[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        default_headers = {"X-Service-Name": service_name}
        if headers:
            default_headers.update(headers)
        kwargs: dict[str, Any] = {
            "base_url": base_url.rstrip("/"),
            "timeout": httpx.Timeout(timeout),
            "headers": default_headers,
        }
        if transport is not None:
            kwargs["transport"] = transport
        self._client = httpx.AsyncClient(**kwargs)
        self._service_name = service_name
        self._max_retries = max(0, max_retries)

    def _headers(self, extra: dict[str, str] | None) -> dict[str, str]:
        headers = dict(extra or {})
        correlation_id = current_correlation_id()
        if correlation_id:
            headers[CORRELATION_HEADER] = correlation_id
        api_key = current_api_key()
        if api_key and API_KEY_HEADER not in headers:
            headers[API_KEY_HEADER] = api_key
        return headers

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | list[tuple[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = await self._client.request(
                    method,
                    path,
                    json=json,
                    params=params,
                    headers=self._headers(headers),
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt < self._max_retries:
                    await asyncio.sleep(0.1 * (2**attempt))
                    continue
                raise UpstreamServiceError(
                    self._service_name, path, 0, f"network error: {exc}"
                ) from exc

            if response.status_code in RETRYABLE_STATUSES and attempt < self._max_retries:
                await asyncio.sleep(0.1 * (2**attempt))
                continue
            if not response.is_success:
                raise UpstreamServiceError(
                    self._service_name,
                    path,
                    response.status_code,
                    _error_message(response),
                )
            if not response.content:
                return None
            return response.json()

        raise UpstreamServiceError(
            self._service_name, path, 0, f"request failed: {last_error}"
        )

    async def close(self) -> None:
        await self._client.aclose()


def _error_message(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text[:300] or "unexpected response"
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
        if payload.get("detail"):
            return str(payload["detail"])
    return str(payload)[:300]
