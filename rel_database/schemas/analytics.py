from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic_core import to_jsonable_python


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PageParams(BaseModel):
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)


def convert_to_json(value: Any) -> dict | list:
    result = to_jsonable_python(value)
    if isinstance(result, (dict, list)):
        return result
    return {"value": result}


class HeadcountSummary(ORMModel):
    total_employees: int


class StatusHeadcountSummary(ORMModel):
    status: str
    employee_count: int


class DepartmentSummary(ORMModel):
    department: str
    employee_count: int


class ActiveLeaveSummary(ORMModel):
    date: str
    employees_on_leave: int


class StatusSummary(ORMModel):
    status: str
    employee_count: int


class DepartmentCertificationSummary(ORMModel):
    department: str
    certification_count: int


class ExpiringCertification(ORMModel):
    employee_id: str
    employee_name: str
    email: str
    department: str
    certification: str
    expires_on: str


class SkillMatch(ORMModel):
    employee_id: str
    employee_name: str
    department: str
    matched_skills: list[str]
    match_score: float


class TurnoverSummary(ORMModel):
    department: str
    period_start: str
    period_end: str
    departures: int
    hires: int
    turnover_rate: float


class TrainingCompletion(ORMModel):
    employee_id: str
    employee_name: str
    program: str
    completed_on: str
    score: float | None
