from fastapi import APIRouter, Depends

from backend.api.deps import get_principal
from backend.core.security import Principal, RoleName
from backend.schemas.auth import Me

router = APIRouter(prefix="/v1", tags=["auth"])


@router.get("/me", response_model=Me)
async def me(principal: Principal = Depends(get_principal)) -> Me:
    return Me(
        key_id=principal.key_id,
        role=RoleName[principal.role.name],
        tenant=principal.tenant,
    )
