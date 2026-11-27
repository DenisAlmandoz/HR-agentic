import json

from agents.llm.base import LLMProvider
from agents.models import ComposeResult
from agents.observability import track
from agents.state import AgentState

NO_DIRECT_ANSWER = (
    "I cannot answer this from the available HR database or policy sources. "
    "The requested information was not found in the connected data sources."
)
NO_POLICY_ANSWER = (
    "I cannot answer this from the available policy sources. "
    "No relevant policy document was found in the knowledge base."
)
NO_MATCHING_DATA = (
    "I couldn't find matching records in the available HR database for this request."
)
NO_SAFE_QUERY = (
    "I couldn't safely retrieve this from the available HR database. "
    "The question could not be mapped to a verified read-only query."
)
NO_EMPLOYEE_MATCH_PREFIX = "I couldn't find an employee matching"
NO_INSUFFICIENT_EVIDENCE = (
    "I found partial data, but I cannot fully verify the answer from the available HR database "
    "and policy sources. Missing or insufficient evidence is noted below."
)

_NO_ANSWER_MESSAGES = (
    NO_DIRECT_ANSWER,
    NO_POLICY_ANSWER,
    NO_MATCHING_DATA,
    NO_SAFE_QUERY,
    NO_EMPLOYEE_MATCH_PREFIX,
    NO_INSUFFICIENT_EVIDENCE,
)


def _is_no_answer(answer: str) -> bool:
    return any(message in answer for message in _NO_ANSWER_MESSAGES)


def answerish(sections: list[str]) -> str:
    return "\n".join(sections)


def _field(row: dict, name: str, default: str = "") -> str:
    value = row.get(name, default)
    return default if value is None else str(value)


def _count(row: dict, name: str = "employee_count", default: int = 0) -> int:
    try:
        return int(row.get(name, default))
    except (TypeError, ValueError):
        return default


def _rows(value: object) -> list[dict]:
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)]


def _fallback_data(data: object) -> str:
    if isinstance(data, list) and not data:
        return NO_MATCHING_DATA
    return NO_DIRECT_ANSWER


def _summarize_employee_lookup(data: object) -> str | None:
    if not isinstance(data, dict):
        return NO_MATCHING_DATA if isinstance(data, list) and not data else None
    if "employee" not in data:
        return None

    query = _field(data, "query", "your request")
    employee = data.get("employee")
    if isinstance(employee, dict):
        name = f"{_field(employee, 'first_name')} {_field(employee, 'last_name')}".strip()
        skills = [str(skill) for skill in employee.get("skills", [])]
        certifications = [str(cert) for cert in employee.get("certifications", [])]
        manager = _field(employee, "manager", "not assigned") or "not assigned"
        sections = [
            f"{name} ({_field(employee, 'employee_number', 'no employee number')}) works in "
            f"{_field(employee, 'department', 'an unknown department')} as "
            f"{_field(employee, 'position', 'an unknown role')} in "
            f"{_field(employee, 'location', 'an unknown location')}.",
            f"Status: {_field(employee, 'employment_status', 'unknown')}; "
            f"employment type: {_field(employee, 'employment_type', 'unknown')}; "
            f"hired: {_field(employee, 'hire_date', 'unknown')}.",
            f"Manager: {manager}.",
        ]
        if skills:
            sections.append(f"Skills: {', '.join(skills)}.")
        if certifications:
            sections.append(f"Certifications: {', '.join(certifications)}.")
        return "\n".join(sections)

    matches = _rows(data.get("matches"))
    if matches:
        details = "; ".join(
            f"{_field(row, 'first_name')} {_field(row, 'last_name')} "
            f"({_field(row, 'employee_number')}) - "
            f"{_field(row, 'department')} / {_field(row, 'position')}"
            for row in matches[:8]
        )
        suffix = f" and {len(matches) - 8} more." if len(matches) > 8 else "."
        return (
            f"Found {len(matches)} employee(s) matching {query}: {details}{suffix} "
            "Ask by employee number for full details."
        )
    return f"{NO_EMPLOYEE_MATCH_PREFIX} {query} in the available data."


