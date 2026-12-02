# SKILLS.md — InsureWise

This file has two parts:

1. **Knowledge map.** Every skill or concept you need to understand this project, grouped by
   area, with the phase where it first appears and the study chapter that teaches it. Use it
   as your learning checklist.
2. **Workflow skills.** The repeatable procedures used to build the project. Each one is a
   Claude Code skill in `.claude/skills/<name>/SKILL.md`, so Claude follows exactly the same
   steps every time. You can read them as human checklists too.

Legend: 🟢 basic · 🟡 intermediate · 🔴 advanced

---

## Part 1 — Knowledge map

### 1. Foundations
| Skill | Level | Phase | Why it matters here |
|-------|-------|-------|---------------------|
| PowerShell basics: paths, `;` chaining, `$env:`, execution policy, running scripts | 🟢 | 1 | Every command in this project is PowerShell. |
| Git basics: init, add, commit, branch, `.gitignore`, Conventional Commits | 🟢 | 1 | Clean history before pushing to GitHub. |
| HTTP: methods, status codes, headers, JSON, request/response | 🟢 | 2 | Every service talks HTTP. |
| REST API design: resources, versioning (`/api/v1`), pagination, idempotency | 🟡 | 2 | Our API conventions (CLAUDE.md §7). |
| Environment variables and 12-factor config | 🟢 | 1 | `.env`, `pydantic-settings`. |

### 2. Python backend
| Skill | Level | Phase | Why |
|-------|-------|-------|-----|
| Python 3.12+: type hints, dataclasses, enums, `pathlib`, context managers | 🟢 | 1 | Used everywhere. |
| Virtual environments (`venv`) and `pip`, pinned `requirements.txt` | 🟢 | 1 | One venv per service. |
| Packaging a local library (`pyproject.toml`, editable install `pip install -e`) | 🟡 | 1 | `libs/insurewise-common`. |
| `async`/`await` and the event loop | 🟡 | 2 | FastAPI and `httpx.AsyncClient`. |
| FastAPI: routers, dependencies (`Depends`), Pydantic models, OpenAPI docs, middleware, exception handlers | 🟡 | 2 | 7 services. |
| Flask: app factory, blueprints, `before_request`, error handlers, test client | 🟡 | 3 | vehicle-status and notification. |
| Pydantic v2: validation, `BaseSettings`, `model_config`, field validators | 🟡 | 2 | Request/response contracts. |
| SQL fundamentals: tables, keys, joins, indexes, transactions | 🟢 | 2 | All persistence. |
| SQLAlchemy 2.0 ORM (typed `Mapped`), sessions, relationships | 🟡 | 2 | Data layer. |
| Alembic migrations | 🟡 | 2 | Schema changes without losing data. |
| Layered architecture: router → service → repository | 🟡 | 2 | Testable business logic. |
| Structured (JSON) logging, correlation/request IDs | 🟡 | 1 | Tracing one request across services. |

### 3. Security
| Skill | Level | Phase | Why |
|-------|-------|-------|-----|
| Password hashing (Argon2) vs encryption | 🟡 | 2 | auth-service. |
| JWT: structure, signing, expiry, access vs refresh tokens | 🟡 | 2 | Login across services. |
| API gateway pattern, CORS, rate limiting | 🟡 | 2 | api-gateway. |
| Service-to-service trust (internal API key) | 🟡 | 2 | Internal calls. |
| Safe file uploads (type sniffing, size limits, no user filenames) | 🟡 | 4 | Policy PDF upload. |
| Refresh-token rotation and reuse detection; user-enumeration defence | 🔴 | 2 | auth-service sessions. |
| Path traversal and header spoofing at a reverse proxy | 🟡 | 2 | api-gateway route safety. |
| Security response headers (nosniff, framing, CSP, no-store) | 🟢 | 2 | api-gateway. |
| Webhook signatures (HMAC), idempotency keys | 🔴 | 6 | Mock payment flow. |
| OWASP Top 10 awareness, PII masking | 🟡 | all | Market standard. |

