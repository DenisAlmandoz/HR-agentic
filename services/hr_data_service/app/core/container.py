from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from backend.core.config import Settings
from backend.core.security import APIKeyManager
from rel_database.session import Database

from app.core.settings import get_settings


class HRDataContext:
    """Service-local resources. No other service may access this database."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.database = Database(settings, echo=settings.debug and settings.is_test)
        self.api_keys = APIKeyManager(settings.api_keys)

    async def shutdown(self) -> None:
        await self.database.dispose()


@asynccontextmanager
async def lifespan(context: HRDataContext) -> AsyncIterator[None]:
    yield
    await context.shutdown()


def build_context(settings: Settings | None = None) -> HRDataContext:
    return HRDataContext(settings or get_settings())
