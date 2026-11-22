# Run on Azure

This runbook maps the local `docker-compose.yml` topology to Azure. It uses Azure Container Registry (ACR), Azure Container Apps (ACA), Azure Database for PostgreSQL Flexible Server, Chroma in a container, Azure Service Bus, and Azure Key Vault.

## Architecture mapping

| Local component | Azure component |
|---|---|
| `postgres` | Azure Database for PostgreSQL Flexible Server with `hr_data`, `hr_knowledge`, and `hr_conversations` databases |
| `chroma` | `chromadb/chroma` container app with `IS_PERSISTENT=TRUE` and an Azure Files volume mounted at `/data` |
| `hr-data-service` | ACA app, internal ingress, port `8000` |
| `knowledge-service` | ACA app, internal ingress, port `8000` |
| `conversation-service` | ACA app, external ingress, port `8000` |
| `document-worker` | ACA app, no ingress, consumes the Service Bus queue |
| Vite UI | Azure Static Web Apps (or a static container) using `VITE_API_BASE_URL` |

All secrets should be stored in Key Vault and injected as ACA secrets. Do not bake `.env` into images; `.dockerignore` already excludes it.

## Prerequisites

```bash
az login
az account set --subscription <subscription-id>

RG=hr-agentic-rg
LOCATION=westeurope
ACR=<registry-name>
az group create -n "$RG" -l "$LOCATION"
az acr create -n "$ACR" -g "$RG" --sku Basic
az acr login -n "$ACR"
```

Known caveats before deploying:

- Service Bus mode requires the optional `azure-servicebus` package, which is **not** in `pyproject.toml`/`uv.lock`. Add it and rebuild images before setting `HR_DOCUMENT_BROKER=service_bus`:

  ```bash
  uv add azure-servicebus
  uv lock
  ```

- The local file broker (`HR_DOCUMENT_BROKER=local` / `HR_WORKER_BROKER=local`) requires a shared spool directory. Use it only for a single-replica smoke test; use Service Bus for real deployments.
- `HR_LLM_API_KEY` may be left unset. The agent then uses deterministic offline fallbacks and deterministic embeddings. To enable LLM features, point `HR_LLM_BASE_URL` at an OpenAI-compatible endpoint supporting both `/chat/completions` and `/embeddings`, and store `HR_LLM_API_KEY` in Key Vault.

## 1. Build and push images

Run from the repository root. Use exact directory names (underscores):

```bash
TAG=$(git rev-parse --short HEAD 2>/dev/null || date +%Y%m%d%H%M%S)
for SERVICE in hr_data_service knowledge_service conversation_service document_worker; do
  IMAGE="$ACR.azurecr.io/$SERVICE:$TAG"
  docker build -f "services/$SERVICE/Dockerfile" -t "$IMAGE" .
  docker push "$IMAGE"
done
```

Build the UI with the gateway URL baked in:

```bash
cd frontend
npm install
VITE_API_BASE_URL=https://<conversation-app-host> npm run build
cd ..
```

Publish `frontend/dist` to Azure Static Web Apps or a static container.

## 2. Provision PostgreSQL

```bash
PG=hr-agentic-pg
ADMIN_USER=hradmin

az postgres flexible-server create \
  -g "$RG" -l "$LOCATION" -n "$PG" \
  -u "$ADMIN_USER" -p "<strong-password>" \
  --sku-name Standard_B2s --storage-size 32 --version 16

for DB in hr_data hr_knowledge hr_conversations; do
  az postgres flexible-server db create -g "$RG" -s "$PG" -d "$DB"
done

az postgres flexible-server firewall-rule create \
  -g "$RG" -n "$PG" -r AllowAzureServices \
  --start-ip-address 0.0.0.0 --end-ip-address 0.0.0.0
```

Enable TLS and use `sslmode=require` in connection strings:

```text
postgresql+asyncpg://hradmin:<password>@<pg-host>.postgres.database.azure.com:5432/hr_data?sslmode=require
postgresql+psycopg://hradmin:<password>@<pg-host>.postgres.database.azure.com:5432/hr_data?sslmode=require
```

## 3. Provision Service Bus

```bash
SB=hr-agentic-bus
az servicebus namespace create -g "$RG" -n "$SB" --sku Standard
az servicebus queue create -g "$RG" --namespace-name "$SB" -n document-ingestion
az servicebus namespace authorization-rule keys list \
  -g "$RG" --namespace-name "$SB" -n RootManageSharedAccessKey \
  --query primaryConnectionString -o tsv
```

