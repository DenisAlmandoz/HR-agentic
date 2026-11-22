class HRPlatformError(Exception):
    code = "internal_error"
    status_code = 500


class ForbiddenError(HRPlatformError):
    code = "forbidden"
    status_code = 403


class NotFoundError(HRPlatformError):
    code = "not_found"
    status_code = 404


class BadRequestError(HRPlatformError):
    code = "bad_request"
    status_code = 400


class ConfigurationError(HRPlatformError):
    code = "configuration_error"
    status_code = 500


class AgentError(HRPlatformError):
    code = "agent_error"
    status_code = 502


class IngestionError(HRPlatformError):
    code = "ingestion_error"
    status_code = 422
