from pathlib import Path

from pydantic import ValidationError

from agents.evaluation.models import EvaluationReport


class JsonReporter:
    """Writes and reads evaluation reports using plain JSON files."""

    def write(self, report: EvaluationReport, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            report.model_dump_json(indent=2, exclude_none=False),
            encoding="utf-8",
        )
        return path

    def read(self, path: Path) -> EvaluationReport:
        if not path.exists():
            msg = f"Evaluation report not found: {path}"
            raise FileNotFoundError(msg)
        try:
            return EvaluationReport.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            msg = f"Invalid evaluation report {path}: {exc}"
            raise ValueError(msg) from exc
