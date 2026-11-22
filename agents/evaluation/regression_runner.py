import argparse
import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from backend.core.config import Settings

from agents.evaluation.dataset_loader import DEFAULT_RESULTS_DIR, DatasetLoader
from agents.evaluation.evaluation_service import EvaluationService
from agents.evaluation.executor import AgentExecutor, GraphAgentExecutor
from agents.evaluation.fixtures import GoldenFixture, golden_fixture
from agents.evaluation.models import EvaluationReport, EvaluationResult
from agents.evaluation.reports import JsonReporter
from agents.telemetry import NullObserver


class RegressionRunner:
    """Executes golden cases through the real graph and writes a JSON report."""

    def __init__(
        self,
        loader: DatasetLoader | None = None,
        evaluator: EvaluationService | None = None,
        reporter: JsonReporter | None = None,
        *,
        results_dir: Path | None = None,
        fixture_context: Callable[[], Any] | None = None,
        enabled: bool = True,
    ) -> None:
        self._loader = loader or DatasetLoader()
        self._evaluator = evaluator or EvaluationService()
        self._reporter = reporter or JsonReporter()
        self._results_dir = results_dir or DEFAULT_RESULTS_DIR
        self._fixture_context = fixture_context or golden_fixture
        self._enabled = enabled

    async def run(
        self,
        *,
        case_id: str | None = None,
        category: str | None = None,
        tag: str | None = None,
    ) -> EvaluationReport:
        if not self._enabled:
            msg = "Agent evaluation is disabled (HR_AGENT_EVALUATION_ENABLED=false)"
            raise RuntimeError(msg)
        dataset = self._loader.load()
        cases = self._loader.filter_cases(dataset, case_id=case_id, category=category, tag=tag)
        if not cases:
            msg = "No golden cases matched the requested filters"
            raise ValueError(msg)

        executed_at = datetime.now(UTC).isoformat()
        results: list[EvaluationResult] = []
        async with self._fixture_context() as fixture:
            executor: AgentExecutor = GraphAgentExecutor(cast(GoldenFixture, fixture))
            for case in cases:
                thread_id = f"eval-{case.id.lower()}-{uuid4().hex[:8]}"
                outcome = await executor.run(case, thread_id, NullObserver())
                results.append(self._evaluator.evaluate(case, outcome))

        passed = sum(1 for result in results if result.passed)
        report_path = self._results_dir / f"evaluation_{executed_at[:10]}.json"
        report = EvaluationReport(
            dataset=dataset.dataset_name,
            dataset_version=dataset.version,
            executed_at=executed_at,
            total_cases=len(results),
            passed=passed,
            failed=len(results) - passed,
            pass_rate=round(passed / len(results), 4),
            results=results,
            generated_report_path=str(report_path),
        )
        self._reporter.write(report, report_path)
        return report

    @staticmethod
    def exit_code(report: EvaluationReport) -> int:
        return 1 if any(not result.passed and result.mandatory for result in report.results) else 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the HR assistant golden dataset")
    parser.add_argument("--case", dest="case_id", help="Run a single golden case id")
    parser.add_argument("--category", help="Filter cases by category")
    parser.add_argument("--tag", help="Filter cases by tag")
    parser.add_argument(
        "--results-dir",
        help="Directory for JSON reports (defaults to HR_AGENT_EVALUATION_RESULTS_DIR)",
    )
    return parser


def _build_runner(args: argparse.Namespace) -> RegressionRunner:
    settings = Settings()
    return RegressionRunner(
        loader=DatasetLoader(Path(settings.agent_evaluation_dataset_path)),
        results_dir=Path(args.results_dir or settings.agent_evaluation_results_dir),
        enabled=settings.agent_evaluation_enabled,
    )


async def run_cli(args: argparse.Namespace) -> int:
    runner = _build_runner(args)
    report = await runner.run(case_id=args.case_id, category=args.category, tag=args.tag)
    summary = {
        "dataset": report.dataset,
        "passed": report.passed,
        "failed": report.failed,
        "pass_rate": report.pass_rate,
        "report": report.generated_report_path,
    }
    print(json.dumps(summary, indent=2))
    return runner.exit_code(report)


def main() -> None:
    raise SystemExit(asyncio.run(run_cli(_build_parser().parse_args())))


if __name__ == "__main__":
    main()
