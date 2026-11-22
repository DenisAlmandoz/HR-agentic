from datetime import date
from typing import Protocol
from uuid import UUID

from backend.core.errors import NotFoundError
from rel_database.enums import EmploymentStatus
from rel_database.models import Employee
from rel_database.repositories.employee import EmployeeRepository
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
    EmployeeCertificationEntry,
    EmployeeCertificationSummary,
    EmployeeDetail,
    EmployeeList,
    EmployeeLookupResult,
    EmployeeRead,
)


def _employee_read(employee: Employee) -> EmployeeRead:
    return EmployeeRead(
        id=employee.id,
        employee_number=employee.employee_number,
        first_name=employee.first_name,
        last_name=employee.last_name,
        email=employee.email,
        hire_date=employee.hire_date,
        employment_status=employee.employment_status,
        employment_type=employee.employment_type,
        department=employee.department.name,
        position=employee.position.title,
        location=employee.location.name,
    )


def _employee_detail(employee: Employee) -> EmployeeDetail:
    return EmployeeDetail(
        **_employee_read(employee).model_dump(),
        manager=employee.manager.full_name if employee.manager else None,
        skills=[link.skill.name for link in employee.skills],
        certifications=[link.certification.name for link in employee.certifications],
    )


def _employee_certification_entry(employee: EmployeeDetail) -> EmployeeCertificationEntry:
    return EmployeeCertificationEntry(
        employee_id=employee.id,
        employee_number=employee.employee_number,
        employee_name=f"{employee.first_name} {employee.last_name}",
        certification_count=len(employee.certifications),
        certifications=employee.certifications,
    )


class AnalyticsProvider(Protocol):
    """Data source contract consumed by the agent layer.

    Implemented in-process by :class:`EmployeeAnalyticsService` and remotely by the
    conversation service's HTTP client. Keeping this boundary at the analytics DTO
    level means no agent needs to know where HR data is stored.
    """

    async def list_employees(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        department: str | None = None,
        status: EmploymentStatus | None = None,
        skill: str | None = None,
    ) -> EmployeeList: ...

    async def get_employee(self, employee_id: UUID) -> EmployeeDetail: ...

    async def lookup_employee(
        self,
        *,
        employee_id: UUID | None = None,
        employee_number: str | None = None,
        email: str | None = None,
        name: str | None = None,
    ) -> EmployeeLookupResult: ...

    async def employee_certifications(
        self,
        *,
        employee_id: UUID | None = None,
        employee_number: str | None = None,
        email: str | None = None,
        name: str | None = None,
    ) -> EmployeeCertificationSummary: ...

    async def department_counts(self) -> list[DepartmentSummary]: ...

    async def headcount(self) -> HeadcountSummary: ...

    async def active_employee_count(self, status: str) -> StatusHeadcountSummary: ...

    async def status_counts(self) -> list[StatusSummary]: ...

    async def certification_counts_by_department(self) -> list[DepartmentCertificationSummary]: ...

    async def expiring_certifications(self, within_days: int = 90) -> list[ExpiringCertification]: ...

    async def skill_matches(self, skills: list[str], limit: int = 20) -> list[SkillMatch]: ...

    async def active_leave(self, on_date: date | None = None) -> ActiveLeaveSummary: ...

    async def turnover(
        self, start: date | None = None, end: date | None = None
    ) -> list[TurnoverSummary]: ...

    async def training_completions(self, program_name: str) -> list[TrainingCompletion]: ...


