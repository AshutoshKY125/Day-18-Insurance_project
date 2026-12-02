# InsureWise

**Insurance, explained plainly.** A consumer insurance platform for the Indian market, built
as **nine Python microservices and a React frontend**, written to production conventions as a
learning project, with a study guide of about 600 pages that explains every file.

| Check a vehicle's insurance | Browse and compare policies |
|---|---|
| ![Vehicle check: a car whose policy expires in 11 days](docs/images/vehicle-check.png) | ![Catalogue of health insurance plans with prices and claim settlement ratios](docs/images/catalogue.png) |
| ![Home page with the four features](docs/images/home.png) | ![Side-by-side comparison of three term life plans, best values starred](docs/images/compare.png) |

## What it does

| Feature | Login | Service |
|---------|-------|---------|
| 📄 **Policy decoder:** upload a health or motor policy PDF and see the waiting periods, co-pays, room-rent caps, exclusions and deadlines buried in it, scored by severity, with the exact sentence as evidence | optional (saves history) | policy-analyzer (offline rule engine, no AI API) |
| 🚗 **Vehicle check:** insurance status of any car or bike by registration number (`MH12AB1234`) | no | vehicle-status (Flask) |
| 🧮 **Cover planner:** "how much insurance do I actually need?" for term life, health and motor, in plain language with the maths shown | optional (saves plans) | coverage-advisor |
| 🛒 **Buy a policy:** browse, compare, get a live quote, pay (simulated), get the policy issued and emailed, cancel within the free-look period for a pro-rata refund | to buy | catalogue, order, payment, notification |

All insurers, products, vehicles and people are **fictional**, and payments are **simulated**: no
real money or card data is ever involved.

## Architecture

```mermaid
flowchart LR
    B([Browser]) --> FE[React SPA]
    FE -->|JSON over HTTP| GW[api-gateway<br/>JWT, rate limits, CORS]
    GW --> AUTH[auth]
    GW --> CAT[catalogue]
    GW --> PA[policy-analyzer]
    GW --> VS[vehicle-status]
    GW --> CA[coverage-advisor]
    GW --> ORD[order]
    GW --> PAY[payment]
    GW --> NOTI[notification]
    CA --> CAT
    ORD --> CAT
    ORD --> PAY
    PAY -->|signed webhook| ORD
    ORD -.-> NOTI
    PAY -.-> NOTI
```

Each service owns its database (SQLite locally, PostgreSQL in Docker), talks to others only over
HTTP with timeouts, and logs JSON with a request id that follows a request across services.
Details: [docs/architecture.md](docs/architecture.md) and 15
[Architecture Decision Records](docs/adr/).

### Production patterns you can study here

- **Money flows that can't lose or double-charge:** idempotency keys, an explicit order state
  machine, server-side pricing, HMAC-signed webhooks, a transactional outbox with leases and
  retries, idempotent consumers, optimistic locking ([ADR 0012](docs/adr/0012-purchase-flow-reliability.md)).
- **Security:** Argon2id passwords, short-lived JWTs with rotating refresh tokens and reuse
  detection, an internal service key, PII-masked logs, safe PDF uploads, a Content-Security-
  Policy, non-root containers, one PostgreSQL login per service.
- **Resilience:** circuit breakers and graceful degradation, backpressure for CPU-heavy work,
  Redis-backed rate limits that fall back to local buckets when Redis is down.
- **Frontend:** one API client with timeouts and single-flight token refresh, exact rupee/paise
  arithmetic, accessibility enforced by lint (jsx-a11y), responsive down to 360 px.
- **Quality:** 719 automated tests (605 pytest, 114 Vitest + Testing Library), a 70-check
  end-to-end smoke test, ruff, ESLint, Prettier, GitHub Actions CI.

## Tech stack

