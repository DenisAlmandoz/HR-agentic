from agents.answer_composer_agent import (
    NO_EMPLOYEE_MATCH_PREFIX,
    NO_POLICY_ANSWER,
    AnswerComposerAgent,
)
from agents.llm.base import LLMProvider, LLMResponse
from agents.models import (
    OperationName,
    PolicyCitation,
    QueryPlan,
    SupervisorPlan,
    ToolResult,
)
from agents.supervisor_agent import SupervisorAgent


class StubRouter:
    def __init__(self, plan: SupervisorPlan) -> None:
        self._plan = plan
        self.calls = 0

    async def plan(self, question: str) -> SupervisorPlan:
        self.calls += 1
        return self._plan


class StubStructured:
    def __init__(self, *results: ToolResult, error: Exception | None = None) -> None:
        self.results = list(results)
        self.error = error
        self.calls = 0

    async def execute(self, question: str) -> ToolResult:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.results[min(self.calls - 1, len(self.results) - 1)]


class StubPolicy:
    def __init__(self, *results: ToolResult) -> None:
        self.results = list(results)
        self.calls = 0

    async def retrieve(self, question: str, top_k: int = 5) -> ToolResult:
        self.calls += 1
        return self.results[min(self.calls - 1, len(self.results) - 1)]


def _structured(data: object, operation: OperationName = OperationName.HEADCOUNT) -> ToolResult:
    return ToolResult(plan=QueryPlan(operation=operation), data=data)


def _policy(text: str = "Annual leave accrues at 2.08 days per month.") -> ToolResult:
    hit = {
        "policy_id": "p1",
        "title": "Annual Leave Policy",
        "category": "leave",
        "chunk_index": 0,
        "content": text,
    }
    return ToolResult(
        retrieved=[hit],
        citations=[
            PolicyCitation(
                policy_id="p1",
                title="Annual Leave Policy",
                category="leave",
                chunk_index=0,
                excerpt=text,
            )
        ],
    )


def _graph(router: StubRouter, structured: StubStructured, policy: StubPolicy) -> SupervisorAgent:
    return SupervisorAgent(
        router,
        structured,
        policy,
        AnswerComposerAgent(LLMProvider()),
        object(),
    )


async def test_hybrid_plan_observes_and_combines_both_sources() -> None:
    router = StubRouter(SupervisorPlan(route="hybrid", steps=["structured", "policy"]))
    structured = StubStructured(_structured({"total_employees": 3}))
    policy = StubPolicy(_policy())

    state = await _graph(router, structured, policy).ask(
        "How many active employees are there and what is the annual leave policy?"
    )

    assert router.calls == 1
    assert [item["step"] for item in state.trace] == ["structured", "policy"]
    assert [item["status"] for item in state.observations] == ["ok", "ok"]
    assert state.data == {"total_employees": 3}
    assert "Total employees: 3." in state.answer
    assert "Annual Leave Policy" in state.answer
    assert len(state.citations) == 1


async def test_empty_structured_result_triggers_deterministic_policy_replan() -> None:
    router = StubRouter(SupervisorPlan(route="structured", steps=["structured"]))
    structured = StubStructured(
        _structured(
            {"query": "Zed Unknown", "employee": None, "matches": []},
            OperationName.EMPLOYEE_LOOKUP,
        )
    )
    policy = StubPolicy(_policy())

    state = await _graph(router, structured, policy).ask(
        "Tell me about the zorblatt certification for Zed Unknown."
    )

    assert router.calls == 1
    assert [item["step"] for item in state.trace] == ["structured", "policy"]
    assert [item["status"] for item in state.observations] == ["empty", "ok"]
    assert state.replan_count == 1
    assert NO_EMPLOYEE_MATCH_PREFIX in state.answer
    assert "Annual Leave Policy" in state.answer


async def test_empty_policy_result_triggers_structured_replan_when_structured_hints_exist() -> None:
    router = StubRouter(SupervisorPlan(route="policy", steps=["policy"]))
    structured = StubStructured(_structured({"total_employees": 3}))
    policy = StubPolicy(ToolResult())

    state = await _graph(router, structured, policy).ask(
        "What is the certification policy and how many certifications are there?"
    )

    assert [item["step"] for item in state.trace] == ["policy", "structured"]
    assert state.replan_count == 1
    assert NO_POLICY_ANSWER in state.answer
    assert "Total employees: 3." in state.answer


async def test_replan_budget_stops_after_one_follow_up_call() -> None:
    router = StubRouter(SupervisorPlan(route="structured", steps=["structured"]))
    structured = StubStructured(_structured([]))
    policy = StubPolicy(ToolResult())

    state = await _graph(router, structured, policy).ask(
        "How many employees have zorblatt certification?"
    )

    assert structured.calls == 1
    assert policy.calls == 1
    assert state.replan_count == 1
    assert state.next_step == "done"
    assert len(state.observations) == 2
    assert "couldn't find" in state.answer


async def test_collector_error_becomes_an_observation_and_allows_recovery() -> None:
    router = StubRouter(SupervisorPlan(route="structured", steps=["structured"]))
    structured = StubStructured(error=RuntimeError("analytics unavailable"))
    policy = StubPolicy(_policy())

    state = await _graph(router, structured, policy).ask("How many employees are active?")

    assert [item["step"] for item in state.trace] == ["structured", "policy"]
    assert state.observations[0]["status"] == "error"
    assert "analytics unavailable" in state.observations[0]["summary"]
    assert "Annual Leave Policy" in state.answer


async def test_no_answer_skips_llm_rewrite_to_save_tokens() -> None:
    class CountingLLM(LLMProvider):
        def __init__(self) -> None:
            self.calls = 0

        @property
        def available(self) -> bool:
            return True

        async def generate(self, messages, *, temperature=0.0, max_tokens=None) -> LLMResponse:
            self.calls += 1
            return LLMResponse(text="invented answer", model="fake")

    llm = CountingLLM()
    router = StubRouter(SupervisorPlan(route="policy", steps=["policy"]))
    structured = StubStructured(_structured({"total_employees": 3}))
    policy = StubPolicy(ToolResult())
    graph = SupervisorAgent(
        router,
        structured,
        policy,
        AnswerComposerAgent(llm),
        object(),
    )

    state = await graph.ask("What is the zorblatt policy?")

    assert llm.calls == 0
    assert state.answer == NO_POLICY_ANSWER
