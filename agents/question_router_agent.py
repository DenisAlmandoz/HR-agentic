import json
import re

from agents.llm.base import LLMProvider
from agents.models import SupervisorPlan
from agents.observability import track

ROUTES = {"structured", "policy", "hybrid", "report"}
STEPS = {"structured", "policy", "report"}

STRUCTURED_HINTS = (
    "tell me about",
    "details for",
    "profile of",
    "who is",
    "look up employee",
    "find employee",
    "employee details",
    "show me employee",
    "location",
    "office",
    "city",
    "country",
    "position",
    "job title",
    "leave balance",
    "remaining leave",
    "manager",
    "reports to",
    "reporting",
    "enrollment",
    "enrolled",
    "how many",
    "which employees",
    "expiring",
    "certification",
    "skill",
    "python",
    "azure",
    "turnover",
    "training",
    "on leave",
    "department",
    "headcount",
    "experience with",
    "bypass",
    "exceeded",
    "over allocated",
    "more than allocated",
    "permitted days",
    "allowed days",
    "compliant",
    "compliance",
    "violat",
    "not completed",
    "didn't complete",
    "did not complete",
)
POLICY_HINTS = (
    "policy",
    "policies",
    "procedure",
    "onboarding",
    "entitled",
    "entitlement",
    "annual leave",
    "parental leave",
    "how much leave",
    "how many days",
    "request parental",
    "reimbursement",
    "expense",
    "travel",
    "rule",
)
DRAFT_HINTS = ("draft", "write an email", "write a message", "compose")
REPORT_HINTS = ("hr report", "generate a report", "full report")
EMPLOYEE_NUMBER_HINT = re.compile(r"\bEMP\d{4,8}\b", re.IGNORECASE)


def has_structured_hints(question: str) -> bool:
    lowered = question.lower()
    return any(hint in lowered for hint in STRUCTURED_HINTS) or bool(
        EMPLOYEE_NUMBER_HINT.search(question)
    )


def has_policy_hints(question: str) -> bool:
    lowered = question.lower()
    return any(hint in lowered for hint in POLICY_HINTS)


def extract_json(text: str) -> dict:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        msg = "Model response did not contain JSON"
        raise ValueError(msg)
    payload = json.loads(text[start : end + 1])
    if not isinstance(payload, dict):
        msg = "Model response must be a JSON object"
        raise ValueError(msg)
    return payload


class QuestionRouterAgent:
    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    @track(name="router.route", tags=["router"], create_duplicate_root_span=False)
    async def route(self, question: str) -> str:
        if self._llm.available:
            try:
                response = await self._llm.generate(
                    [
                        {
                            "role": "system",
                            "content": (
                                "Classify the HR question. Reply with JSON only: "
                                '{"route": "structured|policy|hybrid|report"}. '
                                "structured = employee data query, policy = policy knowledge, "
                                "hybrid = needs both, report = multi-attribute HR report."
                            ),
                        },
                        {"role": "user", "content": question},
                    ],
                    max_tokens=64,
                )
                route = str(extract_json(response.text).get("route", ""))
                if route in ROUTES:
                    return route
            except (ValueError, json.JSONDecodeError):
                pass
        return self._rule_route(question)

    @track(name="router.plan", tags=["router"], create_duplicate_root_span=False)
    async def plan(self, question: str) -> SupervisorPlan:
        route = await self.route(question)
        fallback = self._rule_steps(question, route)
        if len(fallback) > 1:
            resolved = "hybrid" if "policy" in fallback else "structured"
            return SupervisorPlan(route=resolved, steps=fallback)
        if self._llm.available:
            try:
                response = await self._llm.generate(
                    [
                        {
                            "role": "system",
                            "content": (
                                "You are a supervisor deciding which data collectors are needed. "
                                "Reply with JSON only: "
                                '{"steps": ["<name>", ...]}. '
                                "Allowed names: structured, policy, report. "
                                "Use more than one step only when the question clearly needs "
                                "several datasets that must be combined."
                            ),
                        },
                        {"role": "user", "content": question},
                    ],
                    max_tokens=200,
                )
                steps = [str(step) for step in extract_json(response.text).get("steps", [])]
                if steps and len(steps) <= 4 and all(step in STEPS for step in steps):
                    return SupervisorPlan(route=route, steps=steps)
            except (ValueError, json.JSONDecodeError):
                pass
        return SupervisorPlan(route=route, steps=fallback)

    @staticmethod
    def has_structured_hints(question: str) -> bool:
        return has_structured_hints(question)

    @staticmethod
    def has_policy_hints(question: str) -> bool:
        return has_policy_hints(question)

    @staticmethod
    def _rule_steps(question: str, route: str) -> list[str]:
        lowered = question.lower()
        certification_requested = "certification" in lowered or "certifications" in lowered
        department_requested = "department" in lowered or "departments" in lowered
        if certification_requested and department_requested:
            return ["structured"]
        if route == "hybrid":
            return ["structured", "policy"]
        if route == "report":
            return ["report"]
        if route == "policy":
            return ["policy"]
        return ["structured"]

    @staticmethod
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
        data_terms = any(
            term in lowered
            for term in (
                "vacation",
                "annual leave",
                "leave",
                "pto",
                "training",
                "certification",
                "employee",
            )
        )
        return audit and data_terms

    def _rule_route(self, question: str) -> str:
        lowered = question.lower()
        structured = self.has_structured_hints(question)
        policy = self.has_policy_hints(question)
        if any(hint in lowered for hint in REPORT_HINTS):
            return "report"
        if any(hint in lowered for hint in DRAFT_HINTS):
            return "policy"
        if policy and self._is_compliance_audit(question):
            return "hybrid"
        # Specific employee data questions (leave balance, profile, certs) should
        # stay structured even if they mention a leave type also used in policy hints.
        if structured and policy:
            if any(
                term in lowered
                for term in (
                    "leave balance",
                    "remaining leave",
                    "allocated leave",
                    "used leave",
                    "pto balance",
                )
            ) and re.search(r"\b(emp\d{4,8}|[A-Z][a-z]+(?:[ '-][A-Z][a-z]+)+)\b", question):
                return "structured"
            return "hybrid"
        if structured:
            return "structured"
        return "policy"
