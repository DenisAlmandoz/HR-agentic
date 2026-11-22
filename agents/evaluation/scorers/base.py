from typing import Protocol

from agents.evaluation.models import EvaluationScore, GoldenTestCase, TrajectoryRecord


class Scorer(Protocol):
    """Reusable metric interface implemented by every scorer."""

    name: str

    def score(
        self,
        case: GoldenTestCase,
        answer: str,
        trajectory: TrajectoryRecord,
    ) -> EvaluationScore: ...


def score_from_checks(
    metric_name: str,
    checks: dict[str, bool],
    *,
    details: dict[str, object] | None = None,
) -> EvaluationScore:
    total = len(checks)
    passed_count = sum(1 for value in checks.values() if value)
    score = passed_count / total if total else 1.0
    failed = [name for name, value in checks.items() if not value]
    reason = "all checks passed" if not failed else "failed checks: " + ", ".join(sorted(failed))
    payload = dict(details or {})
    payload["checks"] = {key: value for key, value in checks.items()}
    return EvaluationScore(
        metric_name=metric_name,
        score=round(score, 4),
        passed=not failed,
        reason=reason,
        details=payload,
    )
