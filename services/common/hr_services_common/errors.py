class ServiceError(Exception):
    """Base class for errors with a stable wire-level code."""

    code = "internal_error"
    status_code = 500


class UpstreamServiceError(ServiceError):
    code = "upstream_error"
    status_code = 502

    def __init__(
        self, service: str, path: str, status_code: int, message: str
    ) -> None:
        self.service = service
        self.path = path
        self.upstream_status_code = status_code
        super().__init__(f"{service} request to {path} failed ({status_code}): {message}")


class UnavailableError(ServiceError):
    code = "service_unavailable"
    status_code = 503