def _summarize_employee_certifications(data: object) -> str | None:
    if not isinstance(data, dict):
        return NO_MATCHING_DATA if isinstance(data, list) and not data else None

    query = _field(data, "query", "your request")
    employees = _rows(data.get("employees"))
    if not employees:
        return f"{NO_EMPLOYEE_MATCH_PREFIX} {query} in the available data."

    sections = []
    for employee in employees[:8]:
        name = f"{_field(employee, 'employee_name', 'Unknown employee')} "
        name += f"({_field(employee, 'employee_number', 'no employee number')})"
        count = _count(employee, "certification_count")
        certifications = [str(item) for item in employee.get("certifications", [])]
        details = ", ".join(certifications) if certifications else "none"
        sections.append(f"{name} has {count} certification(s): {details}.")
    if len(employees) > 8:
        sections.append(f"... and {len(employees) - 8} more employee(s).")
    if len(employees) > 1:
        sections.append("Ask by employee number for one person.")
    return " ".join(sections)


def _summarize_sql(data: object) -> str | None:
    if not isinstance(data, dict):
        return None

    error = data.get("error")
    if error:
        return f"{NO_SAFE_QUERY} ({error})"

    rows = _rows(data.get("rows"))
    columns = [str(column) for column in data.get("columns", [])]
    count = _count(data, "row_count", len(rows))
    if not rows:
        return NO_MATCHING_DATA

    sections = [f"Found {count} row(s)."]
    priority = (
        "employee_number",
        "employee_name",
        "leave_type",
        "remaining_days",
        "allocated_days",
        "used_days",
        "employment_type",
        "department",
        "location",
    )
    ordered = [column for column in priority if column in columns]
    ordered.extend(column for column in columns if column not in ordered)
    for row in rows[:10]:
        details = "; ".join(f"{column}: {_field(row, column)}" for column in ordered[:6])
        sections.append(f"- {details}")
    if count > 10:
        sections.append(f"... and {count - 10} more row(s).")
    return "\n".join(sections)


