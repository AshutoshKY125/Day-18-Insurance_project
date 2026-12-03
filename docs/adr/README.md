# Architecture Decision Records

An ADR is a short document that records **one** significant decision: the context, the
choice, and its consequences. ADRs are never edited after acceptance. If a decision
changes, a new ADR supersedes the old one, so the history of *why* is never lost.

Format: [Michael Nygard's template](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions).

| # | Title | Status |
|---|-------|--------|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-microservice-boundaries.md) | Microservice boundaries | Accepted |
| [0003](0003-database-per-service.md) | Database per service, SQLite locally and PostgreSQL in Docker | Accepted |
| [0004](0004-offline-rule-engine-for-clause-extraction.md) | Offline rule engine for clause extraction | Accepted |
| [0005](0005-fastapi-and-flask.md) | FastAPI for most services, Flask for two | Accepted |
| [0006](0006-shared-common-library.md) | A small shared library for cross-cutting code | Accepted |
| [0007](0007-gateway-auth-and-internal-trust.md) | JWT at the gateway, internal key between services | Accepted |
| [0008](0008-token-strategy.md) | Short-lived JWT access tokens + rotating opaque refresh tokens | Accepted |
| [0009](0009-product-features-as-validated-json.md) | Product features as a JSON column validated per category | Accepted |
| [0010](0010-synchronous-analysis-with-backpressure.md) | Synchronous PDF analysis with a concurrency gate; documents never stored | Accepted |
| [0011](0011-graceful-degradation-and-circuit-breaker.md) | Graceful degradation with a circuit breaker for optional dependencies | Accepted |
| [0012](0012-purchase-flow-reliability.md) | Purchase flow: state machine, idempotency, signed webhooks, transactional outbox | Accepted |
| [0013](0013-frontend-architecture.md) | Frontend: React SPA, one API client, tokens in memory + sessionStorage | Accepted |
| [0014](0014-containers-postgres-redis.md) | Containers: image per service, Postgres role per service, Redis rate limits | Accepted |
| [0015](0015-study-pdf-and-ci.md) | Study PDF printed by a headless browser; CI runs the owner's own commands | Accepted |
| [0016](0016-smart-search-local-rag-behind-adapters.md) | Smart search: a separate RAG service, Azure AI Foundry model behind swappable adapters | Accepted |
| [0017](0017-local-hybrid-search-index.md) | Search index: structured facts store + local Chroma vectors | Accepted |
| [0018](0018-brochures-generated-from-catalogue-data.md) | Policy brochures generated from the catalogue's structured data | Accepted |
| [0019](0019-blob-storage-for-documents.md) | Blob storage (Azure / Azurite) for kept policy PDFs and issued policy documents | Accepted |
| [0020](0020-ai-assisted-claims-with-human-decision.md) | Claims: AI-assisted assessment with verified citations, human decision | Accepted |
| [0021](0021-ekyc-with-vision-model.md) | e-KYC: vision model reports, code decides, people review doubts | Accepted |
| [0022](0022-ai-and-admin-guardrails.md) | Simple guardrails for AI input/output and admin data access | Accepted |
