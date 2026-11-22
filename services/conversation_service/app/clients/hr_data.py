from datetime import date
from uuid import UUID

from hr_services_common.contracts import SqlExecutionResponse
from hr_services_common.http import ServiceHttpClient
from rel_database.enums import EmploymentStatus
from rel_database.schemas.analytics import (
    ActiveLeaveSummary,
    DepartmentCertificationSummary,
    DepartmentSummary,
    ExpiringCertification,
    HeadcountSummary,
    SkillMatch,
    StatusHeadcountSummary,
    StatusSummary,
    TrainingCompletion,
    TurnoverSummary,
)
from rel_database.schemas.employee import (
    EmployeeCertificationSummary,
    EmployeeDetail,
    EmployeeList,
    EmployeeLookupResult,
)


class HRDataClient:
    """HTTP implementation of the analytics + SQL contracts used by the agents."""

    def __init__(self, client: ServiceHttpClient) -> None:
        self._http = client

    async def passthrough(self, method: str, path: str, **kwargs: object) -> object:
        return await self._http.request(method, path, **kwargs)

    async def list_employees(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        department: str | None = None,
        status: EmploymentStatus | None = None,
        skill: str | None = None,
    ) -> EmployeeList:
        payload = await self._http.request(
            "GET",
            "/api/v1/employees",
            params={
                "limit": limit,
                "offset": offset,
                "department": department,
                "status": status.value if status else None,
                "skill": skill,
            },
        )
        return EmployeeList.model_validate(payload)

    async def get_employee(self, employee_id: UUID) -> EmployeeDetail:
        payload = await self._http.request("GET", f"/api/v1/employees/{employee_id}")
        return EmployeeDetail.model_validate(payload)

    async def lookup_employee(
        self,
        *,
        employee_id: UUID | None = None,
        employee_number: str | None = None,
        email: str | None = None,
        name: str | None = None,
    ) -> EmployeeLookupResult:
        body: dict[str, str] = {}
        if employee_id:
            body["employee_id"] = str(employee_id)
        if employee_number:
            body["employee_number"] = employee_number
        if email:
            body["email"] = email
        if name:
            body["name"] = name
        payload = await self._http.request("POST", "/api/v1/employees/lookup", json=body)
        return EmployeeLookupResult.model_validate(payload)

    async def employee_certifications(
        self,
        *,
        employee_id: UUID | None = None,
        employee_number: str | None = None,
        email: str | None = None,
        name: str | None = None,
    ) -> EmployeeCertificationSummary:
        body: dict[str, str] = {}
        if employee_id:
            body["employee_id"] = str(employee_id)
        if employee_number:
            body["employee_number"] = employee_number
        if email:
            body["email"] = email
        if name:
            body["name"] = name
        payload = await self._http.request("POST", "/api/v1/employees/certifications", json=body)
        return EmployeeCertificationSummary.model_validate(payload)

    async def department_counts(self) -> list[DepartmentSummary]:
        payload = await self._http.request("GET", "/api/v1/analytics/departments")
        return [DepartmentSummary.model_validate(item) for item in payload]

    async def headcount(self) -> HeadcountSummary:
        payload = await self._http.request("GET", "/api/v1/analytics/headcount")
        return HeadcountSummary.model_validate(payload)

    async def active_employee_count(self, status: str) -> StatusHeadcountSummary:
        payload = await self._http.request(
            "GET", "/api/v1/analytics/status-count", params={"status": status}
        )
        return StatusHeadcountSummary.model_validate(payload)

    async def status_counts(self) -> list[StatusSummary]:
        payload = await self._http.request("GET", "/api/v1/analytics/statuses")
        return [StatusSummary.model_validate(item) for item in payload]

    async def certification_counts_by_department(self) -> list[DepartmentCertificationSummary]:
        payload = await self._http.request("GET", "/api/v1/analytics/certifications/counts")
        return [DepartmentCertificationSummary.model_validate(item) for item in payload]

    async def expiring_certifications(self, within_days: int = 90) -> list[ExpiringCertification]:
        payload = await self._http.request(
            "GET",
            "/api/v1/analytics/certifications/expiring",
            params={"within_days": within_days},
        )
        return [ExpiringCertification.model_validate(item) for item in payload]

    async def skill_matches(self, skills: list[str], limit: int = 20) -> list[SkillMatch]:
        payload = await self._http.request(
            "GET",
            "/api/v1/analytics/skills/match",
            params=[("skills", skill) for skill in skills] + [("limit", limit)],
        )
        return [SkillMatch.model_validate(item) for item in payload]

    async def active_leave(self, on_date: date | None = None) -> ActiveLeaveSummary:
        payload = await self._http.request(
            "GET",
            "/api/v1/analytics/leave/active",
            params={"on_date": on_date.isoformat()} if on_date else None,
        )
        return ActiveLeaveSummary.model_validate(payload)

    async def turnover(
        self, start: date | None = None, end: date | None = None
    ) -> list[TurnoverSummary]:
        params: dict[str, str] = {}
        if start:
            params["start"] = start.isoformat()
        if end:
            params["end"] = end.isoformat()
        payload = await self._http.request(
            "GET",
            "/api/v1/analytics/turnover",
            params=params or None,
        )
        return [TurnoverSummary.model_validate(item) for item in payload]

    async def training_completions(self, program_name: str) -> list[TrainingCompletion]:
        payload = await self._http.request(
            "GET",
            "/api/v1/analytics/training/completions",
            params={"program": program_name},
        )
        return [TrainingCompletion.model_validate(item) for item in payload]

    async def execute_validated(self, sql: str, *, row_limit: int = 100) -> dict:
        payload = await self._http.request(
            "POST",
            "/api/v1/analytics/sql",
            json={"sql": sql, "row_limit": row_limit},
        )
        result = SqlExecutionResponse.model_validate(payload)
        return result.model_dump(exclude_none=True)
