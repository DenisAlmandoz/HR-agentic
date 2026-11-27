import re
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from rel_database.schemas.analytics import convert_to_json

from agents.llm.base import LLMProvider
from agents.models import OperationName, QueryPlan, SqlResult, ToolResult
from agents.observability import track
from agents.services.employee_analytics_service import AnalyticsProvider
from agents.services.policy_service import PolicyProvider
from agents.telemetry import EventKind, EventTimer, ExecutionObserver, NullObserver
from agents.tools.sql_query_tool import SqlQueryTool

KNOWN_SKILLS = (
    "python",
    "azure",
    "machine learning",
    "sql",
    "fastapi",
    "react",
    "project management",
    "recruiting",
    "payroll",
    "financial modeling",
    "salesforce",
    "technical writing",
)
KNOWN_PROGRAMS = (
    "security awareness",
    "azure fundamentals",
    "data protection essentials",
    "leadership basics",
    "onboarding buddy program",
)
EMPLOYEE_LOOKUP_PREFIXES = (
    "tell me about",
    "details for",
    "profile of",
    "who is",
    "look up employee",
    "find employee",
    "employee details",
    "show me employee",
    "show me the profile of",
)
LEAVE_BALANCE_TERMS = (
    "leave balance",
    "remaining leave",
    "remaining annual leave",
    "allocated leave",
    "used leave",
    "leave days",
    "vacation days",
    "pto balance",
)
PROFILE_TERMS = (
    "profile",
    "who is",
    "details for",
    "tell me about",
    "look up employee",
    "find employee",
    "employee details",
    "show me employee",
    "show me the profile of",
)
CERTIFICATION_TERMS = ("certification", "certified", "certificate")
ALLOWED_ARGUMENTS: dict[OperationName, set[str]] = {
    OperationName.EMPLOYEE_LOOKUP: {"employee_id", "employee_number", "email", "name"},
    OperationName.EMPLOYEE_CERTIFICATIONS: {"employee_id", "employee_number", "email", "name"},
    OperationName.SQL_QUERY: {"question"},
    OperationName.CERTIFICATION_COUNTS_BY_DEPARTMENT: set(),
    OperationName.DEPARTMENT_COUNTS: set(),
    OperationName.STATUS_COUNTS: set(),
    OperationName.ACTIVE_EMPLOYEE_COUNT: {"status"},
    OperationName.HEADCOUNT: set(),
    OperationName.EXPIRING_CERTIFICATIONS: {"within_days"},
    OperationName.SKILL_MATCH: {"skills"},
    OperationName.ACTIVE_LEAVE: set(),
    OperationName.TURNOVER: set(),
    OperationName.TRAINING_COMPLETIONS: {"program_name"},
    OperationName.LEAVE_COMPLIANCE: {"question"},
    OperationName.TRAINING_GAPS: {"question"},
}

Handler = Callable[[dict[str, Any]], Awaitable[dict | list]]


def _wants_leave_balance(question: str) -> bool:
    lowered = question.lower()
    return any(term in lowered for term in LEAVE_BALANCE_TERMS)


def _is_compliance_audit(question: str) -> bool:
    lowered = question.lower()
    audit = any(
        term in lowered
        for term in (
            "bypass",
            "exceed",
            "over allocated",
            "more than allocated",
            "more than permitted",
            "more than allowed",
            "violat",
            "compliant",
            "compliance",
            "permitted days",
            "allowed days",
        )
    )
    return audit and any(
        term in lowered for term in ("leave", "vacation", "pto", "annual", "training", "certification")
    )


def _needs_sql_query(question: str, operation: OperationName) -> bool:
    lowered = question.lower()
    reference = _employee_lookup_arguments(question)
    if operation in {OperationName.LEAVE_COMPLIANCE, OperationName.TRAINING_GAPS}:
        return False
    if _is_compliance_audit(question):
        return False
    if _wants_leave_balance(question) and (
        reference is not None or "leave balance" in lowered or "remaining leave" in lowered
    ):
        return True
    if reference is None:
        return False
    if operation in (OperationName.EMPLOYEE_LOOKUP, OperationName.EMPLOYEE_CERTIFICATIONS):
        return False
    return not any(term in lowered for term in PROFILE_TERMS + CERTIFICATION_TERMS)


