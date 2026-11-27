from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AgentTrace(BaseModel):
    model_config = ConfigDict(frozen=True)

    agent: str
    step: str
    operation: str


class AgentObservation(BaseModel):
    model_config = ConfigDict(frozen=True)

    step: str
    agent: str
    operation: str = ""
    status: Literal["ok", "empty", "error", "insufficient"]
    summary: str
    data: dict | list | None = None


class StateModel(BaseModel):
    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)


class AgentState(StateModel):
    question: str
    original_question: str = ""
    session_id: str | None = None
    history: list[dict] = Field(default_factory=list)
    context_summary: str = ""
    known_entities: list[dict] = Field(default_factory=list)
    resolved_question: str = ""
    needs_clarification: bool = False
    clarification: str | None = None
    route: Literal["structured", "policy", "hybrid", "report"] | None = None
    steps: list[str] = Field(default_factory=list)
    step_index: int = 0
    next_step: str = "done"
    plan: dict = Field(default_factory=dict)
    data: dict | list | None = None
    collected: dict[str, dict | list | None] = Field(default_factory=dict)
    trace: list[dict] = Field(default_factory=list)
    retrieved: list[dict] = Field(default_factory=list)
    citations: list[dict] = Field(default_factory=list)
    observations: list[dict] = Field(default_factory=list)
    last_result: dict | None = None
    replan_count: int = 0
    answer: str = ""
    error: str | None = None
