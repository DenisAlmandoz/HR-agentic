from fastapi import APIRouter, Depends

from backend.api.deps import get_chat_service, get_principal
from backend.core.security import Principal, Role, require_role
from backend.schemas.chat import ChatRequest, ChatResponse
from backend.services.chat import ChatService

router = APIRouter(prefix="/v1", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    service: ChatService = Depends(get_chat_service),
    principal: Principal = Depends(get_principal),
) -> ChatResponse:
    require_role(principal, Role.HR_VIEWER)
    return await service.ask(request, principal)
