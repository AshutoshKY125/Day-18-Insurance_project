# CLAUDE.md — InsureWise (Insurance Microservices Platform)

This file is the **source of truth for how this project is built**. Claude (and any human
contributor) must read it before changing code. If a rule here conflicts with a habit, this
file wins. If this file is wrong or outdated, fix this file in the same change.

---

## 1. What we are building

**InsureWise** is a consumer insurance platform for the Indian market (₹ INR, IRDAI
terminology, Indian vehicle registration numbers like `MH12AB1234`). It is a **learning
project built to production conventions**: the owner is studying every file, so clarity
beats cleverness.

### User-facing features

| # | Feature | Login needed? | Owning service |
|---|---------|---------------|----------------|
| A | Upload a health/motor policy PDF → extract the critical "hidden" clauses (waiting periods, co-pay, sub-limits, exclusions, deductibles, room-rent caps, depreciation, claim deadlines…) into a scannable dashboard | No (history saved if logged in) | `policy-analyzer-service` |
| B | Check a car/bike's insurance status by registration number | **No** | `vehicle-status-service` |
| C | Guided "how much insurance do I actually need?" planner for young professionals — plain language, no sales jargon | No | `coverage-advisor-service` |
| D | View, compare and buy policies | Browse: no · Buy: yes | `catalogue-service` + `order-service` + `payment-service` |
| E | Sign up / log in | — | `auth-service` |
| F | Emails/SMS for welcome, purchase, payment receipts | — | `notification-service` |
| G | Single entry point for the frontend | — | `api-gateway` |
| I | Claims: customer submits story, details and proof PDFs; gpt-4.1 recommends approve/reject with confidence, cited reasons, doubts and risks; a claims officer decides on the validator dashboard | Yes (decision: **admin role**) | `claims-service` (+ order-service internal policy facts) |
| J | e-KYC onboarding: details, ID photo, live webcam selfie with a random gesture; gpt-4.1 Vision reads the images (via 10-minute SAS links), code cross-validates and decides verified / rejected / manual review; admin review queue; audit log | Yes (review: **admin role**) | `kyc-service` |
| H | Admin back office: dashboard (users, orders, premium, payments), all orders and payments, cancel/refund with the customer rules | **admin role** | gateway (`AuthMode.ADMIN`) + `auth`/`order`/`payment` `/admin` routers (`insurewise_common.fastapi_support.admin_user_dependency`) |

---

## 2. Decisions already made (do not re-litigate without the owner)

