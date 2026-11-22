from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast

from agents.llm.base import LLMProvider
from agents.llm.factory import build_llm
from backend.core.config import Settings
from backend.core.security import APIKeyManager
from backend.integrations import build_exporter
from backend.integrations.base import AnalyticsExporter
from backend.integrations.checkpoint import CheckpointerHandle, build_checkpointer
from fastapi import Depends, Request
from fastapi.security import APIKeyHeader
from hr_services_common.http import ServiceHttpClient
from hr_services_common.messaging import MessageBroker, build_broker
from langgraph.checkpoint.base import BaseCheckpointSaver
from rel_database.session import Database
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.hr_data import HRDataClient
from app.clients.knowledge import KnowledgeClient
from app.core.settings import get_settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def _sync_dsn(url: str) -> str:
    if url.startswith("postgresql+asyncpg://"):
        return "postgresql+psycopg://" + url[len("postgresql+asyncpg://") :]
    return url


def _scoped_settings(settings: Settings) -> tuple[Settings, Settings]:
    database_url = settings.conversation_database_url or settings.database_url
    database_url_sync = (
        _sync_dsn(database_url)
        if settings.conversation_database_url
        else settings.database_url_sync
    )
    database_settings = settings.model_copy(
        update={"database_url": database_url, "database_url_sync": database_url_sync}
    )
    checkpoint_url = settings.checkpoint_database_url or database_url
    checkpoint_settings = settings.model_copy(update={"database_url": checkpoint_url})
    return database_settings, checkpoint_settings


class ConversationContext:
    """Owns conversation state, graph resources and service-to-service clients."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        database_settings, checkpoint_settings = _scoped_settings(settings)
        self.database = Database(
            database_settings, echo=settings.debug and settings.is_test
        )
        self.checkpoint_settings = checkpoint_settings
        self.api_keys = APIKeyManager(settings.api_keys)
        self.llm: LLMProvider = build_llm(settings)
        self.exporter: AnalyticsExporter = build_exporter(settings)

        self.hr_http = ServiceHttpClient(
            settings.hr_data_service_url,
            service_name="hr-data-service",
            timeout=settings.request_timeout_seconds,
            max_retries=settings.http_max_retries,
        )
        self.knowledge_http = ServiceHttpClient(
            settings.knowledge_service_url,
            service_name="knowledge-service",
            timeout=settings.request_timeout_seconds,
            max_retries=settings.http_max_retries,
        )
        self.hr_data = HRDataClient(self.hr_http)
        self.knowledge = KnowledgeClient(self.knowledge_http)
        self.document_events: MessageBroker = build_broker(
            broker=settings.document_broker,
            local_queue_path=settings.document_local_queue_path,
            service_bus_connection_string=settings.document_service_bus_connection_string,
            service_bus_queue=settings.document_service_bus_queue,
        )

        self.checkpointer: BaseCheckpointSaver | None = None
        self._checkpointer_handle: CheckpointerHandle | None = None

    async def initialize(self) -> None:
        self._checkpointer_handle = await build_checkpointer(self.checkpoint_settings)
        self.checkpointer = self._checkpointer_handle.saver

    async def shutdown(self) -> None:
        if self._checkpointer_handle is not None:
            await self._checkpointer_handle.close()
        await self.hr_http.close()
        await self.knowledge_http.close()
        await self.document_events.close()
        await self.database.dispose()


@asynccontextmanager
async def lifespan(context: ConversationContext) -> AsyncIterator[None]:
    await context.initialize()
    yield
    await context.shutdown()


def build_context(settings: Settings | None = None) -> ConversationContext:
    return ConversationContext(settings or get_settings())


def get_context(request: Request) -> ConversationContext:
    return cast(ConversationContext, request.app.state.context)


async def get_session(
    context: ConversationContext = Depends(get_context),
) -> AsyncIterator[AsyncSession]:
    async with context.database.session() as session:
        yield session
