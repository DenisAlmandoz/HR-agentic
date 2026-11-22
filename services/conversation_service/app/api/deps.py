from backend.core.security import Principal
from backend.services.chat import ChatService
from backend.services.conversation_history import ConversationHistoryService
from backend.services.conversation_sessions import ConversationSessionService
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.container import ConversationContext, api_key_header, get_context, get_session
from app.services.chat import build_chat_service, build_history_service, build_session_service


def get_principal(
    context: ConversationContext = Depends(get_context),
    api_key: str | None = Depends(api_key_header),
) -> Principal:
    return context.api_keys.authenticate(api_key)


def get_session_service(
    context: ConversationContext = Depends(get_context),
    session: AsyncSession = Depends(get_session),
) -> ConversationSessionService:
    return build_session_service(context, session)


def get_history_service(
    context: ConversationContext = Depends(get_context),
    session: AsyncSession = Depends(get_session),
) -> ConversationHistoryService:
    return build_history_service(context, session)


def get_chat_service(
    context: ConversationContext = Depends(get_context),
    session: AsyncSession = Depends(get_session),
) -> ChatService:
    return build_chat_service(context, session)