| Topic | Decision | Why |
|-------|----------|-----|
| AI for clause extraction | **Offline rule engine only** (keyword + regex + section heuristics, scored by severity). No LLM, no API key. | Owner's choice: free, deterministic, explainable. Engine sits behind an `Extractor` interface so an LLM could be plugged in later. |
| AI for smart policy search | RAG in a separate `policy-search-service`: requirements checked on structured brochure **facts**; LLM from **Azure AI Foundry** (OpenAI-compatible `/v1`, `AZURE_FOUNDRY_*` in `.env`) used only for query understanding, summaries and follow-up answers, every claim verified against cited brochure lines. Vectors in local **Chroma**; embeddings from local MiniLM (ONNX) unless a Foundry embedding model is configured. Works fully without the model (`mode: "basic"`). Ports for chat model, embedder and vector store; Azure AI Search adapter planned. | Owner has a Foundry key; everything else local and free; Azure-ready. ADR 0016–0018. Does NOT change the clause-extraction decision above. |
| Databases | **Database-per-service.** SQLite files for local PowerShell runs; PostgreSQL (+ Redis) when running via `docker compose`. Switched only by `DATABASE_URL`. | Zero-setup local dev, production-like in Docker. |
| Study document | Final deliverable is a **PDF**, built from Markdown chapters in `docs/study/`. | Owner's choice. |
| Pace | **Phase by phase.** Stop for owner review at the end of every phase (see §10). | Owner is learning; review gates prevent large unreviewed changes. |
| Market | India: INR, IRDAI terms, Motor Vehicles Act (third-party cover mandatory). **GST:** 18% on motor premiums; individual health and life (term) policies are GST-exempt since 22 Sep 2025. Tax rates live only in `catalogue-service/app/services/pricing.py::GST_RATE_BPS`. Calendar-date rules ("valid today?") use the **Indian date** (`insurewise_common.clock.today_ist`). | Realistic domain rules. All insurer and product names are fictional. |
| Data | All data is **synthetic** (Faker + hand-written rules). Never use real people's data. | Owner has no data; privacy. |
| AI for claims | `claims-service`: deterministic rule checks first, then ONE gpt-4.1 call (Azure AI Foundry, strict JSON schema, temperature 0) that must cite every point; code verifies each quote and adjusts the confidence. **The AI recommends, a human decides**: the claim always waits for an admin's APPROVE/REJECT. Model off/down → rules-only assessment. Customers never see the AI's working paper. | Owner's feature; human in the loop for money and health data. ADR 0020. |
| AI for e-KYC | `kyc-service`: ONE gpt-4.1 vision call reports what the images show (strict JSON); **code decides**: objective failures reject, judgement calls (face, gesture, real person, tampering, duplicates) go to **manual review**, all-pass verifies. Liveness gesture is checked **blind** (the model is not told which gesture was asked). ID numbers stored masked + HMAC; images re-encoded (EXIF stripped), private, model reads them via 10-minute SAS links. | Identity data is the most sensitive data we hold. ADR 0021. |
| Guardrails | **AI**: every text that reaches a model goes through `insurewise_common.ai_guardrails` (prompt-injection screening, PII redaction in and out, untrusted-content fencing); search refuses injections, claims flag + cap, e-KYC refuses in typed fields. **Admin**: personal contact data masked by default; reveal needs an `X-Access-Reason` (logged); the gateway writes every admin request to an append-only access log; no one decides their own claim/KYC. | Owner's feature; DPDP Act, least privilege, separation of duties. ADR 0022, `docs/guardrails/README.md`. |
| File storage | **Azure Blob Storage** behind `insurewise_common.blob.BlobStore`; local default is the **Azurite** emulator (`UseDevelopmentStorage=true`, started by `run-all.ps1`, an `azurite` container in Docker). Used for PDFs users opt in to keep (analyzer) and policy certificates (orders). Files are served only through our authenticated APIs. Optional: off/down degrades gracefully. | Owner has a storage account; Azure-ready, free locally. ADR 0019. |
| Git | Repo is pushed to GitHub by the owner at the end. Claude commits only when asked. | Owner's choice. |

---

## 3. Tech stack

