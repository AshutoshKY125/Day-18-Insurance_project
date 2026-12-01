# InsureWise — Architecture

> The binding rules are in [CLAUDE.md](../CLAUDE.md). This document explains the shape of
> the system and how requests move through it. Individual decisions are recorded in
> [docs/adr/](adr/).

## 1. Context (who uses the system)

```mermaid
flowchart LR
    Guest([Guest visitor]) -->|check vehicle, analyse PDF,<br/>plan cover, browse| IW[InsureWise]
    Customer([Logged-in customer]) -->|buy policy, see history| IW
    IW -->|emails / SMS<br/>simulated: outbox folder| Customer
    IW -.->|future: real insurer APIs,<br/>real payment gateway| Ext[(External systems)]
```

## 2. Containers (what runs)

```mermaid
flowchart TB
    subgraph Browser
        FE[React SPA<br/>Vite :5173]
    end
    FE -->|HTTPS JSON /api/v1/*| GW[api-gateway :8000<br/>FastAPI]

    GW --> AUTH[auth-service :8001<br/>FastAPI]
    GW --> CAT[catalogue-service :8002<br/>FastAPI]
    GW --> PA[policy-analyzer-service :8003<br/>FastAPI]
    GW --> VS[vehicle-status-service :8004<br/>Flask]
    GW --> CA[coverage-advisor-service :8005<br/>FastAPI]
    GW --> ORD[order-service :8006<br/>FastAPI]
    GW --> PAY[payment-service :8007<br/>FastAPI]

    ORD -->|get product + price| CAT
    ORD -->|create payment intent| PAY
    PAY -->|signed webhook| ORD
    CA -->|matching products| CAT
    AUTH -.->|welcome email| NOTI[notification-service :8008<br/>Flask]
    ORD -.->|policy issued| NOTI
    PAY -.->|receipt| NOTI

    AUTH --- DB1[(auth db)]
    CAT --- DB2[(catalogue db)]
    PA --- DB3[(analyzer db)]
    VS --- DB4[(vehicle db)]
    CA --- DB5[(advisor db)]
    ORD --- DB6[(order db)]
    PAY --- DB7[(payment db)]
    NOTI --- DB8[(notification db)]
```

Solid arrows are synchronous calls whose result the caller needs. Dotted arrows are
fire-and-forget notifications: if they fail, the main operation still succeeds.

## 3. Why these service boundaries

A service boundary is worth its cost (network calls, separate deployments, harder
debugging) only when it gives you something back. Each split below is justified by at
least one of: **different load profile**, **different failure impact**, **different
data ownership**, or **different change rhythm**.

| Service | Why it is separate |
|---------|--------------------|
| api-gateway | One public door: auth checks, CORS and rate limiting happen in one place instead of nine. |
| auth-service | Owns the most sensitive data (password hashes). A small, isolated attack surface. |
| catalogue-service | Read-heavy, cache-friendly. Changes when insurers change products, not when code changes. |
| policy-analyzer-service | **CPU-heavy** PDF parsing. A 10 MB upload must not slow down login or browsing, so it scales on its own. |
| vehicle-status-service | Public, unauthenticated, likely the highest-traffic endpoint. It can be rate-limited and scaled separately. |
| coverage-advisor-service | Pure calculation logic that changes with financial rules, independent of selling. |
| order-service | Owns the purchase state machine, the core business transaction. |
| payment-service | Money handling is isolated so that compliance scope (PCI-DSS in real life) covers one small service only. |
| notification-service | Slow, unreliable external providers (email/SMS) must never block a purchase. |

## 4. Key request flows

### 4.1 Login

```mermaid
sequenceDiagram
    participant B as Browser
    participant G as api-gateway
    participant A as auth-service
    B->>G: POST /api/v1/auth/login {email, password}
    G->>A: POST /api/v1/auth/login (+X-Request-ID, X-Internal-Key)
    A->>A: verify Argon2 hash
    A-->>G: 200 {access_token, refresh_token}
    G-->>B: 200 {access_token, refresh_token}
    Note over B: later requests send<br/>Authorization: Bearer <access_token>
```

### 4.2 Authenticated request

```mermaid
sequenceDiagram
    participant B as Browser
    participant G as api-gateway
    participant O as order-service
    B->>G: GET /api/v1/orders  (Authorization: Bearer JWT)
    G->>G: verify JWT signature + expiry
    G->>O: GET /api/v1/orders (X-User-Id: 7, X-User-Role, X-Internal-Key, X-Request-ID)
    O->>O: trust X-User-Id only because X-Internal-Key is valid
    O-->>G: 200 page of orders
    G-->>B: 200 page of orders
```

### 4.3 Buy a policy (as built in Phase 6; ADR 0012)

