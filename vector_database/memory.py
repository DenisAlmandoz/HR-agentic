import math

from vector_database.base import ScoredDocument, VectorDocument, VectorStore
from vector_database.embeddings import EmbeddingProvider, embed_documents


class InMemoryVectorStore(VectorStore):
    def __init__(self, embeddings: EmbeddingProvider) -> None:
        self._embeddings = embeddings
        self._documents: dict[str, VectorDocument] = {}
        self._vectors: dict[str, list[float]] = {}

    async def upsert(self, documents: list[VectorDocument]) -> int:
        vectors = await embed_documents(self._embeddings, documents)
        for document, vector in zip(documents, vectors, strict=True):
            self._documents[document.id] = document
            self._vectors[document.id] = vector
        return len(documents)

    async def query(
        self, text: str, *, top_k: int = 5, filter_metadata: dict | None = None
    ) -> list[ScoredDocument]:
        query_vector = (await self._embeddings.embed([text]))[0]
        results: list[ScoredDocument] = []
        for document_id, document in self._documents.items():
            if filter_metadata and any(
                document.metadata.get(key) != value for key, value in filter_metadata.items()
            ):
                continue
            vector = self._vectors[document_id]
            dot = sum(a * b for a, b in zip(query_vector, vector, strict=True))
            norm = math.sqrt(sum(a * a for a in vector)) or 1.0
            results.append(
                ScoredDocument(
                    id=document_id,
                    text=document.text,
                    metadata=dict(document.metadata),
                    score=dot / norm,
                )
            )
        results.sort(key=lambda item: -item.score)
        return results[:top_k]

    def delete(self, document_ids: list[str]) -> None:
        for document_id in document_ids:
            self._documents.pop(document_id, None)
            self._vectors.pop(document_id, None)

    def reset(self) -> None:
        self._documents.clear()
        self._vectors.clear()