| Layer | Choice | Notes |
|-------|--------|-------|
| Language (backend) | Python **3.12+** (dev machine runs 3.14) | Full type hints everywhere. |
| API framework | **FastAPI** for most services; **Flask** for `vehicle-status-service` and `notification-service` | Owner wants to learn both. FastAPI = async + automatic OpenAPI; Flask = classic app-factory + blueprints. |
| Validation | Pydantic v2 (in both FastAPI and Flask) | One validation library to learn. |
| Config | `pydantic-settings`. Each service reads the repo-root `.env` (shared secrets) and then its own `services/<name>/.env` (service values win). Real environment variables override both. Paths are resolved from `config.py`'s location, not the current directory. | 12-factor config. `setup.ps1` generates the root `.env` with random secrets. |
| ORM / migrations | SQLAlchemy 2.0 (typed `Mapped[...]` style) + Alembic | Works with SQLite and Postgres. |
| Auth | JWT (PyJWT, HS256 locally), passwords hashed with Argon2id (`pwdlib`) | Gateway validates tokens; services trust the gateway's `X-User-Id` header only with a valid internal key. Every service's `/api/v1` routes require `X-Internal-Key`. Token contract: ADR 0008 + `services/auth-service/README.md`. |
| Service-to-service HTTP | `httpx` with timeouts + retries | Never call another service without a timeout. |
| PDF reading | `pypdf` | Pure Python, no system deps. |
| File storage | `azure-storage-blob` (analyzer, order; shared lib `[blob]` extra), Azurite 3.37 (npm, `scripts/azurite/`; Docker image) | ADR 0019. |
| Sample PDF generation | `reportlab` | Creates realistic dummy policy documents; also renders policy certificates in order-service (runtime dependency there). |
| Study PDF | `scripts/build_study_pdf.py`: `markdown` + `pygments` → HTML, `mermaid` (npm) draws diagrams, headless **Edge/Chrome** prints via the DevTools Protocol (`websocket-client`), `pypdf` reads bookmarks for contents page numbers | Own venv + `package.json` in `scripts/study_pdf/`. ADR 0015. |
| CI | GitHub Actions (`.github/workflows/ci.yml`): `setup.ps1` + `test-all.ps1` on `windows-latest` under Windows PowerShell 5.1; Docker stack + `check-docker.ps1` on `ubuntu-latest` (pwsh) | Same commands as on the owner's machine. ADR 0015. |
| e-KYC | `pillow` (image validation, re-encode, quality metrics), `openai` SDK → gpt-4.1 vision, SAS links from `azure-storage-blob`; browser `getUserMedia` for the selfie | Only in `kyc-service`. ADR 0021. |
| Claims AI | `openai` SDK → Azure AI Foundry gpt-4.1 (`response_format=json_schema`), `pypdf` text per page, `reportlab` (dev) for fake proofs | Only in `claims-service`. ADR 0020. |
| Smart search (RAG) | `chromadb` (local vector store; bundles `onnxruntime` + all-MiniLM-L6-v2 embeddings), `openai` SDK pointed at Azure AI Foundry | Only in `policy-search-service`. ADR 0016–0017. |
| Dummy data | `Faker` (locale `en_IN`), fixed random seed | Reproducible. |
| Frontend | **React 18 + Vite**, JavaScript (JSX), plain **CSS Modules**, `react-router-dom` | Stack is React/HTML/CSS — no TypeScript, no CSS framework. |
| Tests | `pytest`, `pytest-cov`, FastAPI `TestClient` (needs `httpx2`), Flask test client, `respx` to fake HTTP upstreams; frontend: Vitest + React Testing Library + `user-event` + `jest-dom` on `jsdom`, coverage via `@vitest/coverage-v8` | `scripts/smoke-test.ps1` checks the live system end to end. Frontend dev tooling: ADR 0013. |
| Shared DB helpers | `insurewise_common.db`: `build_engine` (SQLite pragmas / Postgres pre-ping), `UTCDateTime`, `utcnow()` | Install with the `[db]` extra. Never use naive datetimes. |
| Lint / format | `ruff` (lint + format) for Python; ESLint 9 (+ `react`, `react-hooks`, `react-refresh`, **`jsx-a11y`** plugins) + Prettier for JS | `npm run lint` allows 0 warnings. |
| Containers | One multi-stage `Dockerfile` per service (built from the repo root, non-root user, exact base-image versions) + root `docker-compose.yml`: Postgres 17 (one database + one login role per service), Redis 8, nginx for the frontend | ADR 0014. Postgres driver `psycopg[binary]`; Flask under `gunicorn`; gateway counters in Redis (`redis`, tests use `fakeredis` + `lupa`). |
| Shell | **Windows PowerShell 5.1** — every command in docs must be PowerShell | No bash-only instructions. |

---

## 4. Architecture

```
                ┌──────────────────────────┐
  Browser ───▶  │ frontend (React, :5173)  │
                └────────────┬─────────────┘
                             │  /api/v1/*
                ┌────────────▼─────────────┐
                │ api-gateway (FastAPI,:8000)│  JWT check, routing, CORS,
                └─┬───┬───┬───┬───┬───┬───┬┘  rate limit, request-id
                  │   │   │   │   │   │   │
   auth :8001 ◀───┘   │   │   │   │   │   └──▶ order :8006 ──▶ payment :8007
   catalogue :8002 ◀──┘   │   │   │   │              │              │
   policy-analyzer :8003 ◀┘   │   │   └──▶ coverage-advisor :8005   │
   vehicle-status :8004 ◀─────┘   │                  │              │
                                  │                  ▼              ▼
                                  └────────────▶ notification :8008 (Flask)
```

