from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ConversationSessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ConversationSessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sequence: int
    role: str
    content: str
    resolved_question: str | None = None
    route: str | None = None
    degraded: bool = False
    created_at: datetime


class ConversationHistoryRead(BaseModel):
    session_id: UUID
    title: str
    summary: str
    messages: list[ConversationMessageRead] = Field(default_factory=list)


class ConversationSessionList(BaseModel):
    items: list[ConversationSessionRead] = Field(default_factory=list)
    total: int = 0
