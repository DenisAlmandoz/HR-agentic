from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from hr_services_common.correlation import CorrelationIdMiddleware
from hr_services_common.fastapi import register_error_handlers
from hr_services_common.health import add_health_routes
from sqlalchemy import text

from app.api.routes import router
from app.core.container import KnowledgeContext, build_context
from app.core.settings import get_settings


async def readiness() -> dict[str, str]:
    context: KnowledgeContext = app.state.context
    async with context.database.session() as session:
        await session.execute(text("SELECT 1"))
    _ = context.vector_store
    return {"database": "ok", "vector_store": "ok"}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    context = build_context()
    app.state.context = context
    yield
    await context.shutdown()


app = FastAPI(
    title="Knowledge & Retrieval Service",
    version="1.0.0",
    description="Owns document indexing, embeddings, chunk retrieval and semantic search.",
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
add_health_routes(app, service="knowledge-service", ready_check=readiness)
register_error_handlers(app)