### Service registry (ports are fixed — never reuse one)

| Service | Dir | Framework | Port | DB | Responsibility |
|---------|-----|-----------|------|----|----------------|
| API Gateway | `services/api-gateway` | FastAPI | 8000 | none | Only public backend entry. Routes `/api/v1/<service>/…`, verifies JWT, adds `X-Request-ID`, `X-User-Id`, `X-Internal-Key`; CORS; simple rate limit. |
| Auth | `services/auth-service` | FastAPI | 8001 | `auth.db` | Register, login, refresh, `/me`. Issues JWTs. |
| Catalogue | `services/catalogue-service` | FastAPI | 8002 | `catalogue.db` | Insurers, products (health/motor/term/life), features, filters, side-by-side compare. Read-heavy. |
| Policy Analyzer | `services/policy-analyzer-service` | FastAPI | 8003 | `analyzer.db` | PDF upload → text → clause rules → scored report. **CPU-heavy, isolated on purpose.** |
| Vehicle Status | `services/vehicle-status-service` | **Flask** | 8004 | `vehicle.db` | Public lookup by registration number → insurer, policy type, expiry, status (active/expiring/expired). |
| Coverage Advisor | `services/coverage-advisor-service` | FastAPI | 8005 | `advisor.db` | Questionnaire → recommended term-life cover, health cover, top-up, motor add-ons, with plain-language reasoning. Stateless maths + saved plans. |
| Order | `services/order-service` | FastAPI | 8006 | `order.db` | Quote → proposal → order → issued policy. Owns the purchase state machine. |
| Payment | `services/payment-service` | FastAPI | 8007 | `payment.db` | **Mock** payment gateway: create intent, confirm/fail, signed webhook back to order-service, refunds. Never handles real card data. |
| Claims | `services/claims-service` | FastAPI | 8010 | `claims.db` | Claims: form spec, proof PDFs (blob storage), rule checks, AI assessment with verified citations, officer decision. Design: `docs/claims/README.md`. |
| KYC | `services/kyc-service` | FastAPI | 8011 | `kyc.db` | e-KYC: details, ID + selfie images (blob), vision checks, decision rules, review queue, audit log. Design: `docs/kyc/README.md`. |
| Notification | `services/notification-service` | **Flask** | 8008 | `notification.db` | Email/SMS via Jinja2 templates. Local mode writes to DB + `outbox/` folder instead of sending. |
| Frontend | `frontend` | React+Vite | 5173 | — | All UI. Talks **only** to the gateway. |
| Policy Search | `services/policy-search-service` | FastAPI | 8009 | none: derived index in `data/` (`brochures.json` + Chroma; git-ignored, rebuilt from catalogue) | Natural-language policy search, "why this matches" with brochure evidence, follow-up Q&A. Design: `docs/smart-search/architecture.md`. |

### Communication rules
1. The frontend calls **only** the gateway (`VITE_API_BASE_URL=http://localhost:8000/api/v1`).
2. Services call each other directly over HTTP using URLs from config (e.g. `PAYMENT_SERVICE_URL`),
   sending `X-Internal-Key` and propagating `X-Request-ID`.
3. Every inter-service call has a timeout (default 5 s) and at most 2 retries for idempotent requests.
4. Notifications are **fire-and-forget**: a failure to notify must never fail a purchase.
4a. Optional enrichments degrade gracefully: if a dependency only *adds* to a response
   (e.g. advisor → catalogue product suggestions), return the core result with a note
   instead of an error, under one overall time budget, behind a `CircuitBreaker`
   (`insurewise_common.circuit_breaker`). `/ready` checks only the service's OWN
   dependencies (its database), never other services.
4b. Clients for other services live in `app/clients/` and quote/fan out with
   `asyncio.gather(..., return_exceptions=True)` so one failure doesn't cancel the rest.
