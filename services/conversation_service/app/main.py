from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from hr_services_common.correlation import CorrelationIdMiddleware
from hr_services_common.fastapi import register_error_handlers
from hr_services_common.health import add_health_routes
from sqlalchemy import text

from app.api.routes import proxy_router, router
from app.core.container import ConversationContext, build_context
from app.core.settings import get_settings


async def readiness() -> dict[str, str]:
    context: ConversationContext = app.state.context
    async with context.database.session() as session:
        await session.execute(text("SELECT 1"))
    await context.hr_http.request("GET", "/api/v1/health")
    await context.knowledge_http.request("GET", "/api/v1/health")
    return {"database": "ok", "hr_data_service": "ok", "knowledge_service": "ok"}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    context = build_context()
    await context.initialize()
    app.state.context = context
    yield
    await context.shutdown()


app = FastAPI(
    title="Conversation & Agent Orchestration Service",
    version="1.0.0",
    description="Chat API, LangGraph supervisor, agent tools and conversation lifecycle.",
    lifespan=lifespan,
)
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(CorrelationIdMiddleware)
app.include_router(router, prefix="/api/v1")
app.include_router(router, prefix="/v1", include_in_schema=False)
app.include_router(proxy_router)
add_health_routes(app, service="conversation-service", ready_check=readiness)
register_error_handlers(app)
