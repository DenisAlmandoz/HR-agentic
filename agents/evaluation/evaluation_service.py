from datetime import UTC, datetime

from agents.evaluation.answer_evaluator import AnswerEvaluator
from agents.evaluation.models import (
    EvaluationResult,
    EvaluationScore,
    ExecutionOutcome,
    GoldenTestCase,
)


class EvaluationService:
    """Applies golden-case thresholds to scorer output."""

    def __init__(self, evaluator: AnswerEvaluator | None = None) -> None:
        self._evaluator = evaluator or AnswerEvaluator()

    def evaluate(self, case: GoldenTestCase, outcome: ExecutionOutcome) -> EvaluationResult:
        raw_scores = self._evaluator.evaluate(case, outcome.answer, outcome.trajectory)
        thresholds = case.evaluation_criteria.model_dump()
        scores: list[EvaluationScore] = []
        failures: list[str] = []

        for score in raw_scores:
            threshold = float(thresholds.get(score.metric_name, 1.0))
            effective_pass = score.passed and score.score >= threshold
            if not effective_pass:
                failures.append(
                    f"{score.metric_name}: {score.reason} (score={score.score:.2f}, "
                    f"required={threshold:.2f})"
                )
            scores.append(
                score.model_copy(
                    update={
                        "passed": effective_pass,
                        "reason": score.reason
                        if effective_pass
                        else f"{score.reason}; required >= {threshold:.2f}",
                    }
                )
            )

        return EvaluationResult(
            test_case_id=case.id,
            input=case.input,
            expected_answer=case.expected_answer,
            actual_answer=outcome.answer,
            trajectory=outcome.trajectory,
            scores=scores,
            passed=not failures,
            execution_time_ms=outcome.execution_time_ms,
            timestamp=datetime.now(UTC).isoformat(),
            failures=failures,
            mandatory=case.mandatory,
        )
