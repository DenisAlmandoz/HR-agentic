# Shared services library skill

Use this file when editing `services/common/`.

## What it is

`hr_services_common` is a build-time library, not a deployable service. Every service image copies it to `/app/services/common` and imports it with `PYTHONPATH=/app:/app/services/common`.

## Owns

- Pydantic contracts in `hr_services_common/contracts.py`
- correlation and API-key context in `correlation.py`
- stable error envelopes in `errors.py` and `fastapi.py`
- retrying HTTP client in `http.py`
- broker abstraction in `messaging.py`
- shared health routes in `health.py`
- optional MLflow-compatible logger in `observability.py`

## Shared health routes

`register_health_routes(app, readiness)` adds:

- `/api/v1/health`
- `/healthz`
- `/api/v1/ready`
- `/readyz`

Each service supplies its own readiness function.

## Brokers

`build_broker(...)` selects:

- in-memory broker for tests
- `LocalFileBroker` for single-host local runs
- `ServiceBusBroker` for Azure deployments

`ServiceBusBroker` lazily imports `azure.servicebus`; that package is not in the root lockfile yet. Add it with:

```bash
uv add azure-servicebus
uv lock
```

Rebuild all images after changing dependencies.

## Local/Azure commands

There is no standalone run command. Validate through the stack:

```bash
docker compose up -d --build
PYTHONPATH=. .venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/mypy
```

## Gotchas

- Do not add service-specific behavior here; keep it generic and dependency-light.
- Propagate `X-Correlation-ID` and `X-API-Key` on all service-to-service calls.
- Retry only transient HTTP statuses: 408, 429, 500, 502, 503, 504.
- See `../../SKILL.MD`, `../../DEPLOYMENT.md`, and `../../ARCHITECTURE.md`.
