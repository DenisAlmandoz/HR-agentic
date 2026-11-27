from agents.answer_composer_agent import (
    NO_DIRECT_ANSWER,
    NO_MATCHING_DATA,
    NO_POLICY_ANSWER,
    AnswerComposerAgent,
    deterministic_answer,
)
from agents.llm.base import LLMProvider, LLMResponse
from agents.models import QueryPlan
from agents.policy_agent import PolicyAgent
from agents.question_router_agent import QuestionRouterAgent
from agents.services.employee_analytics_service import EmployeeAnalyticsService
from agents.services.policy_service import PolicyService
from agents.state import AgentState
from agents.structured_query_agent import OperationName, StructuredQueryAgent, _normalize_plan
from rel_database.repositories.employee import EmployeeRepository
from rel_database.repositories.policy import PolicyRepository
from vector_database.base import ScoredDocument, relevant_policy_documents


async def test_router_rules() -> None:
    router = QuestionRouterAgent(LLMProvider())
    assert await router.route("What is the annual leave policy?") == "policy"
    assert await router.route("How much annual leave do employees get?") == "policy"
    assert await router.route("How many employees are in each department?") == "structured"
    assert await router.route("Generate an HR report") == "report"
    assert (
        await router.route("Which employees with Python skills and what is the policy?") == "hybrid"
    )


async def test_supervisor_plans_multiple_collectors() -> None:
    router = QuestionRouterAgent(LLMProvider())
    plan = await router.plan(
        "How many certifications on average per person does each person have in each department?"
    )
    assert plan.route == "structured"
    assert plan.steps == ["structured"]


async def test_department_certification_question_uses_single_structured_operation() -> None:
    analytics = EmployeeAnalyticsService(EmployeeRepository(object()))
    agent = StructuredQueryAgent(analytics, LLMProvider())
    plan = agent._rule_plan(
        "How many certifications on average per person does each person have in each department?"
    )
    assert plan.operation is OperationName.CERTIFICATION_COUNTS_BY_DEPARTMENT
    assert plan.arguments == {}


async def test_router_routes_employee_lookup() -> None:
    router = QuestionRouterAgent(LLMProvider())
    assert await router.route("Tell me about Alice Stone") == "structured"
    assert await router.route("Who is Alice Stone?") == "structured"
    assert await router.route("Details for alice@example.com") == "structured"
    assert await router.route("Noah Okafor (EMP00004)") == "structured"


async def test_employee_lookup_plan_extracts_identifier() -> None:
    analytics = EmployeeAnalyticsService(EmployeeRepository(object()))
    agent = StructuredQueryAgent(analytics, LLMProvider())
    assert agent._rule_plan("Tell me about Alice Stone").arguments == {"name": "Alice Stone"}
    assert agent._rule_plan("Show me the profile of Alice Stone").arguments == {
        "name": "Alice Stone"
    }
    assert agent._rule_plan("Look up employee EMP00001").arguments == {
        "employee_number": "EMP00001"
    }
    assert agent._rule_plan("Details for alice@example.com").arguments == {
        "email": "alice@example.com"
    }


async def test_employee_certification_plan_for_follow_up_question() -> None:
    analytics = EmployeeAnalyticsService(EmployeeRepository(object()))
    agent = StructuredQueryAgent(analytics, LLMProvider())
    plan = agent._rule_plan("Tell me about Amara Okafor. HOw many certification does she possess?")
    assert plan.operation is OperationName.EMPLOYEE_CERTIFICATIONS
    assert plan.arguments == {"name": "Amara Okafor"}


async def test_sql_query_plan_for_unsupported_question() -> None:
    analytics = EmployeeAnalyticsService(EmployeeRepository(object()))
    agent = StructuredQueryAgent(analytics, LLMProvider())
    plan = agent._rule_plan("How many employees are in each location?")
    assert plan.operation is OperationName.SQL_QUERY
    assert plan.arguments == {"question": "How many employees are in each location?"}


async def test_rule_plan_for_expiring_certifications() -> None:
    analytics = EmployeeAnalyticsService(EmployeeRepository(object()))
    agent = StructuredQueryAgent(analytics, LLMProvider())
    plan = agent._rule_plan("Which certifications expire in the next three months?")
    assert plan.operation is OperationName.EXPIRING_CERTIFICATIONS
    assert plan.arguments["within_days"] == 90


async def test_normalize_plan_uses_training_completions_for_named_program() -> None:
    question = "Which employees completed Security Awareness training?"
    plan = _normalize_plan(QueryPlan(operation=OperationName.SQL_QUERY), question)
    assert plan.operation is OperationName.TRAINING_COMPLETIONS
    assert plan.arguments == {"program_name": "security awareness"}


async def test_normalize_plan_keeps_simple_on_leave_question_as_active_leave() -> None:
    question = "Who is on leave today, and what does the annual leave policy say?"
    plan = _normalize_plan(QueryPlan(operation=OperationName.SQL_QUERY), question)
    assert plan.operation is OperationName.ACTIVE_LEAVE
    assert plan.arguments == {}


