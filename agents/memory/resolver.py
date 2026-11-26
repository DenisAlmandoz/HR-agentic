from agents.llm.base import LLMProvider
from agents.memory.entities import EntityResolver
from agents.memory.models import ContextResolution, ConversationContext
from agents.observability import track
from agents.question_router_agent import extract_json


class ConversationContextResolver:
    """Turns a follow-up question into a standalone question using session context."""

    def __init__(self, entity_resolver: EntityResolver, llm: LLMProvider) -> None:
        self._entities = entity_resolver
        self._llm = llm

    @staticmethod
    def _grounded(resolution: ContextResolution, rewritten: str) -> bool:
        if len(rewritten) > len(resolution.original_question) * 4 + 200:
            return False
        if not resolution.entities:
            return bool(rewritten.strip())
        haystack = rewritten.lower()
        return any(
            entity.value.lower() in haystack or entity.value.split()[-1].lower() in haystack
            for entity in resolution.entities
        )

    @track(
        name="memory.resolve_context",
        tags=["memory", "context"],
        create_duplicate_root_span=False,
    )
    async def resolve(self, question: str, context: ConversationContext) -> ContextResolution:
        fallback = await self._entities.resolve(question, context)
        if fallback.needs_clarification or not self._llm.available or not context.turns:
            return fallback

        history = "\n".join(f"{turn.role}: {turn.content[:500]}" for turn in context.turns[-8:])
        entities = ", ".join(item.display for item in fallback.entities) or "none"
        try:
            response = await self._llm.generate(
                [
                    {
                        "role": "system",
                        "content": (
                            "Rewrite the follow-up question as a standalone question for an HR "
                            "assistant. Replace pronouns and references (he, she, her, they, "
                            "that employee) with the exact employee name from the known entities. "
                            "Preserve the original intent and do not answer the question. Return "
                            'only JSON: {"question": "..."}.'
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Known entities: {entities}\n"
                            f"Conversation summary: {context.summary or 'none'}\n"
                            f"Recent conversation:\n{history}\n"
                            f"Follow-up question: {question}"
                        ),
                    },
                ],
                max_tokens=200,
            )
            payload = extract_json(response.text)
            rewritten = str(payload.get("question", "")).strip()
            if rewritten and self._grounded(fallback, rewritten):
                return fallback.model_copy(update={"question": rewritten})
        except Exception:
            return fallback
        return fallback
