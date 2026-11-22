from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ConversationTurn(BaseModel):
    model_config = ConfigDict(frozen=True)

    role: Literal["user", "assistant"]
    content: str


class EntityReference(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: Literal["employee_name", "employee_number", "email"]
    value: str
    display: str


class ConversationContext(BaseModel):
    turns: list[ConversationTurn] = Field(default_factory=list)
    summary: str = ""
    known_entities: list[EntityReference] = Field(default_factory=list)


class ContextResolution(BaseModel):
    question: str
    original_question: str
    entities: list[EntityReference] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification: str | None = None
