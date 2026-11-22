import json
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict
from pypdf import PdfReader

from vector_database.schemas.policy import IngestRequest


class PolicyDocument(BaseModel):
    model_config = ConfigDict(frozen=True)

    path: Path
    title: str
    category: str
    version: str
    effective_date: date

    @property
    def source_uri(self) -> str:
        return f"file://docs/policies/{self.path.name}"

    def to_ingest_request(self) -> IngestRequest:
        reader = PdfReader(str(self.path))
        text = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
        if not text:
            msg = f"No extractable text in {self.path}"
            raise ValueError(msg)
        return IngestRequest(
            title=self.title,
            category=self.category,
            content=text,
            version=self.version,
            effective_date=self.effective_date,
            source_uri=self.source_uri,
        )


def load_policy_documents(directory: str | Path) -> list[PolicyDocument]:
    root = Path(directory)
    entries = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    documents: list[PolicyDocument] = []
    for entry in entries:
        path = root / entry["file"]
        if not path.is_file():
            msg = f"Policy document not found: {path}"
            raise FileNotFoundError(msg)
        documents.append(
            PolicyDocument(
                path=path,
                title=entry["title"],
                category=entry["category"],
                version=entry["version"],
                effective_date=date.fromisoformat(entry["effective_date"]),
            )
        )
    return documents
