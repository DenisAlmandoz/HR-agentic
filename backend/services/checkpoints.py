from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver


class ConversationCheckpointService:
    """Manages LangGraph checkpoint state for a conversation thread."""

    def __init__(self, saver: BaseCheckpointSaver | None) -> None:
        self._saver = saver

    @property
    def available(self) -> bool:
        return self._saver is not None

    @staticmethod
    def config(session_id: UUID) -> RunnableConfig:
        config: RunnableConfig = {"configurable": {"thread_id": str(session_id)}}
        return config

    async def delete_thread(self, session_id: UUID) -> None:
        if self._saver is not None:
            await self._saver.adelete_thread(str(session_id))

    async def has_thread(self, session_id: UUID) -> bool:
        if self._saver is None:
            return False
        return await self._saver.aget_tuple(self.config(session_id)) is not None
