from typing import Any, cast

from backend.core.config import Settings
from backend.core.errors import ConfigurationError
from openai import AsyncOpenAI

from agents.llm.base import LLMProvider, LLMResponse
from agents.observability import track


class OpenAICompatibleProvider(LLMProvider):
    def __init__(self, settings: Settings) -> None:
        if not settings.llm_api_key:
            raise ConfigurationError("HR_LLM_API_KEY is required for the selected provider")
        self._client = AsyncOpenAI(
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            timeout=settings.llm_timeout_seconds,
            max_retries=2,
        )
        self._model = settings.llm_model
        self._max_tokens = settings.llm_max_tokens

    @property
    def available(self) -> bool:
        return True

    @track(name="llm.generate", type="llm", tags=["llm"], create_duplicate_root_span=False)
    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        response = await self._client.chat.completions.create(
            model=self._model,
            messages=[cast(Any, message) for message in messages],
            temperature=temperature,
            max_tokens=max_tokens or self._max_tokens,
        )
        content = response.choices[0].message.content or ""
        return LLMResponse(text=content, model=response.model)

    async def close(self) -> None:
        await self._client.close()