Store the connection string as an ACA secret named `service-bus-connection`.

## 4. Create ACA environment and apps

```bash
ENV=hr-agentic-env
az containerapp env create -g "$RG" -n "$ENV" -l "$LOCATION"

az containerapp env storage set \
  -g "$RG" -n "$ENV" \
  --storage-name chromadata \
  --azure-file-account-name <storage-account> \
  --azure-file-account-key "<storage-key>" \
  --azure-file-share-name chroma-data \
  --access-mode ReadWrite

az containerapp create -n chroma -g "$RG" --environment "$ENV" \
  --image chromadb/chroma:latest \
  --target-port 8000 --ingress internal \
  --env-vars IS_PERSISTENT=TRUE \
  --volumes '[{"name":"chroma-data","storageType":"AzureFile","storageName":"chromadata"}]' \
  --volume-mounts '[{"volumeName":"chroma-data","mountPath":"/data"}]'
```

Create four more apps from the pushed images. Recommended ingress:

| App | Image | Ingress |
|---|---|---|
| `hr-data-service` | `$ACR.azurecr.io/hr_data_service:$TAG` | internal, target port `8000` |
| `knowledge-service` | `$ACR.azurecr.io/knowledge_service:$TAG` | internal, target port `8000` |
| `conversation-service` | `$ACR.azurecr.io/conversation_service:$TAG` | external, target port `8000` |
| `document-worker` | `$ACR.azurecr.io/document_worker:$TAG` | none |

Probes for the three HTTP services:

- Liveness: `GET /api/v1/health`
- Readiness: `GET /api/v1/ready`

## 5. Configure environment variables

Use Key Vault references or ACA secrets for every value marked *(secret)*.

### hr-data-service

| Variable | Value |
|---|---|
| `HR_ENVIRONMENT` | `prod` |
| `HR_DATABASE_URL` | asyncpg URL for `hr_data` *(secret)* |
| `HR_DATABASE_URL_SYNC` | psycopg URL for `hr_data` *(secret)* |
| `HR_API_KEYS` | JSON role/tenant map *(secret)* |
| `HR_LLM_API_KEY` | only if using an LLM *(secret)* |
| `HR_FABRIC_WEBHOOK_URL` | optional report export webhook *(secret)* |
| `OPIK_API_KEY`, `OPIK_WORKSPACE`, `OPIK_PROJECT_NAME` | optional tracing |

### knowledge-service

| Variable | Value |
|---|---|
| `HR_DATABASE_URL` | asyncpg URL for `hr_knowledge` *(secret)* |
| `HR_DATABASE_URL_SYNC` | psycopg URL for `hr_knowledge` *(secret)* |
| `HR_CHROMA_MODE` | `http` |
| `HR_CHROMA_HOST` | internal Chroma app hostname |
| `HR_CHROMA_PORT` | `8000` |
| `HR_CHROMA_COLLECTION` | `hr_policies` |
| `HR_API_KEYS` | same map as other services *(secret)* |
| `HR_EMBEDDING_PROVIDER` | `openai` or a local-compatible provider |
| `HR_EMBEDDING_MODEL` | e.g. `text-embedding-3-small` |

### conversation-service

| Variable | Value |
|---|---|
| `HR_DATABASE_URL` | asyncpg URL for `hr_conversations` *(secret)* |
| `HR_DATABASE_URL_SYNC` | psycopg URL for `hr_conversations` *(secret)* |
| `HR_CONVERSATION_DATABASE_URL` | same as `hr_conversations` *(secret)* |
| `HR_CHECKPOINT_DATABASE_URL` | same as `hr_conversations` *(secret)* |
| `HR_HR_DATA_SERVICE_URL` | internal hr-data-service URL, e.g. `http://hr-data-service:8000` |
| `HR_KNOWLEDGE_SERVICE_URL` | internal knowledge-service URL, e.g. `http://knowledge-service:8000` |
| `HR_DOCUMENT_BROKER` | `service_bus` |
| `HR_DOCUMENT_SERVICE_BUS_CONNECTION_STRING` | Service Bus connection string *(secret)* |
| `HR_DOCUMENT_SERVICE_BUS_QUEUE` | `document-ingestion` |
| `HR_API_KEYS` | same map as other services *(secret)* |
| `HR_CORS_ORIGINS` | Static Web Apps origin, e.g. `https://<app>.azurestaticapps.net` |
| `HR_LLM_PROVIDER` | `openai_compatible` or `grok` |
| `HR_LLM_BASE_URL` | OpenAI-compatible endpoint |
| `HR_LLM_MODEL` | model/deployment name |
| `HR_LLM_API_KEY` | API key *(secret)* |
| `OPIK_TRACK_DISABLE` | `false` when tracing is configured |

