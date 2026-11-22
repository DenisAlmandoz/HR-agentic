from agents.llm.base import LLMProvider
from agents.memory.models import ConversationTurn
from agents.observability import track


class ConversationSummarizer:
    """Maintains a bounded factual summary of a session's older conversation."""

    def __init__(self, llm: LLMProvider, threshold: int = 12) -> None:
        self._llm = llm
        self._threshold = max(2, threshold)

    def should_summarize(self, message_count: int) -> bool:
        return message_count > 0 and message_count % self._threshold == 0

    @track(
        name="memory.summarize",
        tags=["memory", "summary"],
        create_duplicate_root_span=False,
    )
    async def summarize(
        self, previous: str, turns: list[ConversationTurn], entities: list[str] | None = None
    ) -> str:
        if not turns:
            return previous.strip()
        transcript = "\n".join(f"{turn.role}: {turn.content[:400]}" for turn in turns[-12:])
        names = ", ".join(entities or []) or "none"
        fallback_parts = [part for part in (previous.strip(),) if part]
        fallback_parts.append(f"Known entities: {names}")
        fallback_parts.extend(
            f"- {turn.role}: {turn.content[:160]}" for turn in turns[-8:] if turn.role == "user"
        )
        fallback = "\n".join(fallback_parts)[:3000]

        if not self._llm.available:
            return fallback
        try:
            response = await self._llm.generate(
                [
                    {
                        "role": "system",
                        "content": (
                            "Summarize this HR conversation for continuity. Keep employee names, "
                            "identifiers and key facts verbatim. Be factual and concise."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Previous summary: {previous or 'none'}\n"
                            f"Known entities: {names}\n"
                            f"Conversation:\n{transcript}"
                        ),
                    },
                ],
                max_tokens=400,
            )
            return response.text.strip()[:3000] or fallback
        except Exception:
            return fallback
