import re

from pydantic import BaseModel, ConfigDict, Field


class VectorDocument(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    text: str
    metadata: dict[str, str | int | float] = Field(default_factory=dict)


class ScoredDocument(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    text: str
    metadata: dict[str, str | int | float]
    score: float


class VectorStore:
    async def upsert(self, documents: list[VectorDocument]) -> int:
        raise NotImplementedError

    async def query(
        self, text: str, *, top_k: int = 5, filter_metadata: dict | None = None
    ) -> list[ScoredDocument]:
        raise NotImplementedError

    def delete(self, document_ids: list[str]) -> None:
        raise NotImplementedError

    def reset(self) -> None:
        raise NotImplementedError


_TOKEN_RE = re.compile(r"[a-z0-9]+")
_IGNORED_TERMS = frozenset(
    {
        "about",
        "and",
        "are",
        "could",
        "day",
        "days",
        "does",
        "for",
        "from",
        "get",
        "have",
        "how",
        "hr",
        "into",
        "many",
        "much",
        "of",
        "our",
        "policy",
        "policies",
        "procedure",
        "procedures",
        "question",
        "rule",
        "rules",
        "tell",
        "that",
        "the",
        "their",
        "this",
        "to",
        "what",
        "when",
        "where",
        "which",
        "who",
        "with",
        "would",
        "you",
        "your",
    }
)


def _terms(text: str) -> set[str]:
    terms: set[str] = set()
    for token in _TOKEN_RE.findall(text.lower()):
        if len(token) < 3 or token in _IGNORED_TERMS:
            continue
        if len(token) > 3 and token.endswith("s"):
            token = token[:-1]
        terms.add(token)
    return terms


def relevant_policy_documents(query: str, documents: list[ScoredDocument]) -> list[ScoredDocument]:
    scored = [doc for doc in documents if doc.metadata.get("policy_id") and doc.score > 0]
    if not scored:
        return []
    query_terms = _terms(query)
    if not query_terms:
        return []
    best_score = max(doc.score for doc in scored)
    threshold = max(0.05, best_score * 0.25)
    candidates = [doc for doc in scored if doc.score >= threshold]
    # Prefer documents that share specific query terms; this avoids pulling in
    # sibling policies that only overlap on generic words like "leave".
    matched = [
        doc
        for doc in candidates
        if query_terms & _terms(f"{doc.metadata.get('title', '')} {doc.text}")
    ]
    if not matched:
        return []
    # If query contains terms that appear in only some matched titles, keep those.
    title_terms = [_terms(str(doc.metadata.get("title", ""))) for doc in matched]
    specific_terms = {term for term in query_terms if sum(term in terms for terms in title_terms) == 1}
    if specific_terms:
        narrowed = [
            doc
            for doc, terms in zip(matched, title_terms, strict=True)
            if specific_terms & terms
        ]
        if narrowed:
            return narrowed
    return matched