def _summarize_structured(operation: str, data: object) -> str | None:
    rows = _rows(data)

    if operation == "employee_lookup":
        return _summarize_employee_lookup(data)

    if operation == "employee_certifications":
        return _summarize_employee_certifications(data)

    if operation in {"sql_query", "training_gaps"}:
        return _summarize_sql(data)

    if operation == "leave_compliance" and isinstance(data, dict):
        rows = _rows(data.get("rows"))
        limit = data.get("policy_limit_days")
        basis = _field(data, "comparison_basis", "used_days_vs_allocated_only")
        if not rows:
            return NO_MATCHING_DATA
        details = "; ".join(
            f"{_field(row, 'employee_name', 'Unknown')} ({_field(row, 'employee_number')}) "
            f"used {_field(row, 'used_days')} / allocated {_field(row, 'allocated_days')}"
            + (f" / policy limit {limit}" if limit is not None else "")
            for row in rows[:8]
        )
        suffix = f" and {len(rows) - 8} more." if len(rows) > 8 else "."
        if limit is None:
            return (
                f"Found {len(rows)} potential leave compliance record(s) based on allocated days only: "
                f"{details}{suffix} {NO_INSUFFICIENT_EVIDENCE}"
            )
        return (
            f"Found {len(rows)} leave compliance record(s) (basis: {basis}, policy limit {limit} days): "
            f"{details}{suffix}"
        )

    if operation == "certification_counts_by_department" and rows:
        total_employees = sum(_count(row, "employees") for row in rows)
        total_certifications = sum(_count(row, "certifications") for row in rows)
        overall = round(total_certifications / total_employees, 2) if total_employees else 0.0
        details = "; ".join(
            f"{_field(row, 'department', 'Unknown')}: "
            f"{_count(row, 'certifications')} certification(s) / "
            f"{_count(row, 'employees')} employee(s), "
            f"avg {float(_field(row, 'avg_certifications_per_employee', '0')):.2f}"
            for row in rows
        )
        return (
            f"Average certifications per employee by department (overall {overall:.2f}): "
            f"{details}."
        )

    if operation == "headcount" and isinstance(data, dict):
        return f"Total employees: {_field(data, 'total_employees', 'unknown')}."

    if operation == "active_employee_count" and isinstance(data, dict):
        return (
            f"{_field(data, 'status', 'Selected')} employees: "
            f"{_field(data, 'employee_count', 'unknown')}."
        )

    if operation == "department_counts" and rows:
        total = sum(_count(row) for row in rows)
        details = "; ".join(
            f"{_field(row, 'department', 'Unknown')}: {_count(row)}" for row in rows
        )
        return f"There are {total} employees across {len(rows)} departments. {details}."

    if operation == "status_counts" and rows:
        details = "; ".join(f"{_field(row, 'status', 'Unknown')}: {_count(row)}" for row in rows)
        return f"Employment status breakdown: {details}."

    if operation == "expiring_certifications" and rows:
        details = "; ".join(
            f"{_field(row, 'employee_name', 'Unknown employee')} - "
            f"{_field(row, 'certification', 'unknown certification')} "
            f"({_field(row, 'expires_on', 'unknown date')})"
            for row in rows[:8]
        )
        suffix = f" and {len(rows) - 8} more." if len(rows) > 8 else "."
        return f"{len(rows)} certification(s) expire in the requested period: {details}{suffix}"

    if operation == "skill_match" and rows:
        details = "; ".join(
            f"{_field(row, 'employee_name', 'Unknown employee')} "
            f"({', '.join(str(skill) for skill in row.get('matched_skills', []))})"
            for row in rows[:8]
        )
        suffix = f" and {len(rows) - 8} more." if len(rows) > 8 else "."
        return f"{len(rows)} employee(s) matched the requested skills: {details}{suffix}"

    if operation == "active_leave" and isinstance(data, dict):
        date = _field(data, "date", "the requested date")
        count = _field(data, "employees_on_leave", "unknown")
        return f"As of {date}, {count} employee(s) are on leave."

    if operation == "turnover" and rows:
        details = "; ".join(
            f"{_field(row, 'department', 'Unknown')}: "
            f"{_field(row, 'period_start', '?')} to {_field(row, 'period_end', '?')}, "
            f"{_field(row, 'departures', '0')} departures, "
            f"rate {_field(row, 'turnover_rate', '0')}"
            for row in rows[:8]
        )
        suffix = f" and {len(rows) - 8} more." if len(rows) > 8 else "."
        return f"Found {len(rows)} turnover record(s): {details}{suffix}"

    if operation == "training_completions" and rows:
        details = "; ".join(
            f"{_field(row, 'employee_name', 'Unknown employee')} - "
            f"{_field(row, 'program', 'unknown program')} "
            f"({_field(row, 'completed_on', 'unknown date')})"
            for row in rows[:8]
        )
        suffix = f" and {len(rows) - 8} more." if len(rows) > 8 else "."
        return f"{len(rows)} training completion(s) were found: {details}{suffix}"

    if isinstance(data, list) and not data:
        return NO_MATCHING_DATA
    return None


def _summarize_report(data: object) -> str | None:
    if not isinstance(data, dict) or "topic" not in data:
        return None

    sections = [f"HR report for {_field(data, 'topic', 'the requested topic')}:"]
    mappings = (
        ("Headcount by department", "headcount_by_department", "department_counts"),
        ("Employment status", "employment_status", "status_counts"),
        ("Expiring certifications", "expiring_certifications_90d", "expiring_certifications"),
        ("Turnover", "turnover", "turnover"),
    )
    for label, key, operation in mappings:
        summary = _summarize_structured(operation, data.get(key))
        if summary:
            sections.append(f"{label}: {summary}")

    references = _rows(data.get("policy_references"))
    if references:
        titles = "; ".join(_field(row, "title", "Untitled policy") for row in references[:5])
        sections.append(f"Policy references: {titles}.")

    return "\n".join(sections)


def _summarize_policy(retrieved: object) -> list[str]:
    hits = (
        [hit for hit in retrieved if isinstance(hit, dict)] if isinstance(retrieved, list) else []
    )
    if not hits:
        return [NO_POLICY_ANSWER]

    sections = [f"Based on {len(hits)} retrieved policy excerpt(s):"]
    for hit in hits[:4]:
        title = _field(hit, "title", "Untitled policy")
        content = str(hit.get("content", "")).strip()[:700]
        sections.append(f"- {title}: {content}")
    return sections


