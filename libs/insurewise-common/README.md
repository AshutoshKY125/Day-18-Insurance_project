# insurewise-common

A small shared library used by every InsureWise microservice. It contains **only
cross-cutting technical code**. Business rules stay in the service that owns them.

| Module | What it gives you |
|--------|-------------------|
| `headers` | Header-name constants (`X-Request-ID`, `X-Internal-Key`, `X-User-Id`, …) |
| `context` | Request-ID context variable, plus generation and sanitising |
| `logging_setup` | `configure_logging(service, level)`: JSON logs on stdout |
| `privacy` | `mask_email`, `mask_phone` for logs |
| `errors` | `AppError` hierarchy + `error_body()` envelope |
| `security` | `CurrentUser`, constant-time key check, identity-header parsing |
| `money` | Paise ⇄ rupees, GST, Indian number formatting |
| `pagination` | `PageParams`, `Page[T]` |
| `http_clients` | `build_async_client` / `build_sync_client` (timeouts, retries, header propagation) |
| `health` | Readiness check runner, `sqlalchemy_check(engine)` |
| `clock` | `utcnow()`, `IST`, `today_ist()` (Indian calendar date for "valid today?" rules) |
| `db` | `build_engine()` (SQLite pragmas / Postgres pre-ping), `UTCDateTime` column type (needs `[db]` extra) |
| `circuit_breaker` | `CircuitBreaker`: stop calling a failing dependency for a while, then try once |
| `webhooks` | `sign()` / `verify()`: HMAC-SHA256 webhook signatures with replay protection |
| `notifications` | `NotificationClient.send()`: fire-and-forget emails via notification-service (never raises) |
| `blob` | `BlobStore` interface: Azure Blob Storage / Azurite adapter, in-memory store for tests (needs `[blob]` extra) |
| `ai_guardrails` | `scan_injection`, `redact_pii`, `fence` + `UNTRUSTED_RULE`: simple guardrails for LLM input and output |
| `fastapi_support` | Middleware, exception handlers, auth dependencies, health router |
| `flask_support` | The same features for Flask |

## Install into a service (editable)

From a service folder, with its venv:

```powershell
.\.venv\Scripts\python.exe -m pip install -e "..\..\libs\insurewise-common[fastapi]"   # or [flask]
```

"Editable" (`-e`) means the service imports the library straight from this folder, so a
change here takes effect without reinstalling.

## Develop and test this library

```powershell
cd libs\insurewise-common
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```
