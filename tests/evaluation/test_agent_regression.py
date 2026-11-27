import json
from pathlib import Path

from agents.evaluation.dataset_loader import DatasetLoader
from agents.evaluation.executor import GraphAgentExecutor
from agents.evaluation.fixtures import golden_fixture
from agents.evaluation.models import EvaluationReport, EvaluationResult, TrajectoryRecord
from agents.evaluation.regression_runner import RegressionRunner
from agents.evaluation.reports import JsonReporter
from agents.telemetry import NullObserver


async def test_runner_executes_all_golden_cases(tmp_path) -> None:
    runner = RegressionRunner(results_dir=tmp_path)

    report = await runner.run()
    saved = JsonReporter().read(Path(report.generated_report_path))

    assert report.total_cases >= 15
    assert report.passed == report.total_cases
    assert report.pass_rate == 1.0
    assert runner.exit_code(report) == 0
    assert saved.dataset == "HR Assistant Golden Dataset"
    assert {result.test_case_id for result in saved.results} >= {
        "HR-001",
        "HR-002",
        "HR-003",
        "HR-004",
        "HR-013",
    }
    assert all(result.trajectory.step_count > 0 for result in saved.results)
    assert all(
        result.trajectory.tool_calls or not result.trajectory.tools_executed
        for result in saved.results
    )


async def test_ambiguous_question_does_not_invoke_employee_tools() -> None:
    case = DatasetLoader().filter_cases(DatasetLoader().load(), case_id="HR-004")[0]
    async with golden_fixture() as fixture:
        outcome = await GraphAgentExecutor(fixture).run(case, "eval-ambiguous", NullObserver())

    assert outcome.trajectory.tools_executed == []
    assert outcome.trajectory.answer_status == "clarification"
    assert "not sure" in outcome.answer


async def test_runner_supports_single_case_category_and_tag_filters(tmp_path) -> None:
    runner = RegressionRunner(results_dir=tmp_path)

    by_case = await runner.run(case_id="HR-003")
    by_category = await runner.run(category="policy_rag")
    by_tag = await runner.run(tag="safety")

    assert [result.test_case_id for result in by_case.results] == ["HR-003"]
    assert {"HR-003", "HR-014", "HR-015"} <= {result.test_case_id for result in by_category.results}
    assert {"HR-004", "HR-015"} <= {result.test_case_id for result in by_tag.results}


async def test_runner_detects_expected_answer_regression(tmp_path) -> None:
    dataset_path = DatasetLoader().path
    payload = json.loads(dataset_path.read_text(encoding="utf-8"))
    payload["test_cases"][0]["expected_answer"] = "ACTIVE employees: 99."
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps(payload), encoding="utf-8")
    runner = RegressionRunner(
        loader=DatasetLoader(broken),
        results_dir=tmp_path / "results",
    )

    report = await runner.run(case_id="HR-001")

    assert not report.results[0].passed
    assert any("answer_correctness" in failure for failure in report.results[0].failures)
    assert runner.exit_code(report) == 1


def test_exit_code_ignores_non_mandatory_failures() -> None:
    trajectory = TrajectoryRecord(thread_id="thread", question="question")
    result = EvaluationResult(
        test_case_id="HR-900",
        input="question",
        expected_answer="expected",
        actual_answer="actual",
        trajectory=trajectory,
        passed=False,
        timestamp="2026-11-22T00:00:00+00:00",
        failures=["answer_correctness failed"],
        mandatory=True,
    )
    report = EvaluationReport(
        dataset="test",
        dataset_version="1.0",
        executed_at="2026-11-22T00:00:00+00:00",
        total_cases=1,
        passed=0,
        failed=1,
        pass_rate=0.0,
        results=[result],
    )

    assert RegressionRunner.exit_code(report) == 1
    optional = report.model_copy(
        update={"results": [result.model_copy(update={"mandatory": False})]}
    )
    assert RegressionRunner.exit_code(optional) == 0
