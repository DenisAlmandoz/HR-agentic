import os
import sys
from collections.abc import Callable
from typing import Any, TypeVar, cast

import opik
from dotenv import load_dotenv
from opik.integrations.langchain import OpikTracer, track_langgraph

load_dotenv()

OPIK_PROJECT_NAME = os.getenv("OPIK_PROJECT_NAME", "HR-agentic")
T = TypeVar("T")


def tracking_enabled() -> bool:
    if "pytest" in sys.modules:
        return False
    disabled = os.getenv("OPIK_TRACK_DISABLE", "false").lower() in {"1", "true", "yes"}
    return not disabled and bool(os.getenv("OPIK_API_KEY"))


def track(**kwargs: Any) -> Callable[[Callable[..., T]], Callable[..., T]]:
    if not tracking_enabled():

        def decorator(function: Callable[..., T]) -> Callable[..., T]:
            return function

        return decorator
    options: dict[str, Any] = {"project_name": OPIK_PROJECT_NAME}
    options.update(kwargs)
    return cast(Callable[[Callable[..., T]], Callable[..., T]], opik.track(**options))


def wrap_langgraph(graph: Any) -> Any:
    if not tracking_enabled():
        return graph
    tracer = OpikTracer(project_name=OPIK_PROJECT_NAME, tags=["langgraph", "hr-agentic"])
    return track_langgraph(graph, tracer)