### 4. Microservices
| Skill | Level | Phase | Why |
|-------|-------|-------|-----|
| Monolith vs microservices; when to split (load, ownership, failure isolation) | 🟡 | 1 | Why the analyzer is its own service. |
| Database-per-service | 🟡 | 1 | No shared DB. |
| Synchronous HTTP between services: timeouts, retries, failure handling | 🔴 | 5 | advisor → catalogue; later order → payment → notification. |
| Graceful degradation and circuit breakers | 🔴 | 5 | Advisor keeps working when catalogue is down. |
| Async fan-out (`asyncio.gather`, `wait_for`, `return_exceptions`) | 🟡 | 5 | Quoting several products at once. |
| Calling blocking code from async code (`run_in_threadpool`) | 🟡 | 5 | Saving plans from an async endpoint. |
| State machines for business workflows | 🔴 | 6 | Order lifecycle. |
| Health and readiness probes | 🟢 | 2 | `/health`, `/ready`. |
| Reverse proxy mechanics: hop-by-hop headers, X-Forwarded-*, error mapping (502/503/504) | 🟡 | 2 | api-gateway. |
| Rate limiting algorithms (token bucket, fixed/sliding window) | 🟡 | 2 | api-gateway. |
| Transactional outbox, at-least-once delivery, idempotent consumers | 🔴 | 6 | Payment events that can't be lost. |
| Race conditions on shared rows: leases via conditional UPDATE, optimistic locking | 🔴 | 6 | Outbox delivery; order updates. |
| Eventual consistency and message brokers (concept) | 🔴 | 6 | Documented next step for notifications. |
| Templated email: Jinja2, MIME multipart, escaping | 🟡 | 6 | notification-service. |

### 5. Domain: insurance (India)
| Skill | Level | Phase | Why |
|-------|-------|-------|-----|
| Health insurance terms: sum insured, waiting period, pre-existing disease (PED), co-pay, room-rent cap, sub-limits, restoration, no-claim bonus, cashless vs reimbursement | 🟢 | 4 | Analyzer rules, catalogue. |
| Motor insurance: third-party vs comprehensive vs own-damage, IDV, NCB, depreciation, zero-dep, compulsory deductible, add-ons | 🟢 | 3 | Vehicle status, catalogue, analyzer. |
| Term life: income replacement, Human Life Value (HLV), income-multiple method, liabilities | 🟢 | 5 | Coverage advisor maths. |
| Time value of money: inflation, real return, present value of an annuity | 🟡 | 5 | Needs-based life cover calculation. |
| Premium, GST (18% on motor; individual health/life exempt since Sep 2025), policy term vs premium-paying term | 🟢 | 3 | Catalogue pricing and order totals. |
| Rating models: rating factors, age bands, IDV, NCB slabs, third-party tariff | 🟡 | 3 | Catalogue quotes. |
| Choosing a storage shape for varied attributes (columns vs JSON vs EAV) | 🟡 | 3 | Product features (ADR 0009). |
| IRDAI as regulator; Indian registration number format | 🟢 | 3 | Realism. |

### 6. Text processing (policy analyzer)
| Skill | Level | Phase | Why |
|-------|-------|-------|-----|
| Extracting text from PDFs (`pypdf`) and its limits (scanned PDFs need OCR) | 🟡 | 4 | Step 1 of the analyzer. |
| Regular expressions | 🟡 | 4 | Detecting numbers, durations, percentages. |
| Rule engines: rules as data, scoring, severity | 🔴 | 4 | Clause extraction without AI. |
| Measuring extraction quality: precision, recall, answer keys, held-out data, overfitting | 🔴 | 4 | Knowing how good the analyzer really is. |
| Backpressure for CPU-heavy work (semaphores, 503 + Retry-After) | 🟡 | 4 | Analyzer concurrency gate. |
| IDOR and unguessable identifiers | 🟡 | 4 | Saved reports use UUIDs + owner checks. |
| Generating PDFs (`reportlab`) | 🟢 | 4 | Dummy policy documents. |

### 6b. Smart search and RAG (phases 10–14)
| Skill | Level | Phase | Why |
|-------|-------|-------|-----|
| Generating consistent synthetic documents from structured data | 🟡 | 10 | Brochures that can't contradict the catalogue. |
| Text chunking, embeddings and vector similarity | 🟡 | 11 | The semantic half of search. |
| Vector databases: Chroma collections, metadata filters, cosine distance | 🟡 | 11 | Where the vectors live (Azure AI Search later). |
| Ranking: facts first, similarity second | 🔴 | 11 | Requirements decide; vectors only break ties. |
| Parsing intent from natural language: rules first, model second | 🔴 | 11–12 | Budgets, categories and benefits from plain English. |
| Ports and adapters (hexagonal design) for AI providers | 🔴 | 11–14 | Swap Foundry, local embeddings, Chroma or Azure AI Search by env vars. |
| Calling Azure AI Foundry through the OpenAI-compatible API; JSON-only replies; circuit breakers | 🟡 | 12 | Model calls that fail safely. |
| Grounding, citations and verifying model output | 🔴 | 12 | Answers you can trust; no invented benefits. |
| Evaluating RAG: golden sets, oracles, precision@k, groundedness | 🔴 | 11–12 | Measuring quality instead of guessing. |
| Prompt-injection and privacy hygiene for LLM features | 🟡 | 12 | Safe AI features. |

