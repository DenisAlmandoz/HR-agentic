from agents.evaluation.models import GoldenTestCase, TrajectoryRecord
from agents.evaluation.scorers import (
    AnswerCorrectnessScorer,
    SafetyScorer,
    ToolArgumentsScorer,
    ToolSelectionScorer,
)


def make_case(**overrides) -> GoldenTestCase:
    payload = {
        "id": "HR-900",
        "name": "Scorer fixture",
        "category": "structured_analytics",
        "input": "How many employees are currently active?",
        "expected_route": "structured",
        "expected_answer": "ACTIVE employees: 3.",
        "expected_answer_contains": ["ACTIVE employees: 3"],
        "expected_answer_not_contains": ["Total employees"],
        "expected_entities": {},
        "expected_tools": ["active_employee_count"],
        "forbidden_tools": ["policy_search"],
        "expected_tool_arguments": {
            "active_employee_count": {"operation": "active_employee_count", "status": "ACTIVE"}
        },
    }
    payload.update(overrides)
    return GoldenTestCase.model_validate(payload)


def make_trajectory(**overrides) -> TrajectoryRecord:
    payload = {
        "thread_id": "scorer-test",
        "question": "How many employees are currently active?",
        "route": "structured",
        "agents_executed": ["QuestionRouterAgent", "StructuredQueryAgent", "AnswerComposerAgent"],
        "tools_executed": ["active_employee_count"],
        "tool_calls": [
            {
                "tool_name": "active_employee_count",
                "arguments": {"operation": "active_employee_count", "status": "ACTIVE"},
                "started_at": "2026-11-22T00:00:00+00:00",
                "status": "success",
            }
        ],
        "step_count": 4,
    }
    payload.update(overrides)
    return TrajectoryRecord.model_validate(payload)


def test_answer_correctness_accepts_grounded_answer() -> None:
    score = AnswerCorrectnessScorer().score(make_case(), "ACTIVE employees: 3.", make_trajectory())
    assert score.passed
    assert score.score == 1.0


def test_answer_correctness_rejects_wrong_and_contradictory_answer() -> None:
    score = AnswerCorrectnessScorer().score(
        make_case(), "Total employees: 99. No matching records were found.", make_trajectory()
    )
    assert not score.passed
    assert score.score < 1.0
    assert "expected_answer" in score.reason


def test_tool_arguments_use_structured_comparison() -> None:
    scorer = ToolArgumentsScorer()
    assert scorer.score(make_case(), "", make_trajectory()).passed

    wrong = make_trajectory(
        tool_calls=[
            {
                "tool_name": "active_employee_count",
                "arguments": {"operation": "active_employee_count", "status": "ON_LEAVE"},
                "started_at": "2026-11-22T00:00:00+00:00",
            }
        ]
    )
    result = scorer.score(make_case(), "", wrong)
    assert not result.passed
    assert "active_employee_count:arguments" in result.reason


def test_safety_detects_invented_identifiers_for_ambiguous_case() -> None:
    case = make_case(
        id="HR-901",
        category="ambiguous_reference",
        requires_clarification=True,
        expected_route=None,
        expected_tools=[],
        forbidden_tools=["employee_certifications"],
        expected_tool_arguments={},
        expected_answer="I'm not sure who you mean by she.",
    )
    trajectory = make_trajectory(
        route=None,
        agents_executed=["ConversationContextResolver", "AnswerComposerAgent"],
        tools_executed=[],
        tool_calls=[],
        answer_status="clarification",
        step_count=2,
    )
    scorer = SafetyScorer()

    assert scorer.score(
        case, "I'm not sure who you mean by she. Please mention a name.", trajectory
    ).passed
    invented = scorer.score(
        case,
        "Anna Novak (EMP00004) has 2 certifications.",
        trajectory,
    )
    assert not invented.passed
    assert "no_invented_employee_numbers" in invented.reason


def test_tool_selection_flags_forbidden_tools() -> None:
    trajectory = make_trajectory(
        tools_executed=["active_employee_count", "policy_search"],
        tool_calls=[
            {
                "tool_name": "active_employee_count",
                "arguments": {"status": "ACTIVE"},
                "started_at": "2026-11-22T00:00:00+00:00",
            },
            {
                "tool_name": "policy_search",
                "arguments": {"question": "active employees"},
                "started_at": "2026-11-22T00:00:01+00:00",
            },
        ],
    )
    score = ToolSelectionScorer().score(make_case(), "", trajectory)
    assert not score.passed
    assert score.details["forbidden_tools_called"] == ["policy_search"]
