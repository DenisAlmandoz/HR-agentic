from agents.llm.base import LLMProvider
from agents.llm.factory import build_llm
from langgraph.checkpoint.base import BaseCheckpointSaver
from rel_database.session import Database
from vector_database.base import VectorStore
from vector_database.embeddings import EmbeddingProvider, build_embeddings
from vector_database.factory import build_vector_store

from backend.core.config import Settings
from backend.core.security import APIKeyManager
from backend.integrations import build_exporter
from backend.integrations.base import AnalyticsExporter
from backend.integrations.checkpoint import CheckpointerHandle, build_checkpointer


class AppContext:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.database = Database(settings, echo=settings.debug and settings.is_test)
        self.api_keys = APIKeyManager(settings.api_keys)
        self.llm: LLMProvider = build_llm(settings)
        self.embeddings: EmbeddingProvider = build_embeddings(settings)
        self.exporter: AnalyticsExporter = build_exporter(settings)
        self._vector_store: VectorStore | None = None
        self.checkpointer: BaseCheckpointSaver | None = None
        self._checkpointer_handle: CheckpointerHandle | None = None

    async def initialize(self) -> None:
        self._checkpointer_handle = await build_checkpointer(self.settings)
        self.checkpointer = self._checkpointer_handle.saver

    @property
    def vector_store(self) -> VectorStore:
        if self._vector_store is None:
            self._vector_store = build_vector_store(self.settings, self.embeddings)
        return self._vector_store

    async def shutdown(self) -> None:
        if self._checkpointer_handle is not None:
            await self._checkpointer_handle.close()
        await self.database.dispose()
