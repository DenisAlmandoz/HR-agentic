from agents.models import SqlResult
from agents.tools.sql_query_tool import _validate_sql
from hr_services_common.contracts import SqlExecutionResponse
from pydantic_core import to_jsonable_python
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class InvalidSqlError(ValueError):
    pass


class DatabaseSqlExecutor:
    """Runs read-only, already planned SQL against the HR-owned database."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def execute_validated(self, sql: str, *, row_limit: int = 100) -> dict:
        validated = _validate_sql(sql)
        if validated is None:
            raise InvalidSqlError("Query rejected by SQL safety validator")
        limit = min(max(row_limit, 1), 200)
        wrapped = f"SELECT * FROM ({validated}) AS _sql_tool_result LIMIT {limit}"
        try:
            result = await self._session.execute(text(wrapped))
            columns = list(result.keys())
            rows = [dict(row._mapping) for row in result.fetchall()]
            return {
                "columns": columns,
                "rows": to_jsonable_python(rows),
                "row_count": len(rows),
            }
        except Exception as exc:
            return {"columns": [], "rows": [], "row_count": 0, "error": str(exc)[:300]}

    @staticmethod
    def to_contract(payload: dict) -> SqlExecutionResponse:
        return SqlExecutionResponse(**payload)


def as_sql_result(payload: dict, question: str = "") -> SqlResult:
    return SqlResult(
        question=question,
        sql="",
        columns=list(payload.get("columns") or []),
        rows=payload.get("rows") or [],
        row_count=int(payload.get("row_count") or 0),
        error=payload.get("error"),
    )
