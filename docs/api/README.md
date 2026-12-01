# API contracts

OpenAPI 3.1 documents generated from the FastAPI services' code (routes and Pydantic
schemas). They are committed so API changes show up in a diff and the API can be read on
GitHub without running anything.

| Service | Spec | Live docs (when running) |
|---------|------|--------------------------|
| auth-service | [auth-service.json](auth-service.json) | <http://127.0.0.1:8001/docs> |
| catalogue-service | [catalogue-service.json](catalogue-service.json) | <http://127.0.0.1:8002/docs> |
| policy-analyzer-service | [policy-analyzer-service.json](policy-analyzer-service.json) | <http://127.0.0.1:8003/docs> |
| coverage-advisor-service | [coverage-advisor-service.json](coverage-advisor-service.json) | <http://127.0.0.1:8005/docs> |
| order-service | [order-service.json](order-service.json) | <http://127.0.0.1:8006/docs> |
| payment-service | [payment-service.json](payment-service.json) | <http://127.0.0.1:8007/docs> |

Regenerate after changing an endpoint:

```powershell
.\scripts\export-openapi.ps1
```

To browse a spec without running the service, open it in any OpenAPI viewer (for example
the Swagger Editor, or the OpenAPI extension of VS Code).

## Paths through the gateway

The browser calls only the gateway (`http://localhost:8000`), which forwards
`/api/v1/<service>/...` unchanged to the owning service and enforces login and rate limits
(route table: `services/api-gateway/app/routing.py`). Routes under `/api/v1/internal/` exist
only between services and are never reachable through the gateway.

## Services without a generated spec

The gateway has no API of its own (its catch-all proxy route is hidden from the schema).
The two Flask services do not generate OpenAPI; their contracts, as implemented:

**vehicle-status-service** (public, `lookup` rate-limit bucket)

| Method and path | Result |
|-----------------|--------|
| `GET /api/v1/vehicles/{registration_number}/insurance-status` | 200 status report; 404 `VEHICLE_NOT_FOUND`; 422 `INVALID_REGISTRATION_NUMBER` |

**notification-service** (inbox: login required; internal: services only)

| Method and path | Result |
|-----------------|--------|
| `GET /api/v1/notifications` | 200 `{ "items": [...] }`, the latest 50 messages of the user |
| `GET /api/v1/notifications/{id}` | 200 one message with `body_text`; 404 if not yours |
| `POST /api/v1/internal/notifications` | 202 queued, or 200 if the `dedupe_key` was already sent |

Every service also exposes `GET /health` and `GET /ready`, and every error uses the shared
envelope `{ "error": { "code", "message", "details", "request_id" } }`.