```mermaid
sequenceDiagram
    participant B as Browser
    participant G as Gateway
    participant O as order-service
    participant C as catalogue-service
    participant A as auth-service
    participant P as payment-service
    participant N as notification-service
    B->>G: POST /api/v1/orders (product_slug, quote inputs, proposer, Idempotency-Key)
    G->>O: forward with X-User-Id
    O->>C: POST /products/{slug}/quote (re-price server-side, never trust a client price)
    O->>A: GET /internal/users/{id} (buyer name + email)
    O->>O: status=pending_payment (+ history row)
    O->>P: POST /internal/payments/intents (Idempotency-Key = order-attempt)
    P-->>O: intent id
    O-->>B: 201 order + payment.intent_id
    B->>G: POST /api/v1/payments/intents/{id}/confirm (test method)
    G->>P: forward
    P->>P: status=succeeded + outbox event, ONE commit
    P->>O: POST /internal/payment-events (HMAC-signed, retried from outbox if it fails)
    O->>O: de-duplicate event id, pending_payment to issued, policy number + cover dates
    O--)N: policy_issued (after the response)
    P--)N: payment_receipt (after the response)
```

Failure paths: a declined card moves the order to `payment_failed`, and the customer retries with a new
intent. Payment arriving after a cancel is refunded automatically. A free-look cancel refunds
pro-rata **before** changing state.

## 5. Cross-cutting concerns

| Concern | How it is handled | Where |
|---------|-------------------|-------|
| Correlation | `X-Request-ID` created at the gateway (or reused if safe), forwarded on every hop, included in every log line and error body | `insurewise_common.context`, middleware |
| Logging | JSON lines on stdout | `insurewise_common.logging_setup` |
| Errors | One envelope `{"error": {code, message, details, request_id}}` | `insurewise_common.errors` + framework handlers |
| AuthN | JWT verified once at the gateway | api-gateway |
| Service trust | Shared `X-Internal-Key`, compared in constant time | `insurewise_common.security` |
| Resilience | Timeouts on every call, connection retries, fire-and-forget notifications | `insurewise_common.http_clients` |
| Health | `/health` (liveness) and `/ready` (readiness, checks DB) | `insurewise_common.health` |
| Config | Environment variables: root `.env` (shared secrets) + service `.env`; compose env in Docker | each `app/config.py` |
| Money | Integer paise, Decimal at the edges; GST rates per category (motor 18%, individual health/life 0%) | `insurewise_common.money`, catalogue `pricing.py` |
| Dates | Instants in UTC; "valid today?" rules use the Indian calendar date | `insurewise_common.clock` |

## 6. Deployment views

**Local (PowerShell):** each service runs in its own venv and window with SQLite files.
`scripts/run-all.ps1` starts everything.

**Docker (Phase 8, ADR 0014):** `docker compose up --build -d` builds one image per service
and starts:

```mermaid
flowchart LR
    B([Browser]) -->|:5173| FE[frontend<br/>nginx + CSP]
    B -->|:8000 API calls| GW[api-gateway]
    GW --> R[(redis<br/>rate-limit buckets)]
    GW --> S[8 services<br/>uvicorn / gunicorn]
    S --> PG[(postgres<br/>8 databases,<br/>8 login roles)]
```

Services find each other by compose service name (`http://auth-service:8001`). Each service
logs in to Postgres with its own role, which can open only its own database. Containers run
migrations (and idempotent seeds) on start, then the server. Host ports are bound to
127.0.0.1; Redis is not published.

## 7. Known limitations (deliberate, for learning scope)

- Synchronous HTTP between services. Payment events are already durable (transactional
  outbox, Phase 6); notifications are still fire-and-forget. A broker (RabbitMQ / Redis
  Streams) would make them durable too.
- HS256 JWT with a shared secret. In production the auth service would sign with a
  private key (RS256/EdDSA) and publish a JWKS so other services verify with the public key only.
- A shared internal API key instead of mTLS or per-service credentials.
- Payment and notification providers are simulated.
- The SPA keeps the refresh token in `sessionStorage` (access token in memory). An httpOnly
  cookie set by the gateway would protect it from XSS; that needs CSRF protection and
  credentialed CORS (ADR 0013). The Content-Security-Policy is served by nginx in Docker only.
- In Docker every request from the host reaches the gateway from one address (Docker's
  network gateway), so per-IP rate limits see all local users as one client. Real per-client
  limits need the client IP from a trusted reverse proxy (`X-Forwarded-For`).
- Migrations run in each container's entrypoint: fine for one replica per service, but
  several replicas would race to migrate (use a one-off migration job then).
- After paying, the UI polls the order until the webhook lands. Server-Sent Events or
  WebSockets would push the change instead.
- The policy analyzer reads text-based PDFs only. Scanned images would need OCR (e.g. Tesseract).
