from typing import Any

from agents.evaluation.models import EvaluationScore, GoldenTestCase, TrajectoryRecord
from agents.evaluation.scorers.base import score_from_checks


def _values_match(expected: Any, actual: Any) -> bool:
    if isinstance(expected, str) and isinstance(actual, str):
        return expected.casefold() == actual.casefold()
    if isinstance(expected, dict) and isinstance(actual, dict):
        return all(
            key in actual and _values_match(value, actual[key]) for key, value in expected.items()
        )
    if isinstance(expected, list) and isinstance(actual, list):
        return all(any(_values_match(item, value) for value in actual) for item in expected)
    return expected == actual


class ToolArgumentsScorer:
    name = "tool_arguments"

    def score(
        self,
        case: GoldenTestCase,
        answer: str,
        trajectory: TrajectoryRecord,
    ) -> EvaluationScore:
        del answer
        checks: dict[str, bool] = {}
        actual_details: dict[str, list[dict[str, Any]]] = {}

        for tool_name, expected_arguments in case.expected_tool_arguments.items():
            calls = [call for call in trajectory.tool_calls if call.tool_name == tool_name]
            actual_details[tool_name] = [call.arguments for call in calls]
            checks[f"{tool_name}:called"] = bool(calls)
            checks[f"{tool_name}:arguments"] = any(
                _values_match(expected_arguments, call.arguments) for call in calls
            )

        if not checks:
            checks["no_argument_expectations"] = True

        return score_from_checks(
            self.name,
            checks,
            details={
                "expected": dict(case.expected_tool_arguments),
                "actual": actual_details,
            },
        )
