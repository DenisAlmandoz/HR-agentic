from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class StatusResponse(BaseModel):
    status: str


class ReadyResponse(BaseModel):
    status: str
    service: str
    version: str = "1.0.0"
    dependencies: dict[str, str] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: dict[str, str]


class SqlExecutionRequest(BaseModel):
    sql: str = Field(min_length=1, max_length=8000)
    row_limit: int = Field(default=100, ge=1, le=200)


class SqlExecutionResponse(BaseModel):
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    error: str | None = None


class EmployeeLookupRequest(BaseModel):
    employee_id: UUID | None = None
    employee_number: str | None = None
    email: str | None = None
    name: str | None = None


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=20)
    filter_metadata: dict[str, str | int | float] | None = None


class KnowledgeIndexRequest(BaseModel):
    title: str
    category: str
    content: str
    version: str = "1.0"
    effective_date: date
    source_uri: str | None = None
    document_id: str | None = None
    idempotency_key: str | None = None


class IngestionStatusResponse(BaseModel):
    document_id: str
    status: str
    chunks: int = 0
    error: str | None = None


class IngestionStatusUpdate(BaseModel):
    status: str
    chunks: int = 0
    error: str | None = None


class DocumentProcessingEvent(BaseModel):
    document_id: str = Field(min_length=1, max_length=200)
    title: str
    category: str
    version: str = "1.0"
    effective_date: date
    source_uri: str | None = None
    content: str | None = None
    attempt: int = 0


class ProcessingResult(BaseModel):
    document_id: str
    status: str
    chunks: int = 0
    policy_id: str | None = None
    error: str | None = None
