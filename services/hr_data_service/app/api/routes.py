from datetime import date
from uuid import UUID

from agents.services.employee_analytics_service import EmployeeAnalyticsService
from backend.core.security import Principal, Role, require_role
from fastapi import APIRouter, Depends, Query
from hr_services_common.contracts import (
    EmployeeLookupRequest,
    SqlExecutionRequest,
    SqlExecutionResponse,
)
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

from app.api.deps import get_analytics, get_principal, get_sql_executor
from app.services.sql import DatabaseSqlExecutor, InvalidSqlError

router = APIRouter(tags=["hr-data"])


def _viewer(principal: Principal) -> None:
    require_role(principal, Role.HR_VIEWER)


@router.get("/employees", response_model=EmployeeList)
async def list_employees(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    department: str | None = None,
    status: EmploymentStatus | None = None,
    skill: str | None = None,
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> EmployeeList:
    _viewer(principal)
    return await service.list_employees(
        limit=limit, offset=offset, department=department, status=status, skill=skill
    )


@router.get("/employees/{employee_id}", response_model=EmployeeDetail)
async def get_employee(
    employee_id: UUID,
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> EmployeeDetail:
    _viewer(principal)
    return await service.get_employee(employee_id)


@router.post("/employees/lookup", response_model=EmployeeLookupResult)
async def lookup_employee(
    request: EmployeeLookupRequest,
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> EmployeeLookupResult:
    _viewer(principal)
    return await service.lookup_employee(**request.model_dump(exclude_none=True))


@router.post("/employees/certifications", response_model=EmployeeCertificationSummary)
async def employee_certifications(
    request: EmployeeLookupRequest,
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> EmployeeCertificationSummary:
    _viewer(principal)
    return await service.employee_certifications(**request.model_dump(exclude_none=True))


@router.get("/departments", response_model=list[DepartmentSummary])
async def departments(
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[DepartmentSummary]:
    _viewer(principal)
    return await service.department_counts()


@router.get("/analytics/departments", response_model=list[DepartmentSummary])
async def analytics_departments(
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[DepartmentSummary]:
    return await departments(service, principal)


@router.get("/analytics/statuses", response_model=list[StatusSummary])
async def analytics_statuses(
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[StatusSummary]:
    _viewer(principal)
    return await service.status_counts()


@router.get("/analytics/certifications/expiring", response_model=list[ExpiringCertification])
async def expiring_certifications(
    within_days: int = Query(default=90, ge=1, le=365),
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[ExpiringCertification]:
    _viewer(principal)
    return await service.expiring_certifications(within_days)


@router.get("/analytics/certifications/counts", response_model=list[DepartmentCertificationSummary])
async def certification_counts(
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[DepartmentCertificationSummary]:
    _viewer(principal)
    return await service.certification_counts_by_department()


@router.get("/analytics/headcount", response_model=HeadcountSummary)
async def headcount(
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> HeadcountSummary:
    _viewer(principal)
    return await service.headcount()


@router.get("/analytics/status-count", response_model=StatusHeadcountSummary)
async def status_count(
    status: str = "ACTIVE",
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> StatusHeadcountSummary:
    _viewer(principal)
    return await service.active_employee_count(status)


@router.get("/analytics/leave/active", response_model=ActiveLeaveSummary)
async def active_leave(
    on_date: date | None = None,
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> ActiveLeaveSummary:
    _viewer(principal)
    return await service.active_leave(on_date)


@router.get("/analytics/skills/match", response_model=list[SkillMatch])
async def skill_match(
    skills: list[str] = Query(default_factory=list),
    limit: int = Query(default=20, ge=1, le=100),
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[SkillMatch]:
    _viewer(principal)
    return await service.skill_matches(skills, limit)


@router.get("/analytics/turnover", response_model=list[TurnoverSummary])
async def turnover(
    start: date | None = None,
    end: date | None = None,
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[TurnoverSummary]:
    _viewer(principal)
    return await service.turnover(start, end)


@router.get("/analytics/training/completions", response_model=list[TrainingCompletion])
async def training_completions(
    program: str = Query(min_length=2),
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[TrainingCompletion]:
    _viewer(principal)
    return await service.training_completions(program)


@router.post("/analytics/sql", response_model=SqlExecutionResponse)
async def execute_sql(
    request: SqlExecutionRequest,
    executor: DatabaseSqlExecutor = Depends(get_sql_executor),
    principal: Principal = Depends(get_principal),
) -> SqlExecutionResponse:
    _viewer(principal)
    try:
        return DatabaseSqlExecutor.to_contract(
            await executor.execute_validated(request.sql, row_limit=request.row_limit)
        )
    except InvalidSqlError as exc:
        return SqlExecutionResponse(error=str(exc))
