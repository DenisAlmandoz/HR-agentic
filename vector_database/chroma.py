import asyncio
from typing import Any, cast

import chromadb
from backend.core.config import ChromaMode, Settings
from chromadb.config import Settings as ChromaSettings

from vector_database.base import ScoredDocument, VectorDocument, VectorStore
from vector_database.embeddings import EmbeddingProvider, embed_documents


class ChromaVectorStore(VectorStore):
    def __init__(self, settings: Settings, embeddings: EmbeddingProvider) -> None:
        self._embeddings = embeddings
        if settings.chroma_mode is ChromaMode.HTTP:
            self._client = chromadb.HttpClient(
                host=settings.chroma_host,
                port=settings.chroma_port,
                settings=ChromaSettings(anonymized_telemetry=False),
            )
        else:
            self._client = chromadb.PersistentClient(
                path=settings.chroma_path, settings=ChromaSettings(anonymized_telemetry=False)
            )
        self._collection_name = settings.chroma_collection
        self._collection = self._client.get_or_create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    async def upsert(self, documents: list[VectorDocument]) -> int:
        if not documents:
            return 0
        vectors = await embed_documents(self._embeddings, documents)
        await asyncio.to_thread(
            self._collection.upsert,
            ids=[document.id for document in documents],
            documents=[document.text for document in documents],
            embeddings=cast(Any, vectors),
            metadatas=[dict(document.metadata) for document in documents],
        )
        return len(documents)

    async def query(
        self, text: str, *, top_k: int = 5, filter_metadata: dict | None = None
    ) -> list[ScoredDocument]:
        vector = (await self._embeddings.embed([text]))[0]
        results: dict = cast(
            dict,
            await asyncio.to_thread(
                self._collection.query,
                query_embeddings=cast(Any, [vector]),
                n_results=top_k,
                where=filter_metadata,
            ),
        )
        ids = (results.get("ids") or [[]])[0]
        texts = (results.get("documents") or [[]])[0]
        metadatas = (results.get("metadatas") or [[]])[0]
        distances = (results.get("distances") or [[]])[0]
        return [
            ScoredDocument(
                id=document_id,
                text=document_text,
                metadata=dict(metadata or {}),
                score=1.0 - float(distance),
            )
            for document_id, document_text, metadata, distance in zip(
                ids, texts, metadatas, distances, strict=True
            )
        ]

    def delete(self, document_ids: list[str]) -> None:
        if document_ids:
            self._collection.delete(ids=document_ids)

    def reset(self) -> None:
        self._client.delete_collection(name=self._collection_name)
        self._collection = self._client.get_or_create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine"},
        )
