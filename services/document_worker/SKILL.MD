# Document worker skill

Use this file when editing `services/document_worker/`.

## Owns

Asynchronous document processing:

- consumes `DocumentProcessingEvent`
- extracts and chunks text
- posts chunks to the knowledge service
- reports ingestion status
- retries and dead-letters failures

It has no inbound HTTP API.

## Behavior

- Broker: `local` file spool or Azure Service Bus.
- Local spool folders: `<path>/pending`, `<path>/processing`, `<path>/dead`.
- Service Bus queue default: `document-ingestion`.
- Outbound calls:
  - `POST /api/v1/knowledge/index`
  - `PUT /api/v1/knowledge/ingestions/{document_id}`
- Processing reports `running`, then `completed` or `failed`.
- Local `file://` sources must stay under `HR_WORKER_ALLOWED_SOURCE_ROOT`.

## Important files

| File | Role |
|---|---|
| `app/main.py` | Consume loop, retry and dead-letter handling |
| `app/processors/documents.py` | Extraction, path check, chunking, index call |
| `app/clients/knowledge.py` | Knowledge service HTTP calls |
| `app/core/settings.py` | `HR_WORKER_*` settings |
| `app/consumers/` | Thin re-exports of shared brokers |
| `../../services/common/hr_services_common/messaging.py` | Actual broker implementations |

## Environment

- `HR_WORKER_BROKER=local|service_bus`
- `HR_WORKER_SERVICE_BUS_CONNECTION_STRING`
- `HR_WORKER_SERVICE_BUS_QUEUE=document-ingestion`
- `HR_WORKER_LOCAL_QUEUE_PATH=./.worker_queue`
- `HR_WORKER_POLL_INTERVAL_SECONDS=0.5`
- `HR_WORKER_MAX_ATTEMPTS=3`
- `HR_WORKER_KNOWLEDGE_SERVICE_URL=http://knowledge-service:8000`
- `HR_WORKER_API_KEY=dev-admin-key`
- `HR_WORKER_ALLOWED_SOURCE_ROOT=.`

## Local commands

```bash
docker compose up -d --build
docker compose logs -f document-worker
docker compose restart document-worker
```

The worker should show `Up`; it has no healthcheck.

## Azure notes

- Container Apps app has no ingress.
- Set `HR_WORKER_BROKER=service_bus`.
- The Service Bus prefix here is `HR_WORKER_SERVICE_BUS_*`; conversation uses `HR_DOCUMENT_SERVICE_BUS_*`.
- Add `azure-servicebus` to the root `pyproject.toml`/`uv.lock` and rebuild images before using Service Bus.
- Scale with Service Bus competing consumers, not the local file broker.
- Set `HR_WORKER_ALLOWED_SOURCE_ROOT=/app`; the image contains `/app/docs/policies`.

## Gotchas

- The local broker requires a shared spool volume and is single-replica smoke-test only.
- Never log connection strings or API keys.
- Keep processing idempotent: retries can re-deliver the same event.
- See `../../SKILL.MD`, `../../DEPLOYMENT.md`, and `../../ARCHITECTURE.md`.