5. A service **never** reads another service's database. Data crosses boundaries only via APIs.
6. Money events are DURABLE: payment-service writes each event to a **transactional outbox**
   in the same commit as the status change, delivers it as an **HMAC-signed webhook**
   (`insurewise_common.webhooks`), retries with backoff, and claims each delivery with a
   lease. Receivers de-duplicate by event id. Every money-moving write requires an
   `Idempotency-Key`. Workflow state changes go through an explicit state machine (one
   transition table) with optimistic locking.
7. Future upgrade (documented, not built): replace the remaining fire-and-forget HTTP
   (notifications) with a message broker (Redis Streams / RabbitMQ).

---

## 5. Repository layout

```
.
├── CLAUDE.md                  ← this file
├── SKILLS.md                  ← knowledge map + index of repeatable workflows
├── README.md                  ← how to run (PowerShell)
├── .gitignore  .gitattributes  .editorconfig  .env.example
├── ruff.toml                  ← ONE lint/format config for all Python code (found by walking up)
├── docker-compose.yml
├── .claude/skills/<name>/SKILL.md   ← Claude Code skills (procedures)
├── libs/
│   └── insurewise-common/     ← tiny shared package (see its README for the module list)
├── services/
│   └── <service-name>/        ← one folder per microservice (layout in §6)
├── frontend/
├── scripts/
│   ├── _common.ps1            ← service list (name/port/framework/seed order) used by every script
│   ├── setup.ps1  run-all.ps1  stop-all.ps1  status.ps1  test-all.ps1  seed-all.ps1
│   ├── smoke-test.ps1         ← end-to-end checks against RUNNING services (grows each phase)
│   ├── check-docker.ps1       ← quick check of the compose stack (PS 5.1 and PS 7; used by CI)
│   ├── build-study-pdf.ps1    ← builds docs/InsureWise-Study-Guide.pdf (tools in study_pdf/)
│   ├── export-openapi.ps1     ← writes docs/api/<service>.json
│   └── *.py                   ← Python helpers (transaction seed, study PDF builder, OpenAPI export)
├── docker/                    ← container entrypoint + Postgres init script (POSIX sh, LF)
├── .github/workflows/ci.yml   ← CI (see §3)
├── data/
│   ├── fixtures/              ← shared, hand-written seed inputs (e.g. insurers.json) read by several seeds
│   └── sample-policies/       ← generated dummy policy PDFs (git-ignored; regenerate with script)
└── docs/
    ├── architecture.md
    ├── adr/                   ← Architecture Decision Records (NNNN-title.md)
    ├── api/                   ← exported OpenAPI specs
    ├── smart-search/          ← design + plan of the smart search (RAG) feature (phases 10–14)
    └── study/                 ← chapters of the study document (Markdown → PDF)
```

---

## 6. Service layout (every Python service looks the same)

```
services/<name>/
├── app/
│   ├── __init__.py
│   ├── main.py           # FastAPI: create_app(); Flask: create_app() app factory
│   ├── config.py         # Settings(BaseSettings) — the ONLY place env vars are read
│   ├── database.py       # engine, SessionLocal, Base, get_db dependency
│   ├── models.py         # SQLAlchemy ORM models (tables)
│   ├── schemas.py        # Pydantic request/response models (API contract)
│   ├── api/              # routers (FastAPI) or blueprints (Flask) — HTTP only, thin
│   │   └── v1/...
│   ├── services/         # business logic — no HTTP objects here, easy to unit test
│   ├── repositories/     # DB queries (optional for tiny services)
│   ├── clients/          # httpx clients for other services
│   └── seed.py           # dummy-data generator for THIS service's DB
├── alembic/  alembic.ini # migrations
├── tests/
│   ├── conftest.py
│   ├── unit/
│   └── integration/
├── requirements.txt      # pinned runtime deps
├── requirements-dev.txt  # -r requirements.txt + pytest, ruff…
├── Dockerfile
├── .env.example
└── README.md             # purpose, endpoints, how to run/test this service alone
```

Layering rule: **api → services → repositories → models**. Routers never contain business
logic; business logic never imports FastAPI/Flask request objects.

