from backend.core.config import Settings
from backend.core.errors import ConfigurationError

from vector_database.base import VectorStore
from vector_database.chroma import ChromaVectorStore
from vector_database.embeddings import EmbeddingProvider
from vector_database.memory import InMemoryVectorStore


def build_vector_store(settings: Settings, embeddings: EmbeddingProvider) -> VectorStore:
    if settings.chroma_mode in {"local", "http"}:
        return ChromaVectorStore(settings, embeddings)
    if settings.chroma_mode == "memory":
        return InMemoryVectorStore(embeddings)
    msg = f"Unsupported Chroma mode: {settings.chroma_mode}"
    raise ConfigurationError(msg)
