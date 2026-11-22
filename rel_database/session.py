from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from backend.core.config import Settings
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


class Database:
    def __init__(self, settings: Settings, *, echo: bool = False) -> None:
        if settings.database_url.startswith("sqlite"):
            engine: AsyncEngine = create_async_engine(settings.database_url, echo=echo)
        else:
            engine = create_async_engine(
                settings.database_url,
                echo=echo,
                pool_size=settings.db_pool_size,
                max_overflow=settings.db_max_overflow,
                pool_pre_ping=True,
            )
        self.engine = engine
        self.session_factory = async_sessionmaker(
            bind=self.engine, expire_on_commit=False, autoflush=False
        )

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    async def dispose(self) -> None:
        await self.engine.dispose()
