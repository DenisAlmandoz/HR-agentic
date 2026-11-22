from enum import StrEnum
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    DEV = "dev"
    PROD = "prod"


class ChromaMode(StrEnum):
    LOCAL = "local"
    HTTP = "http"
    MEMORY = "memory"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="HR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Environment = Environment.LOCAL
    debug: bool = False
    log_level: str = "INFO"

    database_url: str = "postgresql+asyncpg://hr:hr@localhost:5432/hr_platform"
    database_url_sync: str = "postgresql+psycopg://hr:hr@localhost:5432/hr_platform"
    db_pool_size: int = 10
    db_max_overflow: int = 20

    conversation_database_url: str | None = None
    checkpoint_database_url: str | None = None

    document_broker: str = "local"
    document_service_bus_connection_string: str | None = None
    document_service_bus_queue: str = "document-ingestion"
    document_local_queue_path: str = "./.worker_queue"

    hr_data_service_url: str = "http://hr-data-service:8000"
    knowledge_service_url: str = "http://knowledge-service:8000"
    request_timeout_seconds: float = 10.0
    http_max_retries: int = 3

    service_name: str = "hr-ai-platform"
    mlflow_tracking_uri: str | None = None
    mlflow_experiment_name: str = "hr-agentic"

    chroma_mode: ChromaMode = ChromaMode.LOCAL
    chroma_host: str = "localhost"
    chroma_port: int = 8000
    chroma_collection: str = "hr_policies"
    chroma_path: str = "./chroma_data"

    llm_provider: str = "grok"
    llm_api_key: str | None = None
    llm_base_url: str = "https://api.x.ai/v1"
    llm_model: str = "grok-4-fast-non-reasoning"
    llm_temperature: float = 0.0
    llm_timeout_seconds: float = 30.0
    llm_max_tokens: int = 2048

    embedding_provider: str = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 384

    api_keys: dict[str, dict[str, str]] = Field(default_factory=dict)
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    ingest_max_chunk_chars: int = 1200
    ingest_chunk_overlap: int = 150
    seed_employee_count: int = 1000
    fabric_webhook_url: str | None = None
    conversation_history_limit: int = 20
    conversation_summary_threshold: int = 12

    agent_tracing_enabled: bool = True
    agent_evaluation_enabled: bool = True
    agent_evaluation_results_dir: str = "evals/results"
    agent_evaluation_dataset_path: str = "evals/datasets/hr_golden_dataset.json"

    @field_validator("llm_temperature")
    @classmethod
    def validate_temperature(cls, value: float) -> float:
        if not 0.0 <= value <= 2.0:
            msg = "HR_LLM_TEMPERATURE must be between 0 and 2"
            raise ValueError(msg)
        return value

    @property
    def is_test(self) -> bool:
        return self.environment is Environment.TEST


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
