from datetime import UTC, datetime

from agents.evaluation.models import GoldenTestCase
from agents.evaluation.scorers import TrajectoryCompletenessScorer
from agents.evaluation.trajectory_collector import TrajectoryCollector
from agents.telemetry import (
    EventKind,
    EventStatus,
    ExecutionEvent,
    sanitize_arguments,
)


def now() -> datetime:
    return datetime.now(UTC)


def make_case(**overrides) -> GoldenTestCase:
    payload = {
        "id": "HR-902",
        "name": "Trajectory fixture",
        "category": "structured_analytics",
        "input": "How many employees are currently active?",
        "expected_route": "structured",
        "expected_agents": ["QuestionRouterAgent", "StructuredQueryAgent", "AnswerComposerAgent"],
        "expected_agent_sequence": ["QuestionRouterAgent", "StructuredQueryAgent", "AnswerComposerAgent"],
        "expected_tools": ["active_employee_count"],
        "expected_answer_status": "answered",
    }
    payload.update(overrides)
    return GoldenTestCase.model_validate(payload)


def test_collector_builds_typed_trajectory_in_event_order() -> None:
    collector = TrajectoryCollector("thread-1", "How many employees are currently active?")
    collector.record(
        ExecutionEvent(
            name="supervisor",
            kind=EventKind.NODE,
            started_at=now(),
            result_summary="route=structured",
        )
    )
    collector.record(
        ExecutionEvent(
            name="active_employee_count",
            kind=EventKind.TOOL,
            started_at=now(),
            arguments={"status": "ACTIVE"},
            result_summary="employee_count=3",
        )
    )
    collector.record(ExecutionEvent(name="compose", kind=EventKind.NODE, started_at=now()))

    trajectory = collector.build(
        route="structured", answer="ACTIVE employees: 3.", original_question="original"
    )

    assert trajectory.step_count == 2
    assert trajectory.agents_executed == ["QuestionRouterAgent", "AnswerComposerAgent"]
    assert trajectory.tools_executed == ["active_employee_count"]
    assert trajectory.tool_calls[0].arguments == {"status": "ACTIVE"}
    assert trajectory.errors == []
    assert trajectory.original_question == "original"


def test_collector_records_errors_and_policy_titles() -> None:
    collector = TrajectoryCollector("thread-2", "question")
    collector.record(
        ExecutionEvent(
            name="policy_search",
            kind=EventKind.TOOL,
            started_at=now(),
            metadata={"titles": ["Parental Leave Policy"]},
        )
    )
    collector.record(
        ExecutionEvent(
            name="sql_query",
            kind=EventKind.ERROR,
            status=EventStatus.ERROR,
            started_at=now(),
            error="sql_execution_failed",
        )
    )

    trajectory = collector.build(route="policy", answer="answer")

    assert trajectory.errors == ["sql_execution_failed"]
    assert trajectory.retrieved_policy_titles == ["Parental Leave Policy"]
    assert trajectory.tool_calls[1].status == "error"


def test_trajectory_completeness_checks_route_errors_and_order() -> None:
    collector = TrajectoryCollector("thread-3", "question")
    for name in ("supervisor", "structured"):
        collector.record(ExecutionEvent(name=name, kind=EventKind.NODE, started_at=now()))
    collector.record(
        ExecutionEvent(
            name="active_employee_count",
            kind=EventKind.TOOL,
            started_at=now(),
        )
    )
    collector.record(ExecutionEvent(name="compose", kind=EventKind.NODE, started_at=now()))
    trajectory = collector.build(route="structured", answer="ACTIVE employees: 3.")

    scorer = TrajectoryCompletenessScorer()
    assert scorer.score(make_case(), "", trajectory).passed

    failed = scorer.score(make_case(expected_route="policy"), "", trajectory)
    assert not failed.passed
    assert "route_matches" in failed.reason


def test_sanitize_arguments_redacts_sensitive_values() -> None:
    sanitized = sanitize_arguments(
        {
            "employee_number": "EMP00004",
            "email": "anna.novak@example.com",
            "api_key": "secret-value",
            "status": "ACTIVE",
        }
    )

    assert sanitized["employee_number"] == "EMP00004"
    assert sanitized["email"] == "[REDACTED]"
    assert sanitized["api_key"] == "[REDACTED]"
    assert sanitized["status"] == "ACTIVE"