def deterministic_answer(state: AgentState) -> str:
    question = state["question"]
    data = state.get("data")
    plan = state.get("plan")
    operation = str(plan.get("operation", "")) if isinstance(plan, dict) else ""

    sections: list[str] = []
    report_summary = _summarize_report(data)
    if report_summary:
        sections.append(report_summary)
    else:
        observations = [item for item in (state.get("observations") or []) if isinstance(item, dict)]
        observed_summaries: list[str] = []
        for observation in observations:
            if observation.get("agent") != "structured" or observation.get("data") is None:
                continue
            observed_operation = str(observation.get("operation") or operation)
            summary = (
                _summarize_structured(observed_operation, observation["data"])
                if observed_operation
                else _fallback_data(observation["data"])
            )
            if summary and summary not in observed_summaries:
                observed_summaries.append(summary)
        if observed_summaries:
            sections.extend(observed_summaries)
        else:
            collected = state.get("collected") or {}
            structured_data = data
            if (structured_data is None or not operation) and isinstance(collected, dict):
                for key in ("structured",):
                    if collected.get(key) is not None:
                        structured_data = collected[key]
                        break
            if operation and structured_data is not None:
                summary = _summarize_structured(operation, structured_data)
                if summary:
                    sections.append(summary)
            elif structured_data is not None:
                sections.append(_fallback_data(structured_data))

    retrieved = state.get("retrieved") or []
    if retrieved:
        sections.extend(_summarize_policy(retrieved))
    elif state.get("route") in {"policy", "hybrid"}:
        sections.append(NO_POLICY_ANSWER)

    observations = [item for item in (state.get("observations") or []) if isinstance(item, dict)]
    statuses = {str(item.get("status")) for item in observations}
    if not sections:
        sections.append(NO_DIRECT_ANSWER)
    answer = "\n".join(sections)
    if "insufficient" in statuses and NO_INSUFFICIENT_EVIDENCE not in answer:
        answer = f"{answer}\n{NO_INSUFFICIENT_EVIDENCE}"
    if "draft" in question.lower() or "write an email" in question.lower():
        if _is_no_answer(answer):
            return (
                "Subject: HR information request\n\nHello team,\n\n"
                "I could not draft a fully verified response because the requested information "
                "is not available in the connected HR database or policy sources.\n\n"
                f"{answer}\n\nKind regards,\nHR Team"
            )
        return (
            "Subject: HR information request\n\nHello team,\n\n"
            "Please find below the information requested.\n\n"
            f"{answer}\n\nKind regards,\nHR Team"
        )
    return answer


def deterministic_compose(state: AgentState) -> ComposeResult:
    return ComposeResult(answer=deterministic_answer(state), data=state.get("data"))


class AnswerComposerAgent:
    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    @track(name="composer.compose", tags=["composer"], create_duplicate_root_span=False)
    async def compose(self, state: AgentState) -> ComposeResult:
        fallback = deterministic_compose(state)
        if not self._llm.available or _is_no_answer(fallback.answer):
            return fallback
        try:
            evidence = [
                {
                    "step": item.get("step"),
                    "agent": item.get("agent"),
                    "status": item.get("status"),
                    "summary": item.get("summary"),
                    "operation": item.get("operation"),
                    "data": item.get("data"),
                }
                for item in (state.get("observations") or [])
                if isinstance(item, dict)
            ]
            context = json.dumps(
                {
                    "question": state["question"],
                    "route": state.get("route"),
                    "steps": state.get("steps") or [],
                    "replans": state.get("replan_count", 0),
                    "evidence": evidence,
                    "collected_data": state.get("collected") or {},
                    "policy_excerpts": state.get("retrieved") or [],
                },
                default=str,
            )[:12000]
            response = await self._llm.generate(
                [
                    {
                        "role": "system",
                        "content": (
                            "You are an HR assistant. Answer using only supplied HR database data and "
                            "retrieved policy excerpts. Never invent facts. If evidence is missing, "
                            "conflicting, or not directly comparable, explicitly say the answer cannot "
                            "be verified from available sources. For hybrid questions, connect policy "
                            "limits/rules to employee records only when both are present; cite policy "
                            "titles. Preserve stated limitations. Be concise and factual."
                        ),
                    },
                    {"role": "user", "content": context},
                ]
            )
            return fallback.model_copy(update={"answer": response.text.strip() or fallback.answer})
        except Exception:
            return fallback.model_copy(update={"error": "llm_composition_unavailable"})
