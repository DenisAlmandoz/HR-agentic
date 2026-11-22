from backend.core.config import Settings
from backend.core.errors import ConfigurationError

from vector_database.base import VectorDocument


class EmbeddingProvider:
    @property
    def dimensions(self) -> int:
        raise NotImplementedError

    async def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError


class DeterministicEmbeddings(EmbeddingProvider):
    def __init__(self, dimensions: int = 384) -> None:
        self._dimensions = dimensions

    @property
    def dimensions(self) -> int:
        return self._dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        import hashlib
        import math

        vector = [0.0] * self._dimensions
        for token in text.lower().split():
            digest = hashlib.sha256(token.encode()).digest()
            index = int.from_bytes(digest[:4], "big") % self._dimensions
            sign = 1.0 if digest[4] % 2 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]


class OpenAIEmbeddings(EmbeddingProvider):
    def __init__(self, settings: Settings) -> None:
        from openai import AsyncOpenAI

        if not settings.llm_api_key:
            msg = "HR_LLM_API_KEY is required for OpenAI-compatible embeddings"
            raise ConfigurationError(msg)
        self._client = AsyncOpenAI(
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            timeout=settings.llm_timeout_seconds,
        )
        self._model = settings.embedding_model
        self._dimensions = settings.embedding_dimensions

    @property
    def dimensions(self) -> int:
        return self._dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        response = await self._client.embeddings.create(
            model=self._model, input=texts, dimensions=self._dimensions
        )
        return [list(item.embedding) for item in response.data]


def build_embeddings(settings: Settings) -> EmbeddingProvider:
    if settings.embedding_provider == "local":
        return DeterministicEmbeddings(settings.embedding_dimensions)
    if settings.embedding_provider == "openai":
        if not settings.llm_api_key:
            return DeterministicEmbeddings(settings.embedding_dimensions)
        return OpenAIEmbeddings(settings)
    msg = f"Unsupported embedding provider: {settings.embedding_provider}"
    raise ConfigurationError(msg)


async def embed_documents(
    provider: EmbeddingProvider, documents: list[VectorDocument]
) -> list[list[float]]:
    return await provider.embed([document.text for document in documents])
