from agents.models import HRReport
from agents.tools.report import ReportService
from fastapi import APIRouter, Depends

from backend.api.deps import get_principal, get_report_service
from backend.core.security import Principal, Role, require_role

router = APIRouter(prefix="/v1", tags=["reports"])


@router.post("/reports")
async def generate_report(
    topic: str,
    service: ReportService = Depends(get_report_service),
    principal: Principal = Depends(get_principal),
) -> HRReport:
    require_role(principal, Role.HR_ANALYST)
    return await service.build(topic)
