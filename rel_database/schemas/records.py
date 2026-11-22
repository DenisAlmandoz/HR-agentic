from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from rel_database.models import Employee


class RecordModel(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)


class DepartmentCount(RecordModel):
    department_id: UUID
    department: str
    employee_count: int


class StatusCount(RecordModel):
    status: str
    employee_count: int


class DepartmentCertificationCount(RecordModel):
    department: str
    certification_count: int


class ExpiringCertificationRow(RecordModel):
    employee_id: UUID
    employee_name: str
    email: str
    department: str
    certification: str
    expires_on: date


class SkillMatchRow(RecordModel):
    employee: Employee
    matched_skills: tuple[str, ...]
    score: float


class TrainingCompletionRow(RecordModel):
    employee_id: UUID
    employee_name: str
    program: str
    completed_on: date
    score: float | None
