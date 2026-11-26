# Frontend skill

Use this file when editing `frontend/`.

## Owns

The React + TypeScript + Vite UI:

- chat screen and conversation history
- policy browser and search
- employee, department, analytics, and certification dashboards
- role-aware API key selection
- report viewing/downloading

It does not own business logic. All answers and data come from the conversation-service API.

## Key files

| File | Role |
|---|---|
| `src/api.ts` | API base URL, API keys, typed request helpers |
| `src/types.ts` | Shared response types |
| `src/App.tsx` | App shell and routing |
| `src/components/` | UI components |
| `vite.config.ts` | Dev server and proxy/build config |
| `package.json` | Scripts: `dev`, `build`, `lint`, `preview` |

## API configuration

Default base URL is `http://localhost:8080`. Override for Azure:

```bash
VITE_API_BASE_URL=https://<conversation-app-host> npm run build
```

Local API keys in `src/api.ts`:

- viewer: `dev-viewer-key`
- admin: `dev-admin-key`

## Local commands

```bash
cd frontend
npm install
npm run dev -- --host ::
```

Open <http://localhost:5173>. Use `--host ::` so both IPv4 and IPv6 `localhost` work.

Quality gates:

```bash
npm run lint
npm run build
```

## Azure notes

- Deploy `dist/` to Azure Static Web Apps.
- Add `HR_CORS_ORIGINS=https://<static-web-app-host>` to conversation-service after deployment.
- Create `staticwebapp.config.json` with a navigation fallback to `/index.html` for SPA routes.
- Do not commit real deployment tokens or API keys.

## Gotchas

- If the UI shows a network error, first check `curl http://localhost:8080/api/v1/health`.
- If `localhost:5173` fails over IPv4, restart the dev server with `--host ::`.
- See `../SKILL.MD`, `../DEPLOYMENT.md`, and `../ARCHITECTURE.md`.
