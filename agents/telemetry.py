from contextlib import AbstractContextManager
from datetime import UTC, datetime
from enum import StrEnum
from time import perf_counter
from types import TracebackType
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

SENSITIVE_KEY_PARTS = ("api_key", "password", "secret", "token", "authorization")
REDACTED = "[REDACTED]"


class EventKind(StrEnum):
    NODE = "node"
    ROUTE = "route"
    TOOL = "tool"
    ERROR = "error"


class EventStatus(StrEnum):
    SUCCESS = "success"
    ERROR = "error"


class ExecutionEvent(BaseModel):
    """A single, sanitized execution event emitted by the agent runtime."""

    model_config = ConfigDict(frozen=True)

    name: str
    kind: EventKind
    status: EventStatus = EventStatus.SUCCESS
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    duration_ms: float = Field(default=0.0, ge=0.0)
    arguments: dict[str, Any] = Field(default_factory=dict)
    result_summary: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExecutionObserver(Protocol):
    """Minimal sink interface shared by observability and evaluation components."""

    def record(self, event: ExecutionEvent) -> None: ...


class NullObserver:
    """Default observer that discards events."""

    def record(self, event: ExecutionEvent) -> None:
        del event


class CompositeObserver:
    """Fans events out to multiple sinks without coupling them to the runtime."""

    def __init__(self, observers: list[ExecutionObserver]) -> None:
        self._observers = list(observers)

    def record(self, event: ExecutionEvent) -> None:
        for observer in self._observers:
            observer.record(event)


def sanitize_value(value: Any, *, max_chars: int = 240) -> Any:
    """Convert a value into a safe, JSON-serializable telemetry representation."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        if _looks_like_email(value):
            return REDACTED
        return value[:max_chars]
    if isinstance(value, (list, tuple, set)):
        return [sanitize_value(item, max_chars=max_chars) for item in list(value)[:10]]
    if isinstance(value, dict):
        return sanitize_arguments(value, max_chars=max_chars)
    return str(value)[:max_chars]


def sanitize_arguments(arguments: dict[str, Any], *, max_chars: int = 240) -> dict[str, Any]:
    """Redact credentials and emails while preserving evaluation-relevant identifiers."""
    sanitized: dict[str, Any] = {}
    for key, value in arguments.items():
        lowered = key.lower()
        if any(part in lowered for part in SENSITIVE_KEY_PARTS):
            sanitized[key] = REDACTED
        else:
            sanitized[key] = sanitize_value(value, max_chars=max_chars)
    return sanitized


def _looks_like_email(value: str) -> bool:
    return "@" in value and "." in value and " " not in value and len(value) < 200


class EventTimer(AbstractContextManager["EventTimer"]):
    """Times one runtime operation and emits a single completion event."""

    def __init__(
        self,
        name: str,
        kind: EventKind,
        observer: ExecutionObserver,
        *,
        arguments: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self._name = name
        self._kind = kind
        self._observer = observer
        self._arguments = sanitize_arguments(arguments or {})
        self._metadata = sanitize_arguments(metadata or {})
        self._started_at = datetime.now(UTC)
        self._started = perf_counter()
        self._summary: str | None = None

    def summarize(self, summary: str) -> None:
        self._summary = summary[:240]

    def __enter__(self) -> "EventTimer":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        del traceback
        duration_ms = (perf_counter() - self._started) * 1000
        error = str(exc)[:240] if exc is not None else None
        self._observer.record(
            ExecutionEvent(
                name=self._name,
                kind=self._kind if exc is None else EventKind.ERROR,
                status=EventStatus.ERROR if exc is not None else EventStatus.SUCCESS,
                started_at=self._started_at,
                duration_ms=round(duration_ms, 3),
                arguments=self._arguments,
                result_summary=self._summary,
                error=error,
                metadata=self._metadata,
            )
        )
        del exc_type
