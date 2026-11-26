from collections.abc import AsyncIterator
from typing import cast

from agents.services.employee_analytics_service import EmployeeAnalyticsService
from backend.core.security import Principal
from fastapi import Depends, Request
from fastapi.security import APIKeyHeader
from rel_database.repositories.employee import EmployeeRepository
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.container import HRDataContext
from app.services.sql import DatabaseSqlExecutor

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def get_context(request: Request) -> HRDataContext:
    return cast(HRDataContext, request.app.state.context)


async def get_session(context: HRDataContext = Depends(get_context)) -> AsyncIterator[AsyncSession]:
    async with context.database.session() as session:
        yield session


def get_principal(
    context: HRDataContext = Depends(get_context),
    api_key: str | None = Depends(api_key_header),
) -> Principal:
    return context.api_keys.authenticate(api_key)


def get_analytics(session: AsyncSession = Depends(get_session)) -> EmployeeAnalyticsService:
    return EmployeeAnalyticsService(EmployeeRepository(session))


def get_sql_executor(session: AsyncSession = Depends(get_session)) -> DatabaseSqlExecutor:
    return DatabaseSqlExecutor(session)