---

## 7. Coding standards

### Python
- Type hints on every function signature; `from __future__ import annotations` not needed (3.12+).
- Docstrings (Google style) on every public module, class and function — explain **why**, not just what.
- `ruff check` and `ruff format` must pass. Line length 100.
- No `print()` in services — use the shared structured logger (JSON logs with `request_id`).
- No bare `except:`. Catch specific exceptions; convert domain errors to HTTP errors in one place.
- Money is stored as **integer paise** (`premium_paise: int`) — never floats for money.
- Dates/times are timezone-aware UTC in storage; convert to IST only for display.
- Constants and magic numbers live in named constants or config, not inline.

### API conventions
- Base path `/api/v1/...` inside every service; gateway exposes `/api/v1/<service>/...`.
- JSON, `snake_case` fields.
- Every service exposes `GET /health` (liveness) and `GET /ready` (DB reachable).
- Error envelope everywhere:
  ```json
  { "error": { "code": "POLICY_NOT_FOUND", "message": "Human readable", "details": {} , "request_id": "…" } }
  ```
- List endpoints paginate with `?page=1&page_size=20` and return `{ "items": [...], "total": n, "page": 1, "page_size": 20 }`.
- Correct status codes: 201 create, 204 no content, 400/422 validation, 401 unauthenticated,
  403 forbidden, 404 missing, 409 conflict, 429 rate-limited, 503 dependency down.
- Writes that may be retried (payments, orders) accept an `Idempotency-Key` header.

### Security
- Secrets only from environment. Commit `.env.example`, never `.env`.
- Passwords: Argon2 via `pwdlib`. JWT access token 15 min, refresh token 7 days.
- Validate uploads: PDF only (magic bytes `%PDF`), max 10 MB, never execute or store with user-given filename
  (blob names are built from our own ids, e.g. `analyses/<uuid>.pdf`). Store an upload only with the
  user's opt-in, and delete it with the record it belongs to. Containers are private.
- Mask PII in logs (email → `a***@domain`, phone → last 4 digits) **and in admin views**; unmasked
  contact data only through a reveal endpoint that requires `access_reason` (ADR 0022).
- Text sent to an LLM goes through `ai_guardrails` (`scan_injection`, `redact_pii`, `fence`).
- Admin decisions on a customer's case call `forbid_self_decision`.
- Payment service is a mock — it must never accept or store real card numbers.

### Frontend
- Function components + hooks only (sole exception: `ErrorBoundary`, which React requires to be
  a class). One exported component per file, `PascalCase.jsx` + `PascalCase.module.css`; small
  private helpers may live beside it. Non-component helpers go in `src/utils/` (hot reload).
- All API calls go through `src/api/client.js` (base URL, auth header, error normalisation,
  timeouts, single-flight token refresh). One thin module per service in `src/api/`, pinned by
  `api/endpoints.test.js`.
- Access token in memory only; refresh token in `sessionStorage` (ADR 0013). Never
  `localStorage` for anything sensitive (the only value there is the light/dark theme choice),
  never `dangerouslySetInnerHTML`.
- Theme: colours are CSS variables in `styles/global.css` (light default, dark via
  `data-theme="dark"` or the system setting); `public/theme-init.js` applies a saved choice before
  the first paint. Use tokens, never hard-coded colours.
- Money: accept rupees as text, convert with `utils/money.js::rupeesToPaise` (string maths,
  never `Number(x) * 100`); send paise. Dates display in IST (`utils/dates.js`).
- The client never sends prices. Client-side rules only mirror server rules for fast feedback.
- Test fixtures must be copied from REAL API responses (a hand-written fixture hid a bug).
- Pages in `src/pages/`, reusable pieces in `src/components/`, auth state in `src/context/`.
- Accessible by default: semantic HTML, labels on inputs, keyboard-navigable, colour is never the only signal.
- Responsive down to 360 px width.

### Tests
- Every service: unit tests for business logic + integration tests for each endpoint (in-memory SQLite).
- Target ≥ 80 % coverage on `app/services/`.
- Tests must not need other services running — mock HTTP clients (`respx` for httpx).

