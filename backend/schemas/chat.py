from uuid import UUID

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=4000)
    session_id: UUID | None = None
    tenant: str | None = None


class Citation(BaseModel):
    policy_id: UUID
    title: str
    category: str
    chunk_index: int
    excerpt: str


class AgentStep(BaseModel):
    agent: str
    step: str
    operation: str | None = None


class ChatResponse(BaseModel):
    answer: str
    session_id: UUID
    route: str
    citations: list[Citation] = Field(default_factory=list)
    steps: list[AgentStep] = Field(default_factory=list)
    data: dict | list | None = None
    degraded: bool = False
