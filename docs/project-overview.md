# InsureWise — Project Overview

A short tour for a 15-minute presentation: **what** the project is, **which services** it has,
**which technologies** it uses and **why**, and **in which order** it was built.

## 1. What is InsureWise?

InsureWise is a **consumer insurance platform for India** (rupees, IRDAI terms, Indian vehicle
numbers like `MH12AB1234`). It helps ordinary people understand and buy insurance without
sales jargon. It is a **learning project built to production standards**: ten backend
microservices, a React website, Docker, CI and a full test suite.

| # | Feature | What the user gets | Login? |
|---|---------|--------------------|--------|
| 1 | **Policy decoder** | Upload a policy PDF; see the hidden clauses (waiting periods, co-pay, room-rent caps, exclusions) scored by severity, with the exact sentence as proof | No |
| 2 | **Vehicle check** | Type a registration number; see insurer, policy type, expiry and status | No |
| 3 | **Cover planner** | "How much insurance do I need?" for term life, health and motor, in plain language | No |
| 4 | **Browse, compare, buy** | 60 policies from 12 insurers, side-by-side comparison, live quote, simulated payment, issued policy, refunds | To buy |
| 5 | **Smart search (AI)** | Describe your need in plain English; each result explains why it matches, quoting the brochure; ask follow-up questions | No |
| 6 | **Account and inbox** | Sign up, log in, orders, saved plans, e-mails | Yes |

**Important:** all insurers, people, vehicles and payments are **fictional** (synthetic data).
No real money or card data is ever used.

## 2. Architecture at a glance

```mermaid
flowchart LR
    B([Browser]) --> FE[React website :5173]
    FE --> GW[API Gateway :8000]
    GW --> AUTH[auth :8001]
    GW --> CAT[catalogue :8002]
    GW --> PA[policy-analyzer :8003]
    GW --> VS[vehicle-status :8004]
    GW --> CA[coverage-advisor :8005]
    GW --> ORD[order :8006]
    GW --> PAY[payment :8007]
    GW --> NOTI[notification :8008]
    GW --> PS[policy-search :8009]
    ORD --> PAY
    PAY -->|signed webhook| ORD
    ORD -.-> NOTI
    PS --> CAT
    PS -.-> AI[Azure AI Foundry]
```

Four rules shape everything:

1. **The website talks only to the gateway.** The gateway checks logins, limits abuse and
   forwards each request to the service that owns it.
2. **Database per service.** No service reads another's database; data crosses only through APIs.
3. **Every call has a timeout**, and optional extras fail gracefully (the core answer still works).
4. **Money is safe:** idempotency keys, signed webhooks and an outbox mean a payment can never
   be lost or charged twice.

## 3. The services

| Service | Port | Framework | Responsibility | Why it is separate |
|---------|------|-----------|----------------|--------------------|
| **api-gateway** | 8000 | FastAPI | Single entry: JWT check, routing, rate limits, CORS, request ids | One place for security rules |
| **auth** | 8001 | FastAPI | Sign up, log in, refresh tokens, profile | Sensitive data (passwords) isolated |
| **catalogue** | 8002 | FastAPI | Insurers, products, compare, prices (with GST), brochures | Read-heavy; the single owner of product facts |
| **policy-analyzer** | 8003 | FastAPI | PDF upload → text → clause rules → scored report | CPU-heavy; must not slow the others |
| **vehicle-status** | 8004 | **Flask** | Insurance status by registration number | Public lookups; simple, learn Flask |
| **coverage-advisor** | 8005 | FastAPI | Questionnaire → recommended cover with reasons | Pure maths; stateless apart from saved plans |
| **order** | 8006 | FastAPI | Quote → proposal → order → issued policy; cancellations | Owns the purchase state machine |
| **payment** | 8007 | FastAPI | Mock payment gateway, refunds, signed webhooks | Money logic isolated and auditable |
| **notification** | 8008 | **Flask** | E-mail/SMS from templates; inbox | Fire-and-forget; a failure never blocks a purchase |
| **policy-search** | 8009 | FastAPI | AI smart search and Q&A over policy brochures (RAG) | Heavy AI libraries and an external API kept away from core services |
| **frontend** | 5173 | React + Vite | Every screen of the application | Talks only to the gateway |

A small shared library, **insurewise-common**, gives every service the same logging, error
format, health checks, HTTP clients, circuit breaker, webhook signing and money helpers.

## 4. Tech stack and why

