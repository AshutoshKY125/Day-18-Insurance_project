# InsureWise — Architecture

> The binding rules are in [CLAUDE.md](../CLAUDE.md). This document explains the shape of
> the system and how requests move through it. Individual decisions are recorded in
> [docs/adr/](adr/).
>
> Sections 1–7 describe the system **as built** (phases 0–9). Section 8 describes the
> **target architecture** with the planned Smart Policy Search feature (phases 10–14,
> status: proposed). Component detail: [smart-search/architecture.md](smart-search/architecture.md).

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
| policy-search-service *(planned, §8)* | **CPU-heavy** model and embedding calls, a failure mode (slow or missing model) that must not touch browsing or buying, a fast change rhythm (prompts, ranking), and its own derived data (the search index). |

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

## 8. Target architecture: with Smart Policy Search (planned, phases 10–14)

> **Status: PROPOSED** (ADR 0016–0018). Nothing here is built yet. Build order and review
> gates: [smart-search/plan.md](smart-search/plan.md). Component design:
> [smart-search/architecture.md](smart-search/architecture.md).

### 8.1 Context

```mermaid
flowchart LR
    Guest([Guest visitor]) -->|check vehicle, analyse PDF, plan cover,<br/>browse, SEARCH IN PLAIN ENGLISH, ask about a policy| IW[InsureWise]
    Customer([Logged-in customer]) -->|buy policy, see history| IW
    IW -->|emails, simulated| Customer
    IW -.->|prompts, optional| AI[Azure AI Foundry<br/>chat model, e.g. gpt-oss]
    IW -.->|later, by configuration| Azure[(Azure AI Search)]
```

### 8.2 Containers (complete system)

```mermaid
flowchart TB
    subgraph Browser
        FE[React SPA :5173<br/>+ smart search bar, Q&A panel]
    end
    FE -->|HTTPS JSON /api/v1/*| GW[api-gateway :8000<br/>+ route /api/v1/search, bucket ai]

    GW --> AUTH[auth-service :8001]
    GW --> CAT[catalogue-service :8002<br/>+ brochures, richer features]
    GW --> PA[policy-analyzer-service :8003]
    GW --> VS[vehicle-status-service :8004<br/>Flask]
    GW --> CA[coverage-advisor-service :8005]
    GW --> ORD[order-service :8006]
    GW --> PAY[payment-service :8007]
    GW --> NOTI[notification-service :8008<br/>Flask]
    GW --> PS[policy-search-service :8009<br/>NEW: RAG search and Q&A]

    ORD -->|get product + price| CAT
    ORD -->|create payment intent| PAY
    PAY -->|signed webhook| ORD
    CA -->|matching products| CAT
    PS -->|brochures and facts, ingestion| CAT
    AUTH -.->|welcome email| NOTI
    ORD -.->|policy issued| NOTI
    PAY -.->|receipt| NOTI

    PS -.->|chat, optional| LLM[Azure AI Foundry<br/>OpenAI-compatible /v1]
    PS --- IDX[(data/: brochures.json<br/>+ Chroma vectors,<br/>local MiniLM embeddings)]

    AUTH --- DB1[(auth db)]
    CAT --- DB2[(catalogue db<br/>+ brochures)]
    PA --- DB3[(analyzer db)]
    VS --- DB4[(vehicle db)]
    CA --- DB5[(advisor db)]
    ORD --- DB6[(order db)]
    PAY --- DB7[(payment db)]
    NOTI --- DB8[(notification db)]
    GW --- RD[(Redis<br/>rate limits, search cache)]
```

### 8.3 What changes, service by service

