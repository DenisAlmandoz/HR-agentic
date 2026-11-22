from backend.core.config import Settings
from backend.core.errors import ConfigurationError

from agents.llm.base import LLMProvider
from agents.llm.openai_compatible import OpenAICompatibleProvider


def build_llm(settings: Settings) -> LLMProvider:
    if settings.llm_provider in {"grok", "openai", "openai_compatible"}:
        if not settings.llm_api_key:
            return LLMProvider()
        return OpenAICompatibleProvider(settings)
    msg = f"Unsupported LLM provider: {settings.llm_provider}"
    raise ConfigurationError(msg)