### document-worker

| Variable | Value |
|---|---|
| `HR_WORKER_BROKER` | `service_bus` |
| `HR_WORKER_SERVICE_BUS_CONNECTION_STRING` | Service Bus connection string *(secret)* |
| `HR_WORKER_SERVICE_BUS_QUEUE` | `document-ingestion` |
| `HR_WORKER_KNOWLEDGE_SERVICE_URL` | internal knowledge-service URL, e.g. `http://knowledge-service:8000` |
| `HR_WORKER_API_KEY` | admin key that matches `HR_API_KEYS` *(secret)* |
| `HR_WORKER_ALLOWED_SOURCE_ROOT` | `/app` |

Note the different prefixes: the conversation service uses `HR_DOCUMENT_SERVICE_BUS_*`, while the worker uses `HR_WORKER_SERVICE_BUS_*`.

## 6. Run migrations

Each service image contains its own `alembic.ini` and `migrations/` directory and starts from its service directory. Run one migration job per database, overriding the image command:

```bash
docker run --rm --env-file ./azure-hr-data.env \
  "$ACR.azurecr.io/hr_data_service:$TAG" alembic upgrade head

docker run --rm --env-file ./azure-knowledge.env \
  "$ACR.azurecr.io/knowledge_service:$TAG" alembic upgrade head

docker run --rm --env-file ./azure-conversations.env \
  "$ACR.azurecr.io/conversation_service:$TAG" alembic upgrade head
```

In ACA, use equivalent one-off container app jobs or run these commands with `az containerapp exec`.

## 7. Seed data

Employee seed data goes into `hr_data`; use the same idempotent command as local:

```bash
docker run --rm -i --env-file ./azure-hr-data.env \
  "$ACR.azurecr.io/hr_data_service:$TAG" python - <<'PY'
import asyncio
from backend.core.config import get_settings
from rel_database.seeds.seed import seed_database
from rel_database.session import Database

async def main() -> None:
    settings = get_settings()
    database = Database(settings)
    async with database.session() as session:
        print(await seed_database(session, settings.seed_employee_count))
    await database.dispose()

asyncio.run(main())
PY
```

The worker image already contains `/app/docs/policies`. Queue the five PDFs through the gateway exactly as shown in [RUN_LOCAL.md](RUN_LOCAL.md), replacing `http://localhost:8080` with the external conversation-service HTTPS URL and `dev-admin-key` with your injected admin key. Poll `/v1/knowledge/ingestions/{document_id}` until all documents are `completed`.

## 8. Verify the deployment

```bash
GATEWAY=https://<conversation-app-host>

curl -fsS "$GATEWAY/api/v1/health"
curl -fsS "$GATEWAY/api/v1/ready"

curl -fsS -H "X-API-Key: $ADMIN_KEY" "$GATEWAY/api/v1/me"
curl -fsS -H "X-API-Key: $ADMIN_KEY" "$GATEWAY/api/v1/analytics/headcount"
curl -fsS -H "X-API-Key: $ADMIN_KEY" "$GATEWAY/api/v1/policies"

curl -fsS -X POST "$GATEWAY/api/v1/chat" \
  -H "X-API-Key: $ADMIN_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"question": "How many employees are active?"}'
```

Check logs:

```bash
az containerapp logs show -g "$RG" -n conversation-service --follow
az containerapp logs show -g "$RG" -n document-worker --follow
az containerapp logs show -g "$RG" -n knowledge-service --follow
```

## 9. Scaling and operations

- Scale `conversation-service`, `hr-data-service`, and `knowledge-service` horizontally; they are stateless apart from Postgres/Chroma.
- Scale `document-worker` with Service Bus competing consumers. Do not scale it with the local file broker.
- Keep `chroma` at one replica unless you move to a shared/multi-node vector store.
- Rotate API keys, Service Bus keys, and LLM keys in Key Vault; restart the affected apps.
- Rebuild and push all four images on every code change, then restart the apps to pick up the new tag.
