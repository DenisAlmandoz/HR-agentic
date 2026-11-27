from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from rel_database.schemas.analytics import (
    DepartmentSummary,
    ExpiringCertification,
    StatusSummary,
    TurnoverSummary,
)
from vector_database.schemas.policy import PolicySearchHit


class OperationName(StrEnum):
    EMPLOYEE_LOOKUP = "employee_lookup"
    EMPLOYEE_CERTIFICATIONS = "employee_certifications"
    SQL_QUERY = "sql_query"
    CERTIFICATION_COUNTS_BY_DEPARTMENT = "certification_counts_by_department"
    DEPARTMENT_COUNTS = "department_counts"
    STATUS_COUNTS = "status_counts"
    ACTIVE_EMPLOYEE_COUNT = "active_employee_count"
    HEADCOUNT = "headcount"
    EXPIRING_CERTIFICATIONS = "expiring_certifications"
    SKILL_MATCH = "skill_match"
    ACTIVE_LEAVE = "active_leave"
    TURNOVER = "turnover"
    TRAINING_COMPLETIONS = "training_completions"
    LEAVE_COMPLIANCE = "leave_compliance"
    TRAINING_GAPS = "training_gaps"


class QueryPlan(BaseModel):
    model_config = ConfigDict(frozen=True)

    operation: OperationName
    arguments: dict[str, Any] = Field(default_factory=dict)


class SupervisorPlan(BaseModel):
    model_config = ConfigDict(frozen=True)

    route: Literal["structured", "policy", "hybrid", "report"]
    steps: list[str] = Field(min_length=1, max_length=4)


class PolicyCitation(BaseModel):
    model_config = ConfigDict(frozen=True)

    policy_id: str
    title: str
    category: str
    chunk_index: int
    excerpt: str


class ToolResult(BaseModel):
    plan: QueryPlan | None = None
    data: dict | list | None = None
    retrieved: list[dict] = Field(default_factory=list)
    citations: list[PolicyCitation] = Field(default_factory=list)


class HRReport(BaseModel):
    topic: str
    headcount_by_department: list[DepartmentSummary] = Field(default_factory=list)
    employment_status: list[StatusSummary] = Field(default_factory=list)
    expiring_certifications_90d: list[ExpiringCertification] = Field(default_factory=list)
    turnover: list[TurnoverSummary] = Field(default_factory=list)
    policy_references: list[PolicySearchHit] = Field(default_factory=list)
    export_target: str | None = None


class SqlQueryPlan(BaseModel):
    model_config = ConfigDict(frozen=True)

    sql: str
    explanation: str = ""


class SqlResult(BaseModel):
    question: str
    sql: str
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    error: str | None = None


class ComposeResult(BaseModel):
    answer: str
    data: dict | list | None = None
    error: str | None = None
