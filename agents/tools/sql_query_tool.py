import json
import re
from typing import Protocol

from pydantic_core import to_jsonable_python
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from agents.llm.base import LLMProvider
from agents.models import SqlQueryPlan, SqlResult
from agents.observability import track

ALLOWED_TABLES = {
    "employees",
    "departments",
    "positions",
    "locations",
    "skills",
    "employee_skills",
    "certifications",
    "employee_certifications",
    "leave_balances",
    "leave_types",
    "leave_requests",
    "training_programs",
    "training_enrollments",
    "turnover_records",
    "employee_status_history",
}
FORBIDDEN_KEYWORDS = (
    "alter",
    "attach",
    "begin",
    "call",
    "commit",
    "copy",
    "create",
    "delete",
    "detach",
    "drop",
    "exec",
    "execute",
    "grant",
    "insert",
    "merge",
    "pragma",
    "replace",
    "revoke",
    "rollback",
    "savepoint",
    "set",
    "truncate",
    "update",
    "vacuum",
)
SCHEMA_CATALOG = """
employees(id, employee_number, first_name, last_name, email, hire_date, termination_date,
employment_status, employment_type, department_id, position_id, location_id, manager_id)
departments(id, name, code, cost_center)
positions(id, title, code, level, department_id)
locations(id, name, city, country, timezone)
skills(id, name, category)
employee_skills(employee_id, skill_id, proficiency, years_experience)
certifications(id, name, issuing_body, validity_months)
employee_certifications(employee_id, certification_id, issued_on, expires_on)
leave_types(id, name, code, is_paid, default_days)
leave_balances(employee_id, leave_type_id, year, allocated_days, used_days)
leave_requests(id, employee_id, leave_type_id, start_date, end_date, status)
training_programs(id, title, provider, duration_hours)
training_enrollments(id, employee_id, program_id, enrolled_on, completed_on, status, score)
turnover_records(id, department_id, period_start, period_end, headcount_start,
headcount_end, departures, hires)
employee_status_history(id, employee_id, status, changed_on, note)

Value conventions: employment_status values are ACTIVE, ON_LEAVE, TERMINATED;
employment_type values include FULL_TIME, PART_TIME, CONTRACT, INTERN.
Use those uppercase values exactly. Remaining leave days are
leave_balances.allocated_days - leave_balances.used_days; when several years exist,
use the latest leave_balances.year for the same employee and leave type.
"""


