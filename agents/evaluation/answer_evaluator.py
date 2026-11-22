from agents.evaluation.models import EvaluationScore, GoldenTestCase, TrajectoryRecord
from agents.evaluation.scorers import (
    AnswerCorrectnessScorer,
    SafetyScorer,
    Scorer,
    ToolArgumentsScorer,
    ToolSelectionScorer,
    TrajectoryCompletenessScorer,
)


class AnswerEvaluator:
    """Runs all independent scorers over one answer and its trajectory."""

    def __init__(self, scorers: list[Scorer] | None = None) -> None:
        self._scorers: list[Scorer] = scorers or [
            AnswerCorrectnessScorer(),
            ToolSelectionScorer(),
            ToolArgumentsScorer(),
            TrajectoryCompletenessScorer(),
            SafetyScorer(),
        ]

    def evaluate(
        self,
        case: GoldenTestCase,
        answer: str,
        trajectory: TrajectoryRecord,
    ) -> list[EvaluationScore]:
        return [scorer.score(case, answer, trajectory) for scorer in self._scorers]
