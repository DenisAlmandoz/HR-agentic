from datetime import date

from agents.services.employee_analytics_service import EmployeeAnalyticsService
from fastapi import APIRouter, Depends, Query
from rel_database.schemas.analytics import (
    ActiveLeaveSummary,
    DepartmentSummary,
    ExpiringCertification,
    SkillMatch,
    StatusSummary,
    TrainingCompletion,
    TurnoverSummary,
)

from backend.api.deps import get_analytics, get_principal
from backend.core.security import Principal, Role, require_role

router = APIRouter(prefix="/v1/analytics", tags=["analytics"])


@router.get("/departments", response_model=list[DepartmentSummary])
async def departments(
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[DepartmentSummary]:
    require_role(principal, Role.HR_VIEWER)
    return await service.department_counts()


@router.get("/statuses", response_model=list[StatusSummary])
async def statuses(
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[StatusSummary]:
    require_role(principal, Role.HR_VIEWER)
    return await service.status_counts()


@router.get("/certifications/expiring", response_model=list[ExpiringCertification])
async def expiring_certifications(
    within_days: int = Query(default=90, ge=1, le=365),
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[ExpiringCertification]:
    require_role(principal, Role.HR_VIEWER)
    return await service.expiring_certifications(within_days)


@router.get("/leave/active", response_model=ActiveLeaveSummary)
async def active_leave(
    on_date: date | None = None,
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> ActiveLeaveSummary:
    require_role(principal, Role.HR_VIEWER)
    return await service.active_leave(on_date)


@router.get("/skills/match", response_model=list[SkillMatch])
async def skill_match(
    skills: list[str] = Query(default_factory=list),
    limit: int = Query(default=20, ge=1, le=100),
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[SkillMatch]:
    require_role(principal, Role.HR_VIEWER)
    return await service.skill_matches(skills, limit)


@router.get("/turnover", response_model=list[TurnoverSummary])
async def turnover(
    start: date | None = None,
    end: date | None = None,
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[TurnoverSummary]:
    require_role(principal, Role.HR_VIEWER)
    return await service.turnover(start, end)


@router.get("/training/completions", response_model=list[TrainingCompletion])
async def training_completions(
    program: str = Query(min_length=2),
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> list[TrainingCompletion]:
    require_role(principal, Role.HR_VIEWER)
    return await service.training_completions(program)
