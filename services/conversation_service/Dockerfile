FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-install-project --no-dev
COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

FROM python:3.12-slim
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app:/app/services/common
WORKDIR /app
RUN useradd --create-home appuser
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/agents /app/agents
COPY --from=builder /app/backend /app/backend
COPY --from=builder /app/rel_database /app/rel_database
COPY --from=builder /app/vector_database /app/vector_database
COPY --from=builder /app/evals /app/evals
COPY --from=builder /app/services/common /app/services/common
COPY --from=builder /app/services/conversation_service /app/services/conversation_service
COPY --from=builder /app/docs /app/docs
USER appuser
WORKDIR /app/services/conversation_service
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
