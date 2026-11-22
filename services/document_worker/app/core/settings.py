from functools import lru_cache

from hr_services_common.messaging import BrokerType
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="HR_WORKER_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    broker: BrokerType = BrokerType.LOCAL
    service_bus_connection_string: str | None = None
    service_bus_queue: str = "document-ingestion"
    local_queue_path: str = "./.worker_queue"
    poll_interval_seconds: float = 0.5
    max_attempts: int = 3

    knowledge_service_url: str = "http://knowledge-service:8000"
    api_key: str = "dev-admin-key"
    request_timeout_seconds: float = 15.0
    http_max_retries: int = 3

    ingest_max_chunk_chars: int = 1200
    ingest_chunk_overlap: int = 150
    allowed_source_root: str = "."


@lru_cache(maxsize=1)
def get_settings() -> WorkerSettings:
    return WorkerSettings()
