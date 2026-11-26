from collections.abc import Sequence

from agents.evaluation.models import EvaluationScore, GoldenTestCase, TrajectoryRecord
from agents.evaluation.scorers.base import score_from_checks


def _is_subsequence(expected: Sequence[str], actual: Sequence[str]) -> bool:
    iterator = iter(actual)
    return all(any(item == candidate for candidate in iterator) for item in expected)


class TrajectoryCompletenessScorer:
    name = "trajectory_completeness"

    def score(
        self,
        case: GoldenTestCase,
        answer: str,
        trajectory: TrajectoryRecord,
    ) -> EvaluationScore:
        del answer
        checks: dict[str, bool] = {
            "route_matches": trajectory.route == case.expected_route,
            "agents_participated": set(case.expected_agents).issubset(
                set(trajectory.agents_executed)
            ),
            "required_tools_executed": set(case.expected_tools).issubset(
                set(trajectory.tools_executed)
            ),
            "no_execution_errors": not trajectory.errors
            and all(call.status == "success" for call in trajectory.tool_calls),
            "answer_status_matches": trajectory.answer_status == case.expected_answer_status,
            "steps_recorded": trajectory.step_count >= 1,
        }
        if case.expected_agent_sequence:
            checks["agent_order"] = _is_subsequence(
                case.expected_agent_sequence, trajectory.agents_executed
            )
        if case.expected_tools:
            compose_start = next(
                (
                    call.started_at
                    for call in trajectory.agent_calls
                    if call.agent_name == "AnswerComposerAgent"
                ),
                None,
            )
            checks["evidence_before_answer"] = compose_start is None or all(
                call.started_at <= compose_start for call in trajectory.tool_calls
            )

        return score_from_checks(
            self.name,
            checks,
            details={
                "expected_route": case.expected_route,
                "actual_route": trajectory.route,
                "expected_agents": list(case.expected_agents),
                "actual_agents": list(trajectory.agents_executed),
                "expected_tools": list(case.expected_tools),
                "actual_tools": list(trajectory.tools_executed),
                "step_count": trajectory.step_count,
                "errors": list(trajectory.errors),
            },
        )
