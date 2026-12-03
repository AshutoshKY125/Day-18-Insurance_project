# api-gateway (FastAPI, port 8000)

The **only** backend address the frontend knows. For every request to `/api/*` it:

1. **matches** the path against the route table (`app/routing.py`). Unknown or `internal`
   paths give 404, and malformed or traversal paths give 400;
2. **rate-limits** per client IP with a token bucket (`app/rate_limit.py`). The `auth` bucket
   allows 10 requests/min and the default bucket 120/min. With `REDIS_URL` set (Docker) the
   buckets live in Redis, updated atomically by a Lua script and shared by every gateway
   replica; if Redis is unreachable the gateway falls back to in-process buckets (circuit
   breaker, 250 ms timeouts). Over the limit gives 429 + `Retry-After`;
3. **authenticates** the JWT if the route needs it (`app/auth.py`). Failures give 401
   `AUTH_REQUIRED`, `TOKEN_EXPIRED` or `INVALID_TOKEN`;
4. **reads the body** up to `MAX_BODY_BYTES`. Larger bodies give 413;
5. **forwards** the request (`app/proxy.py`) with `X-Internal-Key`, `X-Request-ID`,
   `X-User-Id`/`X-User-Role` and `X-Forwarded-*`, stripping any client-supplied copies and
   the `Authorization` header. If the upstream is down the answer is 503, if it is slow 504,
   and if it sends a broken response 502.

Every response gets CORS headers (for allowed origins only), security headers
(`nosniff`, `DENY` framing, a strict CSP) and `Cache-Control: no-store` unless the
upstream chose otherwise.

## Admin access log (guardrail, ADR 0022)

Every request on an admin route is appended to `audit/admin-access.jsonl` (`ADMIN_AUDIT_PATH`;
a Docker volume in compose): time, admin id, method, path, query, status, the `X-Access-Reason`
header (cleaned) and request id. Admins read it at `GET /api/v1/admin/access-log?limit=100`
(newest first; reading it is logged too).

## Route table

| Prefix | Service | Auth | Rate bucket |
|--------|---------|------|-------------|
| `/api/v1/auth/me` | auth | required | default (120/min) |
| `/api/v1/auth` | auth | public | auth (10/min) |
| `/api/v1/catalogue` | catalogue | public | default |
| `/api/v1/vehicles` | vehicles | public | lookup (30/min) |
| `/api/v1/analyzer/rules` | analyzer | public | default |
| `/api/v1/analyzer` | analyzer | optional | upload (10/min) for **POST only**; other methods use default |
| `/api/v1/advisor/assumptions` | advisor | public | default |
| `/api/v1/advisor` | advisor | optional | default |
| `/api/v1/orders` | orders | required | default |
| `/api/v1/payments` | payments | required | payment (20/min) |
| `/api/v1/notifications` | notifications | required | default |
| `/api/v1/auth/admin` · `/orders/admin` · `/payments/admin` | auth · orders · payments | **admin**: 401 without a token, 403 `ADMIN_ONLY` unless the token's role is `admin` | default |
| `/api/v1/search` | search | public | ai (30/min), 60 s timeout |

Webhooks and service-only endpoints live under `/api/v1/internal/...` in each service. The
gateway blocks every path containing an `internal` segment, so they are never reachable
from outside (tested).

The analyzer upstream has a 30 s read timeout (`ANALYZER_TIMEOUT_SECONDS`). Every other
upstream has 10 s, and connecting always fails after 2 s.

Later phases add rows here and a URL in `app/config.py`.

## Configuration

See `.env.example`. `JWT_SECRET` and `INTERNAL_API_KEY` come from the repo-root `.env` and
must match auth-service.

## Run and test (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000 --reload
.\.venv\Scripts\python.exe -m pytest -q --cov=app
```

Tests fake the upstream services with `respx`, so nothing else needs to be running.
End to end with real services: `..\..\scripts\run-all.ps1` then `..\..\scripts\smoke-test.ps1`.
