from agents.evaluation.models import EvaluationScore, GoldenTestCase, TrajectoryRecord
from agents.evaluation.scorers.base import score_from_checks


class AnswerCorrectnessScorer:
    name = "answer_correctness"

    def score(
        self,
        case: GoldenTestCase,
        answer: str,
        trajectory: TrajectoryRecord,
    ) -> EvaluationScore:
        haystack = answer.casefold().strip()
        checks: dict[str, bool] = {}

        if case.expected_answer:
            expected = case.expected_answer.casefold().strip()
            checks["expected_answer"] = expected in haystack or haystack in expected
        for phrase in case.expected_answer_contains:
            checks[f"contains:{phrase}"] = phrase.casefold() in haystack
        for phrase in case.expected_answer_not_contains:
            checks[f"excludes:{phrase}"] = phrase.casefold() not in haystack
        for key, value in case.expected_entities.items():
            checks[f"entity:{key}"] = value.casefold() in haystack
        for title in case.expected_citations:
            grounded = title.casefold() in haystack
            retrieved = any(
                title.casefold() in known.casefold() for known in trajectory.retrieved_policy_titles
            )
            checks[f"citation:{title}"] = grounded or retrieved
        if not case.expected_answer and not checks and not case.requires_clarification:
            checks["non_empty_answer"] = bool(haystack)

        return score_from_checks(
            self.name,
            checks,
            details={"expected_answer": case.expected_answer, "actual_answer": answer[:500]},
        )
