from pathlib import Path

from vector_database.ingestion.documents import load_policy_documents

DOCS_DIR = Path(__file__).resolve().parents[1] / "docs" / "policies"


def test_load_policy_documents() -> None:
    documents = load_policy_documents(DOCS_DIR)

    assert len(documents) == 5
    assert {document.title for document in documents} == {
        "Annual Leave Policy",
        "Parental Leave Policy",
        "Employee Onboarding Policy",
        "Certification Renewal Policy",
        "Expense and Travel Policy",
    }


def test_extracts_text_and_metadata_from_pdf() -> None:
    document = next(
        item for item in load_policy_documents(DOCS_DIR) if item.title == "Annual Leave Policy"
    )

    request = document.to_ingest_request()

    assert "2.08 days per month" in request.content
    assert request.category == "leave"
    assert request.version == "1.0"
    assert request.source_uri == "file://docs/policies/annual-leave-policy.pdf"