| Area | Choice | Why we chose it |
|------|--------|-----------------|
| Backend language | **Python 3.12+** with type hints | Readable, huge ecosystem, ideal for learning and for AI work |
| API framework | **FastAPI** (most services) | Fast, async, automatic validation and interactive API docs (`/docs`) |
| | **Flask** (vehicle-status, notification) | To learn the classic, widely used framework as well |
| Validation | **Pydantic v2** | One way to define and check request/response data everywhere |
| Database access | **SQLAlchemy 2 + Alembic** | Same code on SQLite and PostgreSQL; versioned schema migrations |
| Databases | **SQLite** locally, **PostgreSQL 17** in Docker | Zero setup on a laptop; production-like in containers |
| Cache / limits | **Redis 8** | Rate-limit counters shared by gateway replicas |
| Security | **JWT** (PyJWT), **Argon2id** passwords (pwdlib) | Stateless login tokens; the current best practice for password hashing |
| Service calls | **httpx** with timeouts and retries | Modern HTTP client, sync and async |
| PDFs | **pypdf** (read), **reportlab** (generate samples) | Pure Python, no system installs |
| AI search | **Azure AI Foundry** (gpt-4.1, OpenAI-compatible API), **ChromaDB** vectors, local **MiniLM** embeddings | Strong model from the owner's Azure account; everything else free and local; Azure-ready |
| Frontend | **React 18 + Vite**, CSS Modules, React Router | Popular, fast dev server, plain CSS to learn the basics |
| Tests | **pytest**, **Vitest** + Testing Library | About 750 automated tests across backend and frontend |
| Code quality | **ruff**, **ESLint**, **Prettier** | One style, zero warnings |
| Containers | **Docker** + **docker compose**, nginx | The same system runs anywhere; non-root images |
| CI | **GitHub Actions** | Every push runs lint, tests and a Docker check |
| Data | **Faker** (Indian locale), fixed seed | Realistic, reproducible fake data; no real people |

## 5. Ideas worth highlighting

- **Policy decoder uses rules, not AI.** Keyword, regex and section rules find clauses
  deterministically: free, explainable and testable (measured precision/recall on 10 sample PDFs).
- **Smart search is "facts first".** Whether a policy has "no co-pay" is read from structured
  data. The AI only understands the question and words the answer, and every AI claim is
  checked against the quoted brochure line. Without the AI it still works ("basic" mode).
- **Reliable buying.** An explicit order state machine, idempotency keys, an outbox and signed
  webhooks: retries never double-charge, crashes never lose a payment.
- **Security in depth.** Short-lived tokens with rotating refresh, an internal key between
  services, rate limits, safe PDF uploads, masked personal data in logs.
- **Graceful degradation.** If an optional dependency (catalogue suggestions, the AI) is down,
  users still get the core result with a note.
- **Runs two ways.** PowerShell scripts for local development (`setup.ps1`, `run-all.ps1`) or
  `docker compose up` with PostgreSQL and Redis.

## 6. How the smart search (RAG) works, in five steps

1. **Brochures:** the catalogue generates a brochure for each of the 60 policies from its data;
   every line is numbered and tagged with the facts it states.
2. **Index:** policy-search splits brochures into sections, turns them into vectors (MiniLM)
   and stores them in ChromaDB.
3. **Understand:** rules (plus the AI) turn "parents under 25k, no co-pay" into category,
   plan type, budget and requirements.
4. **Rank and explain:** requirements are checked on facts, vectors add relevance, and each
   reason quotes the exact brochure line.
5. **Answer:** the AI (Azure AI Foundry, gpt-4.1) writes short summaries and answers follow-up
   questions; answers citing a non-existent line or an unsupported number are rejected.

## 7. The order we built it in

The project was built **phase by phase**, with an owner review at the end of each phase.

| Phase | What was built | Why at this point |
|-------|----------------|-------------------|
| 0 | Project rules (`CLAUDE.md`), skills map, decision records | Agree on conventions before writing code |
| 1 | Monorepo skeleton, shared library, PowerShell scripts, architecture docs | The foundation every service reuses |
| 2 | **auth-service + api-gateway** | Login and the single entry point come first; everything else depends on them |
| 3 | **catalogue + vehicle-status** (Flask) + demo data | The data people browse; first Flask service |
| 4 | **policy-analyzer** + sample policy PDFs | The flagship "decode my policy" feature |
| 5 | **coverage-advisor** | Builds on catalogue products for suggestions |
| 6 | **order + payment + notification** (Flask) | The complete, reliable buy flow end to end |
| 7 | **React frontend** for all features | All backends ready, so one consistent UI |
| 8 | **Docker**: Dockerfiles, compose, PostgreSQL, Redis, smoke test | Production-like run of the whole system |
| 9 | Study guide PDF, README, CI on GitHub | Ready to share and learn from |
| 10–13 | **Smart search**: brochures, policy-search service, Azure AI Foundry, search UI | The new AI feature on top of a stable platform |
| 14 | *Next:* Docker wiring for search, Azure AI Search adapter, evaluation set | Planned |

## 8. Running and demoing it

```powershell
.\scripts\setup.ps1        # once: environments, databases, demo data
.\scripts\run-all.ps1      # start all services and the website
.\scripts\smoke-test.ps1   # about 70 end-to-end checks
```

Open <http://localhost:5173> and log in as `demo@insurewise.in` / `Password@123`.

**Suggested demo path:** Vehicle check (`MH12AB1234`) → Policy decoder (upload a sample PDF) →
Cover planner → Smart search ("health insurance for my parents under 25k with no co-pay") →
open a result and ask "Is there a co-payment?" → compare two policies → get a quote and buy.

## 9. Suggested 15-minute talk outline

| Minutes | Topic | Section |
|---------|-------|---------|
| 0–2 | The problem and what InsureWise does | 1 |
| 2–5 | Architecture: gateway, services, database per service | 2, 3 |
| 5–8 | Tech stack and why | 4 |
| 8–10 | Key ideas: rules engine, reliable payments, security | 5 |
| 10–12 | Smart search with AI, facts first | 6 |
| 12–14 | How it was built, phase by phase | 7 |
| 14–15 | Live demo highlight and questions | 8 |
