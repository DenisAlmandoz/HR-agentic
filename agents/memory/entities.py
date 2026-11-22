import re
from collections.abc import Awaitable, Callable, Sequence
from typing import Protocol

from agents.memory.models import (
    ContextResolution,
    ConversationContext,
    ConversationTurn,
    EntityReference,
)


class NamedPerson(Protocol):
    @property
    def first_name(self) -> object: ...

    @property
    def last_name(self) -> object: ...


NameLookup = Callable[[str], Awaitable[Sequence[NamedPerson]]]

EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
EMPLOYEE_NUMBER_RE = re.compile(r"\bEMP\d{4,8}\b", re.IGNORECASE)
CAPITALIZED_NAME_RE = re.compile(r"\b([A-Z][a-z]+(?:[ '-][A-Z][a-z]+)+)\b")
REFERENCE_RE = re.compile(
    r"\b(?:she|her|hers|he|him|his|they|them|their|this person|that person|the person)\b"
    r"|\bthe employee\b(?!\s+(?:[a-z]+\s+){0,4}(?:policy|policies|handbook|manual|guide)\b)",
    re.IGNORECASE,
)


def _turns(context: ConversationContext) -> list[ConversationTurn]:
    return list(context.turns)


def _dedupe(entities: list[EntityReference]) -> list[EntityReference]:
    seen: set[tuple[str, str]] = set()
    result: list[EntityReference] = []
    for entity in entities:
        key = (entity.kind, entity.value.lower())
        if key in seen:
            if entity in result:
                result.remove(entity)
            seen.discard(key)
        seen.add(key)
        result.append(entity)
    return result


class EntityResolver:
    """Deterministic, session-scoped entity extraction and pronoun substitution."""

    def __init__(self, name_lookup: NameLookup | None = None) -> None:
        self._name_lookup = name_lookup

    async def _explicit_entities(self, text: str) -> list[EntityReference]:
        found: list[EntityReference] = []
        for match in EMAIL_RE.findall(text):
            found.append(EntityReference(kind="email", value=match, display=match))
        for match in EMPLOYEE_NUMBER_RE.findall(text):
            value = match.upper()
            found.append(EntityReference(kind="employee_number", value=value, display=value))
        if found or self._name_lookup is None:
            return _dedupe(found)
        for match in CAPITALIZED_NAME_RE.findall(text):
            for employee in await self._name_lookup(match):
                display = f"{employee.first_name} {employee.last_name}"
                found.append(EntityReference(kind="employee_name", value=display, display=display))
        return _dedupe(found)

    async def _known_entities(self, context: ConversationContext) -> list[EntityReference]:
        for turn in reversed(_turns(context)):
            if turn.role == "user":
                entities = await self._explicit_entities(turn.content)
                if entities:
                    return _dedupe(entities)
        return _dedupe(list(context.known_entities))

    async def resolve(self, question: str, context: ConversationContext) -> ContextResolution:
        explicit = await self._explicit_entities(question)
        known = await self._known_entities(context)
        references = REFERENCE_RE.findall(question)

        target: EntityReference | None = None
        needs_clarification = False
        clarification: str | None = None

        if references:
            if explicit:
                target = explicit[-1]
            else:
                distinct = _dedupe(known)
                if not distinct:
                    needs_clarification = True
                    clarification = (
                        f'I\'m not sure who you mean by "{references[0]}". '
                        "Please mention an employee name, email, or employee number."
                    )
                elif len(distinct) == 1:
                    target = distinct[0]
                else:
                    needs_clarification = True
                    candidates = ", ".join(item.display for item in distinct[-3:])
                    clarification = (
                        f'I\'m not sure who you mean by "{references[0]}". '
                        f"Did you mean {candidates}?"
                    )

        resolved = question
        if target is not None:
            resolved = REFERENCE_RE.sub(target.display, question)

        entities = _dedupe(known + explicit)
        if target is not None and target not in entities:
            entities.append(target)

        return ContextResolution(
            question=resolved,
            original_question=question,
            entities=entities,
            needs_clarification=needs_clarification,
            clarification=clarification,
        )
