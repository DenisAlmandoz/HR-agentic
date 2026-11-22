from datetime import date
from uuid import UUID

from pydantic import BaseModel
from rel_database.enums import PolicyStatus


class PolicyRead(BaseModel):
    id: UUID
    title: str
    category: str
    version: str
    effective_date: date
    status: PolicyStatus


class PolicySearchHit(BaseModel):
    policy_id: UUID
    title: str
    category: str
    chunk_index: int
    content: str
    score: float


class PolicySearchResponse(BaseModel):
    hits: list[PolicySearchHit]
    query: str


class IngestRequest(BaseModel):
    title: str
    category: str
    content: str
    version: str = "1.0"
    effective_date: date
    source_uri: str | None = None


class IngestResponse(BaseModel):
    policy_id: UUID
    chunks: int
    indexed: bool
