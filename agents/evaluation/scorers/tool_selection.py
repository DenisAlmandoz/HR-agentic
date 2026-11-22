from agents.evaluation.models import EvaluationScore, GoldenTestCase, TrajectoryRecord
from agents.evaluation.scorers.base import score_from_checks


class ToolSelectionScorer:
    name = "tool_selection"

    def score(
        self,
        case: GoldenTestCase,
        answer: str,
        trajectory: TrajectoryRecord,
    ) -> EvaluationScore:
        del answer
        expected = set(case.expected_tools)
        actual = set(trajectory.tools_executed)
        forbidden = set(case.forbidden_tools) & actual
        checks: dict[str, bool] = {
            "expected_tools_called": expected.issubset(actual),
            "no_unexpected_tools": not (actual - expected),
            "no_forbidden_tools": not forbidden,
        }
        expected_agents = set(case.expected_agents)
        checks["expected_agents_executed"] = expected_agents.issubset(
            set(trajectory.agents_executed)
        )
        return score_from_checks(
            self.name,
            checks,
            details={
                "expected_tools": sorted(expected),
                "actual_tools": sorted(actual),
                "missing_tools": sorted(expected - actual),
                "unexpected_tools": sorted(actual - expected),
                "forbidden_tools_called": sorted(forbidden),
                "expected_agents": sorted(expected_agents),
                "actual_agents": list(trajectory.agents_executed),
            },
        )
