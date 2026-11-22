from pathlib import Path

from pydantic import ValidationError

from agents.evaluation.models import GoldenDataset, GoldenTestCase
from agents.models import OperationName
from agents.router import ROUTES

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET_PATH = PROJECT_ROOT / "evals" / "datasets" / "hr_golden_dataset.json"
DEFAULT_RESULTS_DIR = PROJECT_ROOT / "evals" / "results"

COLLECTOR_TOOLS = {"certification_counts", "policy_search", "report"}
REGISTERED_TOOL_NAMES = {operation.value for operation in OperationName} | COLLECTOR_TOOLS
KNOWN_AGENT_NAMES = {
    "AnswerComposer",
    "CertificationCountsAgent",
    "ConversationContextResolver",
    "PolicyAgent",
    "QuestionRouter",
    "ReportService",
    "StructuredQueryAgent",
}


class DatasetLoader:
    """Loads and validates the JSON golden dataset against real runtime identifiers."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or DEFAULT_DATASET_PATH

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> GoldenDataset:
        if not self._path.exists():
            msg = f"Golden dataset not found: {self._path}"
            raise FileNotFoundError(msg)
        try:
            payload = self._path.read_text(encoding="utf-8")
            dataset = GoldenDataset.model_validate_json(payload)
        except ValidationError as exc:
            msg = f"Invalid golden dataset {self._path}: {exc}"
            raise ValueError(msg) from exc
        self.validate(dataset)
        return dataset

    @staticmethod
    def validate(dataset: GoldenDataset) -> None:
        seen: set[str] = set()
        for case in dataset.test_cases:
            if case.id in seen:
                msg = f"Duplicate golden case id: {case.id}"
                raise ValueError(msg)
            seen.add(case.id)
            if case.expected_route is not None and case.expected_route not in ROUTES:
                msg = f"{case.id}: unknown route {case.expected_route!r}"
                raise ValueError(msg)
            DatasetLoader._validate_tools(case)
            DatasetLoader._validate_agents(case)

    @staticmethod
    def _validate_tools(case: GoldenTestCase) -> None:
        tools = case.structural_expected_tools | set(case.forbidden_tools)
        unknown = tools - REGISTERED_TOOL_NAMES
        if unknown:
            msg = f"{case.id}: unknown tool(s) {sorted(unknown)}"
            raise ValueError(msg)
        argument_tools = set(case.expected_tool_arguments) - set(case.expected_tools)
        if argument_tools:
            msg = (
                f"{case.id}: argument expectations for undeclared tool(s) {sorted(argument_tools)}"
            )
            raise ValueError(msg)

    @staticmethod
    def _validate_agents(case: GoldenTestCase) -> None:
        agents = set(case.expected_agents) | set(case.expected_agent_sequence)
        unknown = agents - KNOWN_AGENT_NAMES
        if unknown:
            msg = f"{case.id}: unknown agent(s) {sorted(unknown)}"
            raise ValueError(msg)

    @staticmethod
    def filter_cases(
        dataset: GoldenDataset,
        *,
        case_id: str | None = None,
        category: str | None = None,
        tag: str | None = None,
    ) -> list[GoldenTestCase]:
        cases = list(dataset.test_cases)
        if case_id is not None:
            cases = [case for case in cases if case.id == case_id]
            if not cases:
                msg = f"Unknown golden case id: {case_id}"
                raise ValueError(msg)
        if category is not None:
            cases = [case for case in cases if case.category.value == category]
        if tag is not None:
            cases = [case for case in cases if tag in case.tags]
        return cases
