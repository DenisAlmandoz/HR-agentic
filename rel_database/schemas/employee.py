from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from rel_database.enums import EmploymentStatus, EmploymentType


class EmployeeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_number: str
    first_name: str
    last_name: str
    email: str
    hire_date: date
    employment_status: EmploymentStatus
    employment_type: EmploymentType
    department: str
    position: str
    location: str


class EmployeeDetail(EmployeeRead):
    manager: str | None = None
    skills: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)


class EmployeeLookupResult(BaseModel):
    query: str
    employee: EmployeeDetail | None = None
    matches: list[EmployeeRead] = Field(default_factory=list)


class EmployeeCertificationEntry(BaseModel):
    employee_id: UUID
    employee_number: str
    employee_name: str
    certification_count: int
    certifications: list[str] = Field(default_factory=list)


class EmployeeCertificationSummary(BaseModel):
    query: str
    employees: list[EmployeeCertificationEntry] = Field(default_factory=list)


class EmployeeList(BaseModel):
    items: list[EmployeeRead]
    total: int
    limit: int
    offset: int
