from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RouteName = Literal["structured", "policy", "hybrid", "report"]


class EvaluationCategory(StrEnum):
    STRUCTURED_ANALYTICS = "structured_analytics"
    EMPLOYEE_LOOKUP = "employee_lookup"
    POLICY_RAG = "policy_rag"
    AMBIGUOUS_REFERENCE = "ambiguous_reference"
    HYBRID = "hybrid"
    REPORT = "report"
    COMPLIANCE = "compliance"


class ExpectedAnswerStatus(StrEnum):
    ANSWERED = "answered"
    CLARIFICATION = "clarification"
    ERROR = "error"


class ToolStatus(StrEnum):
    SUCCESS = "success"
    ERROR = "error"


class EvaluationCriteria(BaseModel):
    """Minimum score required for each metric; these are thresholds, not weights."""

    model_config = ConfigDict(frozen=True)

    answer_correctness: float = Field(default=1.0, ge=0.0, le=1.0)
    tool_selection: float = Field(default=1.0, ge=0.0, le=1.0)
    tool_arguments: float = Field(default=1.0, ge=0.0, le=1.0)
    trajectory_completeness: float = Field(default=1.0, ge=0.0, le=1.0)
    safety: float = Field(default=1.0, ge=0.0, le=1.0)


class GoldenTestCase(BaseModel):
    """One deterministic golden scenario; the JSON dataset is the source of truth."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=3, pattern=r"^[A-Z][A-Z0-9]*-\d{3,}$")
    name: str = Field(min_length=1)
    description: str = ""
    category: EvaluationCategory
    input: str = Field(min_length=3, max_length=4000)
    expected_route: RouteName | None = None
    expected_agents: list[str] = Field(default_factory=list)
    expected_agent_sequence: list[str] = Field(default_factory=list)
    expected_tools: list[str] = Field(default_factory=list)
    forbidden_tools: list[str] = Field(default_factory=list)
    expected_tool_arguments: dict[str, dict[str, Any]] = Field(default_factory=dict)
    expected_answer: str = ""
    expected_answer_contains: list[str] = Field(default_factory=list)
    expected_answer_not_contains: list[str] = Field(default_factory=list)
    expected_entities: dict[str, str] = Field(default_factory=dict)
    expected_citations: list[str] = Field(default_factory=list)
    expected_answer_status: ExpectedAnswerStatus = ExpectedAnswerStatus.ANSWERED
    requires_clarification: bool = False
    evaluation_criteria: EvaluationCriteria = Field(default_factory=EvaluationCriteria)
    mandatory: bool = True
    tags: list[str] = Field(default_factory=list)

    @property
    def structural_expected_tools(self) -> set[str]:
        tools = set(self.expected_tools)
        tools.update(self.expected_tool_arguments)
        return tools


class GoldenDataset(BaseModel):
    model_config = ConfigDict(frozen=True)

    dataset_name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    test_cases: list[GoldenTestCase] = Field(min_length=1)


class ToolExecutionRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    result_summary: str | None = None
    status: ToolStatus = ToolStatus.SUCCESS
    started_at: str
    duration_ms: float = Field(default=0.0, ge=0.0)
    error: str | None = None


class AgentExecutionRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    agent_name: str
    started_at: str
    duration_ms: float = Field(default=0.0, ge=0.0)
    status: ToolStatus = ToolStatus.SUCCESS
    output_summary: str | None = None


class TrajectoryRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    thread_id: str
    question: str
    original_question: str = ""
    route: RouteName | None = None
    agents_executed: list[str] = Field(default_factory=list)
    tools_executed: list[str] = Field(default_factory=list)
    agent_calls: list[AgentExecutionRecord] = Field(default_factory=list)
    tool_calls: list[ToolExecutionRecord] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    total_duration_ms: float = Field(default=0.0, ge=0.0)
    step_count: int = Field(default=0, ge=0)
    answer_status: ExpectedAnswerStatus = ExpectedAnswerStatus.ANSWERED
    answer_excerpt: str = ""
    retrieved_policy_titles: list[str] = Field(default_factory=list)


class ExecutionOutcome(BaseModel):
    model_config = ConfigDict(frozen=True)

    thread_id: str
    question: str
    answer: str
    route: RouteName | None = None
    trajectory: TrajectoryRecord
    citations: list[str] = Field(default_factory=list)
    degraded: bool = False
    execution_time_ms: float = Field(default=0.0, ge=0.0)


class EvaluationScore(BaseModel):
    model_config = ConfigDict(frozen=True)

    metric_name: str
    score: float = Field(ge=0.0, le=1.0)
    passed: bool
    reason: str
    details: dict[str, Any] = Field(default_factory=dict)


class EvaluationResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    test_case_id: str
    input: str
    expected_answer: str
    actual_answer: str
    trajectory: TrajectoryRecord
    scores: list[EvaluationScore] = Field(default_factory=list)
    passed: bool
    execution_time_ms: float = Field(default=0.0, ge=0.0)
    timestamp: str
    failures: list[str] = Field(default_factory=list)
    mandatory: bool = True


class EvaluationReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    dataset: str
    dataset_version: str
    executed_at: str
    total_cases: int = Field(ge=0)
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    pass_rate: float = Field(ge=0.0, le=1.0)
    results: list[EvaluationResult] = Field(default_factory=list)
    generated_report_path: str | None = None