| Component | Change | Why |
|---|---|---|
| **policy-search-service** *(new, port 8009)* | Query understanding, facts-first ranking with Chroma relevance, grounded explanations, follow-up Q&A, ingestion. Ports and adapters for chat model, embedder and vector store. | Isolates slow, CPU-heavy, failure-prone AI work. Owns derived data (the index). |
| **catalogue-service** | A **brochure generator** (`app/domain/brochure.py`): stored features plus richer details derived deterministically from the slug (OPD, day-care, AYUSH, sub-limits, maternity details, more motor add-ons); no schema change. Endpoints `GET /products/{slug}/brochure` and internal `GET /internal/catalogue/brochures` with content hashes. | The single owner of product facts. Brochures generated from the same data can't contradict the comparison table. |
| **api-gateway** | Route `/api/v1/search` (PUBLIC) with a new rate-limit bucket `ai` (30/min) and a 60 s upstream timeout. | Model calls are expensive; abuse must be bounded. |
| **frontend** | A `/smart-search` page ("Smart search" in the menu) with "We understood" chips and result cards with reasons and quoted evidence; an "Ask about this policy" panel on product pages. | The user-facing feature. |
| **Azure AI Foundry** *(external, optional)* | Chat model reached with the owner's key from `.env` (`AZURE_FOUNDRY_*`). | Better query understanding and wording; never required. |
| order, payment, notification, auth, analyzer, vehicle, advisor | **No change.** Buying a recommended policy reuses the existing buy flow. | Smart search only *finds* policies; it never sells. |

Unchanged rules: database per service (the search service never reads the catalogue DB),
internal key on every `/api/v1` route, error envelope, timeouts on every call, money in
paise, graceful degradation (rule 4a: without the model, search falls back to rules and
templates), and PowerShell for everything people type.

### 8.4 Key flows (new)

```mermaid
sequenceDiagram
    participant U as Browser
    participant G as Gateway
    participant P as policy-search
    participant C as catalogue
    participant M as Model runtime
    Note over P,C: Ingestion (seed, reindex, or content hash changed)
    P->>C: GET /internal/catalogue/brochures (internal key)
    C-->>P: brochures + structured facts + content hashes
    P->>M: embed new or changed chunks
    P->>P: upsert into the index
    Note over U,M: Search
    U->>G: POST /api/v1/search/policies {query}
    G->>P: forward
    P->>P: parse intent (rules), optional model JSON intent
    P->>M: embed query
    P->>P: hybrid search with filters, check requirements on facts, rank
    P-->>U: interpretation + results + reasons with quoted brochure lines
    Note over U,M: Follow-up question
    U->>G: POST /api/v1/search/ask {product_slug, question}
    G->>P: forward
    P->>P: retrieve this product's passages
    P->>M: answer only from the passages, with citations
    P->>P: verify citations, else extractive fallback
    P-->>U: answer + quoted lines
```

### 8.5 Deployment views (target)

| Environment | Model | Index | Cost |
|---|---|---|---|
| Local, PowerShell (`run-all.ps1`) | Azure AI Foundry if `.env` has the key, else none | Chroma + JSON in `services/policy-search-service/data/` | Foundry tokens only |
| Docker Compose *(not wired yet)* | same | a named volume | Foundry tokens only |
| CI (GitHub Actions) | none: fake model + hashing embedder | in memory | ₹0 |
| Azure (later) | Azure AI Foundry deployments (chat + embeddings) | Azure AI Search | pay-as-you-go, chosen later |

Switching is configuration only: `LLM_PROVIDER`, `EMBEDDING_PROVIDER`, `SEARCH_BACKEND` and
their endpoint variables (smart-search architecture §5 and §12).

### 8.6 New risks and how the design handles them

| Risk | Mitigation |
|---|---|
| The model invents a benefit (hallucination) | Requirements are checked on structured facts; every model claim must cite a brochure line that is verified verbatim; otherwise a template is used. |
| CPU-only inference is slow | Search works without the model; one batched summary call with a time budget; Q&A shows progress; caching. |
| The model runtime isn't running | Circuit breaker, then degraded mode (rules, templates, extractive answers) with a visible badge. `/ready` stays green. |
| Prompt injection via document text | Context is delimited data; no tools; output verified and escaped; brochures are our own generated text. |
| Personal details in queries | Raw queries are never logged or stored; local mode sends nothing off the machine. |
| Index drifts from the catalogue | Content hashes per product; incremental re-index; the embedder `model_id` is pinned in the index. |
| Vendor lock-in | Three narrow interfaces; plain HTTP adapters; the index schema maps 1:1 to Azure AI Search. |