Python 3.12+ · FastAPI · Flask · Pydantic v2 · SQLAlchemy 2 + Alembic · httpx · pypdf ·
React 18 + Vite · CSS Modules · React Router · PostgreSQL 17 · Redis 8 · nginx · Docker Compose ·
pytest · Vitest · ruff · ESLint · Prettier · GitHub Actions. All commands are **Windows
PowerShell**.

## Quick start (Windows PowerShell, from the repo root)

Prerequisites: Python **3.12+** (`py -3 --version`), Node.js **20+**, Git. Docker Desktop is
optional (only for the Docker mode). Clone into a **short path** (under about 110 characters,
e.g. `C:\dev\insurewise`): Python packages nest deeply, and Windows limits paths to 260
characters unless long paths are enabled. If PowerShell refuses to run scripts:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Then:

```powershell
.\scripts\setup.ps1      # venvs, dependencies, .env with random secrets, migrations, demo data
.\scripts\run-all.ps1    # start every service (own window each) and the frontend
```

Open <http://localhost:5173> and log in as **`demo@insurewise.in`** / **`Password@123`**.

```powershell
.\scripts\status.ps1             # what is running
.\scripts\smoke-test.ps1         # 70 end-to-end checks against the running system
.\scripts\seed-transactions.ps1  # 100 demo orders, payments and emails
.\scripts\test-all.ps1           # lint + format check + every test (exit code 1 on failure)
.\scripts\stop-all.ps1           # stop everything
.\scripts\seed-all.ps1 -Reset    # rebuild the demo data from scratch
```

Emails are not really sent: each is written as a `.eml` file to
`services\notification-service\outbox\` and shown in the user's in-app inbox. Sample policy
PDFs to try in the decoder are generated into `data\sample-policies\`.

## Run it in Docker (PostgreSQL + Redis)

Every service in its own container, one PostgreSQL server with a database and a login per
service, Redis for shared rate limits, nginx serving the frontend. Stop the local services
first (same ports).

```powershell
.\scripts\setup.ps1 -SkipSeed -SkipFrontend   # once: creates or updates .env
docker compose up --build -d --wait           # about 1.5 minutes the first time
.\scripts\check-docker.ps1                    # quick check (or smoke-test.ps1 for all 70)
docker compose down                           # stop; add -v to delete the database too
```

Details: [ADR 0014](docs/adr/0014-containers-postgres-redis.md).

## Documentation

| What | Where |
|------|-------|
| **Getting started and testing guide**: every step from an empty machine, then how to use and test each service | [docs/getting-started.md](docs/getting-started.md) · as a 10-page PDF: `.\scripts\build-study-pdf.ps1 -Document docs\getting-started.md` |
| **Study guide**: one chapter per build phase, every file explained, with primers and quizzes | [docs/study/](docs/study/) · build the PDF: `.\scripts\build-study-pdf.ps1` |
| Architecture and the reasons behind each decision | [docs/architecture.md](docs/architecture.md) · [docs/adr/](docs/adr/) |
| API contracts (OpenAPI) | [docs/api/](docs/api/) · regenerate: `.\scripts\export-openapi.ps1` |
| Each component on its own | the `README.md` in each `services/*`, `libs/insurewise-common` and `frontend` |
| Engineering rules and the skills map | [CLAUDE.md](CLAUDE.md) · [SKILLS.md](SKILLS.md) |

## Repository layout

| Path | What lives there |
|------|------------------|
| `services/` | one folder per microservice, all with the same internal layout |
| `libs/insurewise-common/` | small shared library: logging, errors, auth glue, money, HTTP clients, webhooks |
| `frontend/` | React + Vite single-page app |
| `scripts/` | PowerShell automation (setup, run, test, seed, smoke test, PDF, OpenAPI) |
| `docker/`, `docker-compose.yml` | container entrypoint, Postgres init, the compose stack |
| `docs/` | architecture, ADRs, API specs, study chapters, screenshots |
| `data/fixtures/` | hand-written seed inputs shared by several services |
| `.github/workflows/` | CI: tests on Windows, the Docker stack on Linux |
