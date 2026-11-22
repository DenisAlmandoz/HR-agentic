from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api.container import AppContext
from backend.api.errors import register_error_handlers
from backend.api.router import router
from backend.core.config import get_settings
from backend.core.logging import configure_logging


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings)
    context = AppContext(settings)
    await context.initialize()
    app.state.context = context
    yield
    await context.shutdown()


app = FastAPI(
    title="HR AI Platform API",
    version="0.1.0",
    description="REST API for structured HR analytics, policy retrieval and AI assistance.",
    lifespan=lifespan,
    openapi_tags=[
        {"name": "system", "description": "Health and readiness checks"},
        {"name": "auth", "description": "Caller identity"},
        {"name": "employees", "description": "Employee records"},
        {"name": "analytics", "description": "Aggregated HR analytics"},
        {"name": "policies", "description": "HR policy catalog and retrieval"},
        {"name": "chat", "description": "Agentic HR assistant"},
        {"name": "conversations", "description": "Persistent, session-scoped conversations"},
        {"name": "reports", "description": "Multi-attribute HR reports"},
    ],
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
register_error_handlers(app)