def _normalize_plan(plan: QueryPlan, question: str) -> QueryPlan:
    lowered = question.lower()
    if _is_compliance_audit(question):
        if any(term in lowered for term in ("training", "course", "program", "completed")):
            return QueryPlan(operation=OperationName.TRAINING_GAPS, arguments={"question": question})
        if any(term in lowered for term in ("leave", "vacation", "pto", "annual")):
            return QueryPlan(operation=OperationName.LEAVE_COMPLIANCE, arguments={"question": question})
    if "completed" in lowered or "completion" in lowered:
        program = next((name for name in KNOWN_PROGRAMS if name in lowered), None)
        if any(
            term in lowered
            for term in (
                "not completed",
                "didn't complete",
                "did not complete",
                "completion rate",
                "percentage",
                "percent",
                "gap",
            )
        ):
            return QueryPlan(operation=OperationName.TRAINING_GAPS, arguments={"question": question})
        if program:
            return QueryPlan(
                operation=OperationName.TRAINING_COMPLETIONS,
                arguments={"program_name": program},
            )
    if (
        "on leave" in lowered
        and not _wants_leave_balance(question)
        and not any(
            term in lowered
            for term in ("department", "location", "position", "manager", "reports to", "reporting")
        )
    ):
        return QueryPlan(operation=OperationName.ACTIVE_LEAVE)
    if _needs_sql_query(question, plan.operation):
        return QueryPlan(operation=OperationName.SQL_QUERY, arguments={"question": question})
    allowed = ALLOWED_ARGUMENTS.get(plan.operation, set())
    arguments = {key: value for key, value in plan.arguments.items() if key in allowed}
    if plan.operation == OperationName.SQL_QUERY:
        arguments = {"question": question}
    return QueryPlan(operation=plan.operation, arguments=arguments)