### Git (when the owner asks for commits)
- Conventional Commits: `feat(auth): add refresh tokens`, `fix(gateway): …`, `docs(study): …`, `test(order): …`, `chore: …`.
- One logical change per commit. Never commit `.env`, `*.db`, `.venv/`, `node_modules/`, `outbox/`, generated PDFs.

---

## 8. Running locally (PowerShell)

Each service has **its own virtual environment** (`services/<name>/.venv`) — real isolation,
exactly like separate deployments.

```powershell
# one-time setup: creates every venv, installs deps, copies .env.example → .env, runs migrations + seeds
.\scripts\setup.ps1

# start everything (each service in its own PowerShell window), check, stop
.\scripts\run-all.ps1
.\scripts\status.ps1
.\scripts\stop-all.ps1

# run all lint + format checks + tests (exit code 1 on any failure)
.\scripts\test-all.ps1

# rebuild dummy data from scratch
.\scripts\seed-all.ps1 -Reset

# orders/payments/emails are created THROUGH the running services (they span 3 databases)
.\scripts\seed-transactions.ps1

# Docker / Postgres mode (Docker Desktop must be running; stop run-all.ps1 first: same ports)
docker compose up --build -d
docker compose ps
.\scripts\smoke-test.ps1          # the same end-to-end checks, against the containers
docker compose down               # add -v to also delete the database volume
```

If script execution is blocked: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

Commands in docs and scripts must work in **Windows PowerShell 5.1**: no `&&`, no `||`,
use `;` and `if ($?) { }`. Use `py`/`python` consistently via the venv path
`.\.venv\Scripts\python.exe`. `.ps1` files must be **ASCII-only** (PS 5.1 misreads
BOM-less UTF-8) and must check `$LASTEXITCODE` after native commands (use `Invoke-Native`
from `_common.ps1`). A new service is registered in `scripts/_common.ps1` only.

Locally, Flask services run with `flask --app app.main run --debug`, because gunicorn does
not run on Windows. In Docker they run under gunicorn. FastAPI services use uvicorn in both.

Docker rules: build context is always the repo root; images run as a non-root user with
read-only code; container entrypoints run `alembic upgrade head` (+ idempotent seed when
`RUN_SEED=true`) and then `exec` the server. Shell scripts that run INSIDE containers are POSIX
`sh` with LF endings (`docker/`); everything people type stays PowerShell. Every new secret
goes into `.env.example` as `change-me…` (`setup.ps1` adds missing keys to an existing `.env`)
and into compose only for the services that need it. Never rewrite text files with
`Get-Content | Set-Content` in PS 5.1 (it corrupts non-ASCII UTF-8 and adds a BOM).

---

## 9. Dummy data

- Each service owns a `seed.py` that fills **its own** database; `scripts/seed-all.ps1` runs them all.
- Fixed seed (`random.seed(42)`, `Faker.seed(42)`) so data is reproducible.
- Volumes (approx): 12 insurers, 60 products, 500 vehicles with policies (mix of active / expiring
  in ≤30 days / expired / uninsured), 50 users (`password = Password@123` for all demo users),
  100 orders with matching payments and emails. These are created by
  `scripts/seed-transactions.ps1` through the running APIs (not by per-service seeds), because
  they must stay consistent across three databases. Idempotency-Keys `seed-order-NNN` make it re-runnable.
