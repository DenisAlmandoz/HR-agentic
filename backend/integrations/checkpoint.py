from collections.abc import Awaitable, Callable

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

from backend.core.config import Settings

_POSTGRES_DRIVERS = (
    "postgresql+asyncpg://",
    "postgresql+psycopg://",
    "postgresql+psycopg2://",
)


def to_psycopg_dsn(url: str) -> str:
    for prefix in _POSTGRES_DRIVERS:
        if url.startswith(prefix):
            return f"postgresql://{url[len(prefix) :]}"
    return url


class CheckpointerHandle:
    """Owns the LangGraph saver and the resources needed to close it."""

    def __init__(
        self,
        saver: BaseCheckpointSaver,
        closer: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.saver = saver
        self._closer = closer

    async def close(self) -> None:
        if self._closer is not None:
            await self._closer()
            self._closer = None


async def build_checkpointer(settings: Settings) -> CheckpointerHandle:
    if not settings.database_url.startswith("postgresql"):
        return CheckpointerHandle(InMemorySaver())

    pool: AsyncConnectionPool[AsyncConnection[DictRow]] = AsyncConnectionPool(
        conninfo=to_psycopg_dsn(settings.database_url),
        min_size=1,
        max_size=settings.db_pool_size,
        open=False,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    )
    await pool.open(wait=True)
    saver = AsyncPostgresSaver(conn=pool)
    await saver.setup()
    return CheckpointerHandle(saver, pool.close)