def _employee_lookup_arguments(question: str) -> dict[str, Any] | None:
    lowered = question.lower().strip().rstrip("?.")

    email_match = re.search(r"[\w.+-]+@[\w.-]+", question)
    if email_match:
        return {"email": email_match.group(0)}
    uuid_match = re.search(
        r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
        question,
        re.IGNORECASE,
    )
    if uuid_match:
        return {"employee_id": uuid_match.group(0)}
    number_match = re.search(r"\bEMP\d{5}\b", question, re.IGNORECASE)
    if number_match:
        return {"employee_number": number_match.group(0).upper()}

    name_match = re.search(r"\b([A-Z][a-z]+(?:[ '-][A-Z][a-z]+)+)\b", question)
    if name_match:
        candidate = name_match.group(1)
        if candidate.lower() not in {p.lower() for p in KNOWN_PROGRAMS} | {s.lower() for s in KNOWN_SKILLS}:
            return {"name": candidate}

    if not any(prefix in lowered for prefix in EMPLOYEE_LOOKUP_PREFIXES):
        return None

    value = question.strip().rstrip("?.")
    for prefix in sorted(EMPLOYEE_LOOKUP_PREFIXES, key=len, reverse=True):
        match = re.match(rf"^{re.escape(prefix)}\b", value, re.IGNORECASE)
        if match:
            value = value[match.end() :].strip()
            break
    value = re.sub(
        r"^(?:the\s+)?(?:employee\s+)?"
        r"(?:profile\s+(?:for|of)\s+|details\s+for\s+|information\s+about\s+)?",
        "",
        value,
        flags=re.IGNORECASE,
    )
    value = re.split(
        r"(?:[.!?]\s+|(?=\b(?:how|what|which|who|does|do|is|are|possess|has|have|with|and)\b))",
        value,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    value = re.sub(r"\b(?:employee|profile|details|information)\b", " ", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+", " ", value).strip(" ,;:-.")
    if len(value.split()) >= 2:
        return {"name": value}
    return None


def _lookup_filters(arguments: dict[str, Any]) -> dict[str, Any]:
    def optional(key: str) -> str | None:
        value = arguments.get(key)
        return str(value) if value else None

    raw_id = optional("employee_id")
    employee_id: UUID | None = None
    if raw_id:
        try:
            employee_id = UUID(raw_id)
        except ValueError:
            employee_id = None
    return {
        "employee_id": employee_id,
        "employee_number": optional("employee_number"),
        "email": optional("email"),
        "name": optional("name"),
    }


def _summarize_result(data: dict | list) -> str:
    if isinstance(data, list):
        return f"{len(data)} row(s) returned"
    if data.get("error"):
        return f"error={str(data['error'])[:120]}"
    for key in ("total_employees", "employee_count", "employees_on_leave"):
        if key in data:
            return f"{key}={data[key]}"
    if "employees" in data:
        rows = data.get("employees")
        return f"{len(rows) if isinstance(rows, list) else 0} employee(s) returned"
    return "data returned"


class StructuredQueryAgent:
    def __init__(
        self,
        analytics: AnalyticsProvider,
        llm: LLMProvider,
        sql_tool: SqlQueryTool | None = None,
        observer: ExecutionObserver | None = None,
        policies: PolicyProvider | None = None,
    ) -> None:
        self._analytics = analytics
        self._llm = llm
        self._sql_tool = sql_tool
        self._observer = observer or NullObserver()
        self._policies = policies
        self._handlers: dict[OperationName, Handler] = {
            OperationName.EMPLOYEE_LOOKUP: self._employee_lookup,
            OperationName.EMPLOYEE_CERTIFICATIONS: self._employee_certifications,
            OperationName.SQL_QUERY: self._sql_query,
            OperationName.CERTIFICATION_COUNTS_BY_DEPARTMENT: self._certification_counts_by_department,
            OperationName.DEPARTMENT_COUNTS: self._department_counts,
            OperationName.STATUS_COUNTS: self._status_counts,
            OperationName.ACTIVE_EMPLOYEE_COUNT: self._active_employee_count,
            OperationName.HEADCOUNT: self._headcount,
            OperationName.EXPIRING_CERTIFICATIONS: self._expiring_certifications,
            OperationName.SKILL_MATCH: self._skill_match,
            OperationName.ACTIVE_LEAVE: self._active_leave,
            OperationName.TURNOVER: self._turnover,
            OperationName.TRAINING_COMPLETIONS: self._training_completions,
            OperationName.LEAVE_COMPLIANCE: self._leave_compliance,
            OperationName.TRAINING_GAPS: self._sql_query,
        }

    @track(
        name="structured.execute",
        type="tool",
        tags=["structured"],
        create_duplicate_root_span=False,
    )
    async def execute(self, question: str, operation: OperationName | None = None) -> ToolResult:
        plan = (
            QueryPlan(operation=operation) if operation is not None else await self._plan(question)
        )
        with EventTimer(
            plan.operation.value,
            EventKind.TOOL,
            self._observer,
            arguments={"operation": plan.operation.value, **plan.arguments},
        ) as timer:
            data = await self._handlers[plan.operation](plan.arguments)
            timer.summarize(_summarize_result(data))
        return ToolResult(plan=plan, data=convert_to_json(data))

    @track(name="structured.plan", type="llm", tags=["llm"], create_duplicate_root_span=False)
    async def _plan(self, question: str) -> QueryPlan:
        if self._llm.available:
            from agents.question_router_agent import extract_json

            try:
                response = await self._llm.generate(
                    [
                        {
                            "role": "system",
                            "content": (
                                "Translate the HR question into a read-only query plan. "
                                "Reply with JSON only, shape: "
                                '{"operation": "<name>", "arguments": {}}. '
                                "Allowed operations and arguments: "
                                "employee_lookup/employee_certifications: employee_number, email, "
                                "employee_id, or name; "
                                "sql_query: question (always the exact user question); "
                                "department_counts/status_counts/headcount/active_leave/turnover/"
                                "certification_counts_by_department: no arguments; "
                                "active_employee_count: status; "
                                "expiring_certifications: within_days; "
                                "skill_match: skills; "
                                "training_completions: program_name. "
                                "Use sql_query for leave balances, allocated/used/remaining leave "
                                "days, employment type, location, position, manager/reporting "
                                "lines, training enrollments, and employee-specific data beyond "
                                "a basic profile or certifications. "
                                "Use active_leave only for who is currently on leave; it takes no "
                                "arguments. Do not invent fields such as on_date or days."
                            ),
                        },
                        {"role": "user", "content": question},
                    ],
                    max_tokens=200,
                )
                payload = extract_json(response.text)
                plan = QueryPlan.model_validate(payload)
                if plan.operation in self._handlers:
                    return _normalize_plan(plan, question)
            except (ValueError, TypeError):
                pass
        return _normalize_plan(self._rule_plan(question), question)

    def _rule_plan(self, question: str) -> QueryPlan:
        lowered = question.lower()
        if _is_compliance_audit(question):
            if any(term in lowered for term in ("training", "course", "program", "completed")):
                return QueryPlan(operation=OperationName.TRAINING_GAPS, arguments={"question": question})
            if any(term in lowered for term in ("leave", "vacation", "pto", "annual")):
                return QueryPlan(operation=OperationName.LEAVE_COMPLIANCE, arguments={"question": question})
        if (
            ("certification" in lowered or "certifications" in lowered)
            and ("department" in lowered or "departments" in lowered)
            and _employee_lookup_arguments(question) is None
        ):
            return QueryPlan(operation=OperationName.CERTIFICATION_COUNTS_BY_DEPARTMENT)
        if _needs_sql_query(question, OperationName.EMPLOYEE_LOOKUP):
            return QueryPlan(operation=OperationName.SQL_QUERY, arguments={"question": question})
        lookup_arguments = _employee_lookup_arguments(question)
        if lookup_arguments is not None:
            certifications_requested = "certification" in lowered
            asking = any(
                term in lowered
                for term in (
                    "how many",
                    "what",
                    "which",
                    "list",
                    "count",
                    "tell me about",
                    "details for",
                    "show me",
                )
            )
            operation = (
                OperationName.EMPLOYEE_CERTIFICATIONS
                if certifications_requested and asking
                else OperationName.EMPLOYEE_LOOKUP
            )
            return QueryPlan(operation=operation, arguments=lookup_arguments)
        if "on leave" in lowered or "currently on leave" in lowered:
            return QueryPlan(operation=OperationName.ACTIVE_LEAVE)
        if "turnover" in lowered:
            return QueryPlan(operation=OperationName.TURNOVER)
        if "expir" in lowered or "renewal" in lowered:
            days = 180 if "six month" in lowered else 90
            if "year" in lowered:
                days = 365
            return QueryPlan(
                operation=OperationName.EXPIRING_CERTIFICATIONS,
                arguments={"within_days": days},
            )
        if "enrollment" in lowered or "enrolled" in lowered:
            return QueryPlan(operation=OperationName.SQL_QUERY, arguments={"question": question})
        if "training" in lowered or "completed" in lowered:
            if any(
                term in lowered
                for term in (
                    "not completed",
                    "didn't complete",
                    "did not complete",
                    "completion rate",
                    "percentage",
                    "percent",
                    "gap",
                    "highest",
                )
            ):
                return QueryPlan(operation=OperationName.TRAINING_GAPS, arguments={"question": question})
            program = next((name for name in KNOWN_PROGRAMS if name in lowered), None)
            return QueryPlan(
                operation=OperationName.TRAINING_COMPLETIONS,
                arguments={"program_name": program or "Security Awareness"},
            )
        skills = [name for name in KNOWN_SKILLS if name in lowered]
        if skills:
            return QueryPlan(operation=OperationName.SKILL_MATCH, arguments={"skills": skills})
        if any(term in lowered for term in ("location", "office", "city", "country")):
            return QueryPlan(operation=OperationName.SQL_QUERY, arguments={"question": question})
        if any(term in lowered for term in ("position", "job title")):
            return QueryPlan(operation=OperationName.SQL_QUERY, arguments={"question": question})
        if "leave balance" in lowered or "remaining leave" in lowered:
            return QueryPlan(operation=OperationName.SQL_QUERY, arguments={"question": question})
        if any(term in lowered for term in ("manager", "reports to", "reporting")):
            return QueryPlan(operation=OperationName.SQL_QUERY, arguments={"question": question})
        if "status" in lowered:
            return QueryPlan(operation=OperationName.STATUS_COUNTS)
        if "active" in lowered and any(
            term in lowered for term in ("how many", "count", "headcount", "total")
        ):
            return QueryPlan(
                operation=OperationName.ACTIVE_EMPLOYEE_COUNT,
                arguments={"status": "ACTIVE"},
            )
        if "department" in lowered:
            return QueryPlan(operation=OperationName.DEPARTMENT_COUNTS)
        if "headcount" in lowered or "total" in lowered or "how many" in lowered:
            return QueryPlan(operation=OperationName.HEADCOUNT)
        return QueryPlan(operation=OperationName.SQL_QUERY, arguments={"question": question})

    async def _employee_lookup(self, arguments: dict[str, Any]) -> dict:
        result = await self._analytics.lookup_employee(**_lookup_filters(arguments))
        return result.model_dump(mode="json")

    async def _employee_certifications(self, arguments: dict[str, Any]) -> dict:
        result = await self._analytics.employee_certifications(**_lookup_filters(arguments))
        return result.model_dump(mode="json")

    async def _sql_query(self, arguments: dict[str, Any]) -> dict:
        question = str(arguments.get("question", ""))
        if self._sql_tool is None:
            return SqlResult(question=question, sql="", error="sql_tool_unavailable").model_dump(
                mode="json"
            )
        result = await self._sql_tool.execute(question)
        return result.model_dump(mode="json")

    async def _certification_counts_by_department(self, arguments: dict[str, Any]) -> list:
        headcounts = await self._analytics.department_counts()
        counts = await self._analytics.certification_counts_by_department()
        by_department = {row.department: row.certification_count for row in counts}
        rows: list[dict[str, int | float | str]] = []
        for headcount in headcounts:
            employees = headcount.employee_count
            certifications = by_department.get(headcount.department, 0)
            rows.append(
                {
                    "department": headcount.department,
                    "employees": employees,
                    "certifications": certifications,
                    "avg_certifications_per_employee": (
                        round(certifications / employees, 2) if employees else 0.0
                    ),
                }
            )
        return rows

    async def _department_counts(self, arguments: dict[str, Any]) -> list:
        return [item.model_dump() for item in await self._analytics.department_counts()]

    async def _status_counts(self, arguments: dict[str, Any]) -> list:
        return [item.model_dump() for item in await self._analytics.status_counts()]

    async def _active_employee_count(self, arguments: dict[str, Any]) -> dict:
        status = str(arguments.get("status", "ACTIVE"))
        return (await self._analytics.active_employee_count(status)).model_dump()

    async def _headcount(self, arguments: dict[str, Any]) -> dict:
        return (await self._analytics.headcount()).model_dump()

    async def _expiring_certifications(self, arguments: dict[str, Any]) -> list:
        days = int(arguments.get("within_days", 90))
        return [item.model_dump() for item in await self._analytics.expiring_certifications(days)]

    async def _skill_match(self, arguments: dict[str, Any]) -> list:
        raw_skills = arguments.get("skills") or []
        skills = [raw_skills] if isinstance(raw_skills, str) else raw_skills
        normalized = [str(skill) for skill in skills][:10]
        return [item.model_dump() for item in await self._analytics.skill_matches(normalized)]

    async def _active_leave(self, arguments: dict[str, Any]) -> dict:
        return (await self._analytics.active_leave()).model_dump()

    async def _turnover(self, arguments: dict[str, Any]) -> list:
        return [item.model_dump() for item in await self._analytics.turnover()]

    async def _training_completions(self, arguments: dict[str, Any]) -> list:
        program = str(arguments.get("program_name", "Security Awareness"))
        return [item.model_dump() for item in await self._analytics.training_completions(program)]

    async def _leave_compliance(self, arguments: dict[str, Any]) -> dict:
        question = str(arguments.get("question", ""))
        sql_result = await self._sql_query({"question": question})
        subject = "annual_leave"
        lowered = question.lower()
        if "sick" in lowered:
            subject = "sick_leave"
        elif "parental" in lowered or "maternity" in lowered or "paternity" in lowered:
            subject = "parental_leave"
        rules: list[dict[str, Any]] = []
        if self._policies is not None:
            try:
                response = await self._policies.rules(rule_type="leave_entitlement", subject=subject)
                rules = [r.model_dump() for r in response.rules]
            except Exception:
                rules = []
        rows = sql_result.get("rows", []) if isinstance(sql_result, dict) else []
        limit = rules[0]["value"] if rules else None
        if limit is not None:
            for row in rows:
                used = row.get("used_days")
                allocated = row.get("allocated_days")
                try:
                    row["policy_limit_days"] = limit
                    row["exceeds_policy_limit"] = float(used) > float(limit) if used is not None else None
                    row["exceeds_allocated"] = float(used) > float(allocated) if used is not None and allocated is not None else None
                except (TypeError, ValueError):
                    row["policy_limit_days"] = limit
        return {
            "question": question,
            "policy_rules": rules,
            "rows": rows,
            "row_count": len(rows),
            "policy_limit_days": limit,
            "comparison_basis": "used_days_vs_policy_limit" if limit is not None else "used_days_vs_allocated_only",
            "sql": sql_result.get("sql", "") if isinstance(sql_result, dict) else "",
            "error": sql_result.get("error") if isinstance(sql_result, dict) else None,
        }