async def test_compliance_routes_to_hybrid_and_plans_leave_compliance() -> None:
    router = QuestionRouterAgent(LLMProvider())
    question = "Based on the annual leave policy, did any employee exceed permitted annual leave days?"
    assert await router.route(question) == "hybrid"
    agent = StructuredQueryAgent(EmployeeAnalyticsService(EmployeeRepository(object())), LLMProvider())
    plan = agent._rule_plan(question)
    assert plan.operation is OperationName.LEAVE_COMPLIANCE


async def test_training_gap_question_plans_training_gaps() -> None:
    agent = StructuredQueryAgent(EmployeeAnalyticsService(EmployeeRepository(object())), LLMProvider())
    plan = agent._rule_plan("How many employees did not complete Security Awareness training?")
    assert plan.operation is OperationName.TRAINING_GAPS


async def test_employee_leave_balance_routes_structured() -> None:
    router = QuestionRouterAgent(LLMProvider())
    assert await router.route("What is Alice Stone's annual leave balance?") == "structured"


async def test_structured_agent_executes(session, sample_data) -> None:
    analytics = EmployeeAnalyticsService(EmployeeRepository(session))
    agent = StructuredQueryAgent(analytics, LLMProvider())
    result = await agent.execute("How many employees are in each department?")
    assert result.plan.operation.value == "department_counts"
    assert len(result.data) == 2


def test_policy_relevance_filters_unrelated_excerpts() -> None:
    documents = [
        ScoredDocument(
            id="annual",
            text="Annual leave accrues at 2.08 days per month.",
            metadata={"policy_id": "p1", "title": "Annual Leave Policy"},
            score=0.31,
        ),
        ScoredDocument(
            id="travel",
            text="Business travel must be approved in advance by the budget owner.",
            metadata={"policy_id": "p2", "title": "Expense and Travel Policy"},
            score=0.24,
        ),
        ScoredDocument(
            id="expense",
            text="Expenses must be submitted with receipts. Reimbursements are paid monthly.",
            metadata={"policy_id": "p2", "title": "Expense and Travel Policy"},
            score=0.09,
        ),
    ]

    assert [doc.id for doc in relevant_policy_documents("annual leave entitlement", documents)] == [
        "annual"
    ]
    assert [doc.id for doc in relevant_policy_documents("expense reimbursement", documents)] == [
        "travel",
        "expense",
    ]
    assert relevant_policy_documents("what is the zorblatt policy?", documents) == []


async def test_policy_agent_retrieves(session, sample_data, context) -> None:
    vector_store = context.vector_store
    await vector_store.upsert([])
    service = PolicyService(PolicyRepository(session), vector_store)
    agent = PolicyAgent(service)
    result = await agent.retrieve("annual leave", top_k=3)
    assert result.retrieved == []


def test_deterministic_composer() -> None:
    state = AgentState(
        question="How many employees?",
        route="structured",
        plan={"operation": "headcount"},
        data={"total_employees": 1000},
    )
    answer = AnswerComposerAgent(LLMProvider())._llm.available

    assert answer is False
    assert deterministic_answer(state) == "Total employees: 1000."


def test_deterministic_composer_summarizes_structured_output() -> None:
    state = AgentState(
        question="How many employees are in each department?",
        route="structured",
        plan={"operation": "department_counts"},
        data=[
            {"department": "Engineering", "employee_count": 2},
            {"department": "People & Culture", "employee_count": 1},
        ],
    )
    answer = deterministic_answer(state)
    assert "3 employees across 2 departments" in answer
    assert "Engineering: 2" in answer
    assert "People & Culture: 1" in answer
    assert "{" not in answer


def test_deterministic_composer_says_when_policy_is_unknown() -> None:
    state = AgentState(question="What is the zorblatt policy?", route="policy", retrieved=[])
    assert deterministic_answer(state) == NO_POLICY_ANSWER


def test_deterministic_composer_says_when_structured_data_is_empty() -> None:
    state = AgentState(
        question="Which employees have zorblatt certification?",
        route="structured",
        plan={"operation": "employee_certifications"},
        data=[],
    )
    assert deterministic_answer(state) == NO_MATCHING_DATA


def test_deterministic_composer_does_not_dump_unsupported_data() -> None:
    state = AgentState(
        question="What is the zorblatt metric?",
        route="structured",
        data={"opaque": True},
    )
    answer = deterministic_answer(state)
    assert answer == NO_DIRECT_ANSWER
    assert "opaque" not in answer


def test_deterministic_composer_reports_missing_employee_politely() -> None:
    state = AgentState(
        question="Tell me about Zed Unknown.",
        route="structured",
        plan={"operation": "employee_lookup"},
        data={"query": "Zed Unknown", "employee": None, "matches": []},
    )
    assert deterministic_answer(state) == (
        "I couldn't find an employee matching Zed Unknown in the available data."
    )


async def test_composer_does_not_let_llm_invent_missing_policy_answer() -> None:
    class FabricatingLLM(LLMProvider):
        @property
        def available(self) -> bool:
            return True

        async def generate(self, messages, *, temperature=0.0, max_tokens=None) -> LLMResponse:
            return LLMResponse(text="The policy grants 42 days.", model="fake")

    state = AgentState(question="What is the zorblatt policy?", route="policy", retrieved=[])
    result = await AnswerComposerAgent(FabricatingLLM()).compose(state)
    assert result.answer == NO_POLICY_ANSWER
    assert result.error is None