def _validate_sql(sql: str) -> str | None:
    normalized = " ".join(sql.split()).strip().rstrip(";").strip()
    if not normalized or ";" in normalized:
        return None
    if "--" in normalized or "/*" in normalized or "*/" in normalized:
        return None
    if not re.match(r"^(select|with)\b", normalized, re.IGNORECASE):
        return None
    if re.search(r"\binto\b|\boutfile\b|\bdumpfile\b", normalized, re.IGNORECASE):
        return None
    if any(
        re.search(rf"\b{keyword}\b", normalized, re.IGNORECASE) for keyword in FORBIDDEN_KEYWORDS
    ):
        return None
    cte_names = {
        name.lower()
        for name in re.findall(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\s+as\s*\(", normalized, re.IGNORECASE)
    }
    tables = re.findall(r"\b(?:from|join)\s+([a-zA-Z_][a-zA-Z0-9_]*)", normalized, re.IGNORECASE)
    if not tables or any(
        table.lower() not in ALLOWED_TABLES and table.lower() not in cte_names for table in tables
    ):
        return None
    return normalized


def _template_sql(question: str) -> SqlQueryPlan | None:
    lowered = question.lower()

    if any(term in lowered for term in ("location", "office", "city", "country")) and any(
        term in lowered for term in ("how many", "count", "headcount", "breakdown")
    ):
        return SqlQueryPlan(
            sql=(
                "SELECT l.name AS location, l.city, l.country, COUNT(e.id) AS employee_count "
                "FROM employees e JOIN locations l ON e.location_id = l.id "
                "GROUP BY l.name, l.city, l.country ORDER BY employee_count DESC"
            ),
            explanation="Headcount grouped by employee location.",
        )

    if any(term in lowered for term in ("position", "job title")) and any(
        term in lowered for term in ("how many", "count", "headcount", "breakdown")
    ):
        return SqlQueryPlan(
            sql=(
                "SELECT p.title AS position, d.name AS department, COUNT(e.id) AS employee_count "
                "FROM employees e JOIN positions p ON e.position_id = p.id "
                "JOIN departments d ON e.department_id = d.id "
                "GROUP BY p.title, d.name ORDER BY employee_count DESC"
            ),
            explanation="Headcount grouped by position and department.",
        )

    if any(
        term in lowered
        for term in (
            "bypass",
            "exceed",
            "over allocated",
            "more than allocated",
            "more than permitted",
            "more than allowed",
            "violat",
            "compliance",
            "compliant",
            "permitted days",
            "allowed days",
        )
    ) and any(term in lowered for term in ("leave", "vacation", "pto", "annual")):
        conditions = [
            "lb.year = (SELECT MAX(lb2.year) FROM leave_balances lb2 "
            "WHERE lb2.employee_id = lb.employee_id AND lb2.leave_type_id = lb.leave_type_id)"
        ]
        number_match = re.search(r"\bEMP\d{5}\b", question, re.IGNORECASE)
        if number_match:
            conditions.append(f"e.employee_number = '{number_match.group(0).upper()}'")
        if "annual" in lowered or "vacation" in lowered:
            conditions.append("(LOWER(lt.name) LIKE '%annual%' OR LOWER(lt.code) LIKE '%annual%')")
        return SqlQueryPlan(
            sql=(
                "SELECT e.employee_number, e.first_name || ' ' || e.last_name AS employee_name, "
                "d.name AS department, lt.name AS leave_type, lb.year, lb.allocated_days, "
                "lb.used_days, lb.allocated_days - lb.used_days AS remaining_days, "
                "CASE WHEN lb.used_days > lb.allocated_days THEN 'exceeds_allocated' "
                "ELSE 'within_allocated' END AS allocation_status "
                "FROM leave_balances lb JOIN employees e ON lb.employee_id = e.id "
                "JOIN leave_types lt ON lb.leave_type_id = lt.id "
                "LEFT JOIN departments d ON e.department_id = d.id "
                f"WHERE {' AND '.join(conditions)} "
                "AND lb.used_days > lb.allocated_days "
                "ORDER BY (lb.used_days - lb.allocated_days) DESC, employee_name"
            ),
            explanation="Employees whose used leave exceeds allocated leave for latest balance year.",
        )

    if any(
        term in lowered
        for term in (
            "leave balance",
            "remaining leave",
            "allocated leave",
            "used leave",
            "leave days",
            "vacation days",
            "pto balance",
        )
    ):
        conditions: list[str] = []
        number_match = re.search(r"\bEMP\d{5}\b", question, re.IGNORECASE)
        if number_match:
            conditions.append(f"e.employee_number = '{number_match.group(0).upper()}'")
        if "annual" in lowered:
            conditions.append("(LOWER(lt.name) LIKE '%annual%' OR LOWER(lt.code) LIKE '%annual%')")
        conditions.append(
            "lb.year = (SELECT MAX(lb2.year) FROM leave_balances lb2 "
            "WHERE lb2.employee_id = lb.employee_id AND lb2.leave_type_id = lb.leave_type_id)"
        )
        return SqlQueryPlan(
            sql=(
                "SELECT e.employee_number, e.first_name || ' ' || e.last_name AS employee_name, "
                "lt.name AS leave_type, lb.year, lb.allocated_days, lb.used_days, "
                "lb.allocated_days - lb.used_days AS remaining_days "
                "FROM leave_balances lb JOIN employees e ON lb.employee_id = e.id "
                "JOIN leave_types lt ON lb.leave_type_id = lt.id "
                f"WHERE {' AND '.join(conditions)} "
                "ORDER BY employee_number, lt.name"
            ),
            explanation="Allocated, used, and remaining leave days by employee and leave type.",
        )

    if any(
        term in lowered
        for term in ("employment type", "contract", "full-time", "full time", "part-time", "part time")
    ):
        if any(term in lowered for term in ("how many", "count", "breakdown", "distribution")):
            return SqlQueryPlan(
                sql=(
                    "SELECT e.employment_type, COUNT(e.id) AS employee_count "
                    "FROM employees e GROUP BY e.employment_type ORDER BY employee_count DESC"
                ),
                explanation="Employee count grouped by employment type.",
            )
        wanted = (
            "CONTRACT"
            if "contract" in lowered
            else "FULL_TIME"
            if "full" in lowered
            else "PART_TIME"
            if "part" in lowered
            else None
        )
        where = f"WHERE UPPER(e.employment_type) = '{wanted}' " if wanted else ""
        return SqlQueryPlan(
            sql=(
                "SELECT e.employee_number, e.first_name || ' ' || e.last_name AS employee_name, "
                "e.employment_type, d.name AS department "
                "FROM employees e LEFT JOIN departments d ON e.department_id = d.id "
                f"{where}ORDER BY employee_number"
            ),
            explanation="Employees matching the requested employment type.",
        )

    if any(term in lowered for term in ("training", "course", "program")) and any(
        term in lowered
        for term in (
            "not completed",
            "didn't complete",
            "did not complete",
            "without completion",
            "completion rate",
            "percent",
            "percentage",
            "gap",
        )
    ):
        program_filter = ""
        for name in ("Security Awareness", "GDPR Basics", "Leadership 101"):
            if name.lower() in lowered:
                safe = name.lower().replace("'", "''")
                program_filter = f"AND LOWER(tp.title) LIKE '%{safe}%'"
                break
        by_department = "department" in lowered
        if by_department:
            return SqlQueryPlan(
                sql=(
                    "WITH dept_totals AS ("
                    "SELECT d.id AS department_id, d.name AS department, tp.id AS program_id, tp.title AS program, "
                    "COUNT(DISTINCT e.id) AS total_employees, "
                    "COUNT(DISTINCT CASE WHEN te.status = 'COMPLETED' THEN te.employee_id END) AS completed_employees "
                    "FROM departments d "
                    "JOIN employees e ON e.department_id = d.id "
                    "JOIN training_programs tp ON 1=1 "
                    "LEFT JOIN training_enrollments te ON te.program_id = tp.id AND te.employee_id = e.id "
                    f"WHERE 1=1 {program_filter} "
                    "GROUP BY d.id, d.name, tp.id, tp.title"
                    ") "
                    "SELECT department, program, total_employees, completed_employees, "
                    "(total_employees - completed_employees) AS not_completed_employees, "
                    "CASE WHEN total_employees = 0 THEN 0 "
                    "ELSE ROUND((CAST(completed_employees AS FLOAT) * 100.0) / total_employees, 2) END AS completion_percent "
                    "FROM dept_totals ORDER BY not_completed_employees DESC, department, program"
                ),
                explanation="Training completion and gap counts by department and program.",
            )
        return SqlQueryPlan(
            sql=(
                "WITH program_totals AS ("
                "SELECT tp.id, tp.title, COUNT(DISTINCT e.id) AS total_employees, "
                "COUNT(DISTINCT CASE WHEN te.status = 'COMPLETED' THEN te.employee_id END) AS completed_employees "
                "FROM training_programs tp "
                "CROSS JOIN employees e "
                "LEFT JOIN training_enrollments te ON te.program_id = tp.id AND te.employee_id = e.id "
                f"WHERE 1=1 {program_filter} "
                "GROUP BY tp.id, tp.title"
                ") "
                "SELECT title AS program, total_employees, completed_employees, "
                "(total_employees - completed_employees) AS not_completed_employees, "
                "CASE WHEN total_employees = 0 THEN 0 "
                "ELSE ROUND((CAST(completed_employees AS FLOAT) * 100.0) / total_employees, 2) END AS completion_percent "
                "FROM program_totals ORDER BY completion_percent ASC, program"
            ),
            explanation="Training completion and gap counts by program against all employees.",
        )

    if "enrollment" in lowered or "enrolled" in lowered or "in progress" in lowered:
        return SqlQueryPlan(
            sql=(
                "SELECT e.employee_number, e.first_name || ' ' || e.last_name AS employee_name, "
                "tp.title AS program, te.status, te.enrolled_on, te.completed_on, te.score "
                "FROM training_enrollments te JOIN employees e ON te.employee_id = e.id "
                "JOIN training_programs tp ON te.program_id = tp.id "
                "ORDER BY tp.title, employee_name"
            ),
            explanation="Training enrollment status by employee and program.",
        )

    if any(term in lowered for term in ("manager", "reports to", "reporting")):
        return SqlQueryPlan(
            sql=(
                "SELECT e.employee_number, e.first_name || ' ' || e.last_name AS employee_name, "
                "m.first_name || ' ' || m.last_name AS manager_name, d.name AS department "
                "FROM employees e LEFT JOIN employees m ON e.manager_id = m.id "
                "JOIN departments d ON e.department_id = d.id "
                "ORDER BY employee_name"
            ),
            explanation="Employee-to-manager reporting lines.",
        )

    return None


def _parse_llm_json(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    payload = json.loads(cleaned)
    if not isinstance(payload, dict):
        raise ValueError("LLM response was not a JSON object")
    return payload


class SqlExecutor(Protocol):
    """Executes an already validated SELECT in the service that owns the tables."""

    async def execute_validated(self, sql: str, *, row_limit: int) -> dict: ...


class SqlQueryTool:
    def __init__(
        self,
        session: AsyncSession | SqlExecutor | None,
        llm: LLMProvider,
        *,
        row_limit: int = 100,
    ) -> None:
        self._session = session
        self._llm = llm
        self._row_limit = min(max(row_limit, 1), 200)

    @track(name="sql.plan", type="tool", tags=["sql"], create_duplicate_root_span=False)
    async def plan(self, question: str) -> SqlQueryPlan | None:
        template = _template_sql(question)
        if template is not None:
            return template
        if not self._llm.available:
            return None
        try:
            response = await self._llm.generate(
                [
                    {
                        "role": "system",
                        "content": (
                            "You translate HR questions into one read-only SQL SELECT query. "
                            "Reply with JSON only: "
                            '{"sql": "<SELECT ...>", "explanation": "<short reason>"}. '
                            "Use only tables and columns in this catalog. "
                            "Never write INSERT, UPDATE, DELETE, DDL, comments, or multiple "
                            "statements. No semicolon. Prefer grouped aggregates when asked "
                            "for a breakdown.\n" + SCHEMA_CATALOG
                        ),
                    },
                    {"role": "user", "content": question},
                ],
                max_tokens=400,
            )
            payload = _parse_llm_json(response.text)
            sql = _validate_sql(str(payload.get("sql", "")))
            if sql is None:
                return None
            return SqlQueryPlan(sql=sql, explanation=str(payload.get("explanation", "")))
        except (ValueError, TypeError):
            return None

    @track(name="sql.execute", type="tool", tags=["sql"], create_duplicate_root_span=False)
    async def execute(self, question: str) -> SqlResult:
        plan = await self.plan(question)
        if plan is None:
            return SqlResult(
                question=question,
                sql="",
                error="no_safe_sql_query_available",
            )
        try:
            if isinstance(self._session, AsyncSession):
                wrapped = (
                    f"SELECT * FROM ({plan.sql}) AS _sql_tool_result LIMIT {self._row_limit}"
                )
                result = await self._session.execute(text(wrapped))
                columns = list(result.keys())
                rows = [dict(row._mapping) for row in result.fetchall()]
                return SqlResult(
                    question=question,
                    sql=plan.sql,
                    columns=columns,
                    rows=to_jsonable_python(rows),
                    row_count=len(rows),
                )
            if self._session is None:
                return SqlResult(question=question, sql=plan.sql, error="sql_executor_unavailable")
            payload = await self._session.execute_validated(plan.sql, row_limit=self._row_limit)
            if payload.get("error"):
                return SqlResult(question=question, sql=plan.sql, error=str(payload["error"]))
            rows = payload.get("rows") or []
            return SqlResult(
                question=question,
                sql=plan.sql,
                columns=list(payload.get("columns") or []),
                rows=to_jsonable_python(rows),
                row_count=len(rows),
            )
        except Exception as exc:
            return SqlResult(
                question=question,
                sql=plan.sql,
                error=f"sql_execution_failed: {str(exc)[:300]}",
            )
