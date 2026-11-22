from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast

from backend.core.config import Settings
from backend.core.security import APIKeyManager, Principal
from fastapi import Depends, Request
from fastapi.security import APIKeyHeader
from rel_database.session import Database
from sqlalchemy.ext.asyncio import AsyncSession
from vector_database.base import VectorStore
from vector_database.embeddings import EmbeddingProvider, build_embeddings
from vector_database.factory import build_vector_store

from app.core.settings import get_settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


class KnowledgeContext:
    """Owns the vector store and the relational metadata for indexed documents."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.database = Database(settings, echo=settings.debug and settings.is_test)
        self.api_keys = APIKeyManager(settings.api_keys)
        self.embeddings: EmbeddingProvider = build_embeddings(settings)
        self._vector_store: VectorStore | None = None

    @property
    def vector_store(self) -> VectorStore:
        if self._vector_store is None:
            self._vector_store = build_vector_store(self.settings, self.embeddings)
        return self._vector_store

    async def shutdown(self) -> None:
        await self.database.dispose()


@asynccontextmanager
async def lifespan(context: KnowledgeContext) -> AsyncIterator[None]:
    yield
    await context.shutdown()


def build_context(settings: Settings | None = None) -> KnowledgeContext:
    return KnowledgeContext(settings or get_settings())


def get_context(request: Request) -> KnowledgeContext:
    return cast(KnowledgeContext, request.app.state.context)


async def get_session(context: KnowledgeContext = Depends(get_context)) -> AsyncIterator[AsyncSession]:
    async with context.database.session() as session:
        yield session


def get_principal(
    context: KnowledgeContext = Depends(get_context),
    api_key: str | None = Depends(api_key_header),
) -> Principal:
    return context.api_keys.authenticate(api_key)