class EmployeeAnalyticsService:
    def __init__(self, repository: EmployeeRepository) -> None:
        self._repository = repository

    async def list_employees(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        department: str | None = None,
        status: EmploymentStatus | None = None,
        skill: str | None = None,
    ) -> EmployeeList:
        employees, total = await self._repository.list_employees(
            limit=limit, offset=offset, department=department, status=status, skill=skill
        )
        return EmployeeList(
            items=[_employee_read(employee) for employee in employees],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_employee(self, employee_id: UUID) -> EmployeeDetail:
        employee = await self._repository.get_with_details(employee_id)
        if employee is None:
            raise NotFoundError(f"Employee {employee_id} not found")
        return _employee_detail(employee)

    async def lookup_employee(
        self,
        *,
        employee_id: UUID | None = None,
        employee_number: str | None = None,
        email: str | None = None,
        name: str | None = None,
    ) -> EmployeeLookupResult:
        query = employee_id or employee_number or email or name or ""
        rows = await self._repository.lookup_employees(
            employee_id=employee_id,
            employee_number=employee_number,
            email=email,
            name=name,
        )
        if len(rows) == 1:
            return EmployeeLookupResult(query=str(query), employee=_employee_detail(rows[0]))
        return EmployeeLookupResult(query=str(query), matches=[_employee_read(row) for row in rows])

    async def employee_certifications(
        self,
        *,
        employee_id: UUID | None = None,
        employee_number: str | None = None,
        email: str | None = None,
        name: str | None = None,
    ) -> EmployeeCertificationSummary:
        lookup = await self.lookup_employee(
            employee_id=employee_id,
            employee_number=employee_number,
            email=email,
            name=name,
        )
        details: list[EmployeeDetail] = []
        if lookup.employee is not None:
            details.append(lookup.employee)
        else:
            for match in lookup.matches:
                employee = await self._repository.get_with_details(match.id)
                if employee is not None:
                    details.append(_employee_detail(employee))
        return EmployeeCertificationSummary(
            query=lookup.query,
            employees=[_employee_certification_entry(detail) for detail in details],
        )

    async def department_counts(self) -> list[DepartmentSummary]:
        rows = await self._repository.department_counts()
        return [
            DepartmentSummary(department=row.department, employee_count=row.employee_count)
            for row in rows
        ]

    async def headcount(self) -> HeadcountSummary:
        return HeadcountSummary(
            total_employees=sum(
                row.employee_count for row in await self._repository.department_counts()
            )
        )

    async def active_employee_count(self, status: str) -> StatusHeadcountSummary:
        normalized = status.upper()
        return StatusHeadcountSummary(
            status=normalized,
            employee_count=await self._repository.count_by_status(normalized),
        )

    async def status_counts(self) -> list[StatusSummary]:
        rows = await self._repository.status_counts()
        return [StatusSummary(status=row.status, employee_count=row.employee_count) for row in rows]

    async def certification_counts_by_department(self) -> list[DepartmentCertificationSummary]:
        rows = await self._repository.certification_counts_by_department()
        return [
            DepartmentCertificationSummary(
                department=row.department, certification_count=row.certification_count
            )
            for row in rows
        ]

    async def expiring_certifications(self, within_days: int = 90) -> list[ExpiringCertification]:
        rows = await self._repository.expiring_certifications(within_days=within_days)
        return [
            ExpiringCertification(
                employee_id=str(row.employee_id),
                employee_name=row.employee_name,
                email=row.email,
                department=row.department,
                certification=row.certification,
                expires_on=row.expires_on.isoformat(),
            )
            for row in rows
        ]

    async def skill_matches(self, skills: list[str], limit: int = 20) -> list[SkillMatch]:
        rows = await self._repository.skill_matches(skills, limit=limit)
        return [
            SkillMatch(
                employee_id=str(row.employee.id),
                employee_name=row.employee.full_name,
                department=row.employee.department.name,
                matched_skills=list(row.matched_skills),
                match_score=row.score,
            )
            for row in rows
        ]

    async def active_leave(self, on_date: date | None = None) -> ActiveLeaveSummary:
        return ActiveLeaveSummary(
            date=(on_date or date.today()).isoformat(),
            employees_on_leave=await self._repository.active_leave_count(on_date),
        )

    async def turnover(
        self, start: date | None = None, end: date | None = None
    ) -> list[TurnoverSummary]:
        rows = await self._repository.turnover_records(start, end)
        return [
            TurnoverSummary(
                department=row.department.name,
                period_start=row.period_start.isoformat(),
                period_end=row.period_end.isoformat(),
                departures=row.departures,
                hires=row.hires,
                turnover_rate=round(row.turnover_rate, 4),
            )
            for row in rows
        ]

    async def training_completions(self, program_name: str) -> list[TrainingCompletion]:
        rows = await self._repository.training_completions(program_name)
        return [
            TrainingCompletion(
                employee_id=str(row.employee_id),
                employee_name=row.employee_name,
                program=row.program,
                completed_on=row.completed_on.isoformat(),
                score=row.score,
            )
            for row in rows
        ]