- `policy-analyzer-service/app/samples/build.py` (`python -m app.samples.build`, also run by
  the analyzer's seed) creates 10 fictional health + motor policy PDFs in `data/sample-policies/`
  with hidden clauses, plus a `*.expected.json` answer key each. It lives inside the analyzer
  (not `scripts/`) because its tests need it and `reportlab` is an analyzer dev dependency.
  `python -m app.samples.evaluate` measures precision/recall; changes to rules must keep
  `tests/unit/test_engine.py::test_accuracy_on_samples` and `test_phrasings.py` green.

---

## 10. Phases and review gates

Work proceeds in this order. **Stop and ask the owner to review at the end of each phase.**
Each phase also adds/updates its chapter in `docs/study/`.

| Phase | Deliverable |
|-------|-------------|
| 0 | `CLAUDE.md`, `SKILLS.md`, `.claude/skills/` ✅ |
| 1 | Monorepo skeleton: `.gitignore`, `.editorconfig`, `libs/insurewise-common`, `scripts/*.ps1`, `docs/architecture.md`, first ADRs ✅ |
| 2 | `auth-service` + `api-gateway` (login works end-to-end through the gateway) ✅ |
| 3 | `catalogue-service` + `vehicle-status-service` (Flask) + seeds ✅ |
| 4 | `policy-analyzer-service` + sample PDF generator ✅ |
| 5 | `coverage-advisor-service` ✅ |
| 6 | `order-service` + `payment-service` + `notification-service` (Flask) — buy flow end-to-end ✅ |
| 7 | React frontend for all features ✅ |
| 8 | `docker-compose.yml` with Postgres + Redis, Dockerfiles, end-to-end smoke test ✅ |
| 9 | Final study PDF, README polish, GitHub-ready check (owner pushes) ✅ |
| 10 | *Smart search:* brochures generated from catalogue data (catalogue-service) ✅ |
| 11 | *Smart search:* `policy-search-service` core: rules-based understanding, Chroma index, ranking, evidence (works with no model) ✅ |
| 12 | *Smart search:* Azure AI Foundry model: model-assisted intent, verified summaries, follow-up Q&A with verified citations (built; live check pending the owner's key) |
| 13 | *Smart search:* frontend: `/smart-search` page, intent chips, evidence cards, "Ask about this policy" ✅ |
| 14 | *Smart search:* Docker wiring, Azure AI Search adapter, evaluation set, study chapter, PDFs (next) |
| 15 | *Blob storage:* Azure Blob / Azurite behind `BlobStore`; kept policy PDFs (analyzer), policy certificates (orders) ✅ |
| 16 | *Claims:* `claims-service`, claim form + proof PDFs, AI assessment (gpt-4.1) with verified citations, validator dashboard, fake claims (`seed-claims.ps1`) (built; review pending) |
| 17 | *e-KYC:* `kyc-service`, React wizard with webcam selfie + random gesture, gpt-4.1 Vision via SAS links, decision rules, admin review, audit log, drawn fake data (`seed-kyc.ps1`) (built; review pending) |
| 18 | *Guardrails + UI:* AI guardrails (injection, PII, fencing), admin masking/reveal/access log/no self-decisions, minimal light UI with a dark/light toggle (built; review pending) |

Phases 10–14 are detailed in `docs/smart-search/plan.md` (status, what was built, what is next).

A phase is **done** only when: code + tests pass (`ruff`, `pytest`), the service runs from
PowerShell, its README is written, and its study chapter is written.

---

## 11. Study document rules (owner is learning from this)

- For every file created, the matching chapter in `docs/study/` must explain:
  **what the file is for → walk-through of each block/line that is not self-evident → why it is
  done this way → what the alternatives were → concepts the reader needs (with a short primer)**.
- Chapters are numbered to match phases: `docs/study/02-auth-and-gateway.md`, etc.
- Concepts get a primer the first time they appear (e.g. "What is a JWT?", "What is an ORM?",
  "What is CORS?") and are cross-referenced afterwards, not repeated.
- Include diagrams as ASCII or Mermaid; include the exact PowerShell commands used.
- Keep code comments in source files normal and professional — the long explanations belong in
  the study chapters, not in the code.
- `scripts/build_study_pdf.py` compiles all chapters (in order) + full source listings into
  `docs/InsureWise-Study-Guide.pdf`.

---

## 12. Things Claude must not do

- Do not add a new framework, library or service without noting it in this file and an ADR.
- Do not let one service import another service's code or read its database.
- Do not write bash-only commands in docs or scripts.
- Do not store money as float, or secrets in code.
- Do not skip the review gate at the end of a phase.
- Do not commit or push unless the owner asks.