### 7. Frontend
| Skill | Level | Phase | Why |
|-------|-------|-------|-----|
| HTML5 semantics and accessibility basics (labels, landmarks, ARIA only when needed) | 🟢 | 7 | All pages. |
| CSS: box model, flexbox, grid, custom properties, media queries, CSS Modules | 🟢 | 7 | Styling without a framework. |
| Modern JavaScript: modules, `fetch`, promises/async, destructuring | 🟢 | 7 | |
| React: components, props, state, effects, context, controlled forms, React Router | 🟡 | 7 | The UI. |
| Vite: dev server, env variables (`VITE_*`), build | 🟢 | 7 | Tooling. |
| Auth in an SPA: storing tokens, attaching headers, refresh | 🟡 | 7 | Login flow. |
| One API client: timeouts (`AbortController`), error normalisation, single-flight refresh | 🔴 | 7 | `src/api/client.js`. |
| Accessibility in practice: labels, ARIA, focus management, colour + text, jsx-a11y linting | 🟡 | 7 | Every component. |
| Idempotency keys and polling from the browser (ambiguous vs definite failures) | 🔴 | 7 | Checkout and payment. |
| Testing UIs like a user: React Testing Library, user-event, jsdom, mocks vs contract tests | 🟡 | 7 | 114 frontend tests. |
| Responsive CSS checked by measurement (scrollWidth at 360 px), containing blocks | 🟡 | 7 | Layout bugs found live. |

### 8. Quality and delivery
| Skill | Level | Phase | Why |
|-------|-------|-------|-----|
| pytest: fixtures, parametrize, coverage; mocking HTTP with `respx` | 🟡 | 2 | Tests for every service. |
| Vitest + React Testing Library | 🟡 | 7 | Frontend tests. |
| Linting/formatting (`ruff`, ESLint, Prettier) | 🟢 | 1 | Consistent code. |
| Docker: images, Dockerfile layers, `docker compose`, networks, volumes | 🟡 | 8 | Production-like run. |
| PostgreSQL basics vs SQLite | 🟢 | 8 | Same code, two databases. |
| Multi-stage builds, layer caching, non-root images, `.dockerignore` | 🟡 | 8 | Small, safe images. |
| Compose: healthchecks, `depends_on` conditions, service DNS, volumes, `${VAR:?}` | 🟡 | 8 | One-command system. |
| Database roles and least privilege (role per service, REVOKE CONNECT) | 🟡 | 8 | Isolation enforced by Postgres. |
| Distributed rate limiting with Redis + Lua; failing open vs closed | 🔴 | 8 | Gateway replicas share counters. |
| nginx for SPAs: fallback routing, cache headers, Content-Security-Policy | 🟡 | 8 | Frontend image. |
| Faker and reproducible synthetic data | 🟢 | 3 | Dummy data. |
| Architecture Decision Records (ADRs) | 🟢 | 1 | Recording why. |
| CI concepts (GitHub Actions running lint + tests) | 🟡 | 9 | GitHub-ready repo. |
| Driving a headless browser (DevTools Protocol), print CSS, PDF bookmarks | 🟡 | 9 | The study PDF builder. |
| Proving a repo works from a fresh clone; pre-publication checks | 🟢 | 9 | Publishing safely. |

---

## Part 2 — Workflow skills (`.claude/skills/`)

| Skill | Use it when | File |
|-------|-------------|------|
| `new-microservice` | Creating any new backend service | `.claude/skills/new-microservice/SKILL.md` |
| `add-endpoint` | Adding an API endpoint end to end (schema → logic → route → gateway → test → frontend client) | `.claude/skills/add-endpoint/SKILL.md` |
| `seed-dummy-data` | Writing or changing a service's `seed.py` | `.claude/skills/seed-dummy-data/SKILL.md` |
| `write-study-chapter` | Documenting a phase or file for the study PDF | `.claude/skills/write-study-chapter/SKILL.md` |
| `phase-review` | Finishing a phase: definition-of-done checklist before the owner reviews | `.claude/skills/phase-review/SKILL.md` |

In Claude Code you can run any of these by typing `/<skill-name>`, for example `/phase-review`.
