from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from backend.api.deps import (
    get_conversation_history_service,
    get_conversation_session_service,
    get_principal,
)
from backend.core.security import Principal, Role, require_role
from backend.schemas.conversation import (
    ConversationHistoryRead,
    ConversationSessionCreate,
    ConversationSessionList,
    ConversationSessionRead,
)
from backend.services.conversation_history import ConversationHistoryService
from backend.services.conversation_sessions import ConversationSessionService

router = APIRouter(prefix="/v1/conversations", tags=["conversations"])


@router.post("", response_model=ConversationSessionRead, status_code=201)
async def create_conversation(
    request: ConversationSessionCreate,
    service: ConversationSessionService = Depends(get_conversation_session_service),
    principal: Principal = Depends(get_principal),
) -> ConversationSessionRead:
    require_role(principal, Role.HR_VIEWER)
    session = await service.create(principal, request.title)
    return ConversationSessionRead.model_validate(session)


@router.get("", response_model=ConversationSessionList)
async def list_conversations(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    service: ConversationSessionService = Depends(get_conversation_session_service),
    principal: Principal = Depends(get_principal),
) -> ConversationSessionList:
    require_role(principal, Role.HR_VIEWER)
    items, total = await service.list_owned(principal, limit=limit, offset=offset)
    return ConversationSessionList(
        items=[ConversationSessionRead.model_validate(item) for item in items],
        total=total,
    )


@router.get("/{session_id}", response_model=ConversationSessionRead)
async def get_conversation(
    session_id: UUID,
    service: ConversationSessionService = Depends(get_conversation_session_service),
    principal: Principal = Depends(get_principal),
) -> ConversationSessionRead:
    require_role(principal, Role.HR_VIEWER)
    return ConversationSessionRead.model_validate(
        await service.require_owned(session_id, principal)
    )


@router.get("/{session_id}/messages", response_model=ConversationHistoryRead)
async def get_messages(
    session_id: UUID,
    sessions: ConversationSessionService = Depends(get_conversation_session_service),
    history: ConversationHistoryService = Depends(get_conversation_history_service),
    principal: Principal = Depends(get_principal),
) -> ConversationHistoryRead:
    require_role(principal, Role.HR_VIEWER)
    session = await sessions.require_owned(session_id, principal)
    return await history.get_history(session)


@router.delete("/{session_id}", status_code=204)
async def delete_conversation(
    session_id: UUID,
    service: ConversationSessionService = Depends(get_conversation_session_service),
    principal: Principal = Depends(get_principal),
) -> Response:
    require_role(principal, Role.HR_VIEWER)
    await service.delete(session_id, principal)
    return Response(status_code=204)
