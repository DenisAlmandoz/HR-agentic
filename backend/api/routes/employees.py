from uuid import UUID

from agents.services.employee_analytics_service import EmployeeAnalyticsService
from fastapi import APIRouter, Depends, Query
from rel_database.enums import EmploymentStatus
from rel_database.schemas.employee import EmployeeDetail, EmployeeList

from backend.api.deps import get_analytics, get_principal
from backend.core.security import Principal, Role, require_role

router = APIRouter(prefix="/v1/employees", tags=["employees"])


@router.get("", response_model=EmployeeList)
async def list_employees(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    department: str | None = None,
    status: EmploymentStatus | None = None,
    skill: str | None = None,
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> EmployeeList:
    require_role(principal, Role.HR_VIEWER)
    return await service.list_employees(
        limit=limit, offset=offset, department=department, status=status, skill=skill
    )


@router.get("/{employee_id}", response_model=EmployeeDetail)
async def get_employee(
    employee_id: UUID,
    service: EmployeeAnalyticsService = Depends(get_analytics),
    principal: Principal = Depends(get_principal),
) -> EmployeeDetail:
    require_role(principal, Role.HR_VIEWER)
    return await service.get_employee(employee_id)
