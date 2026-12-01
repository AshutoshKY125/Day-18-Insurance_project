# 0002 — Microservice boundaries

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
The product has four headline features (policy PDF analyzer, vehicle insurance status,
coverage advisor, compare & buy) plus supporting capabilities (login, payments,
notifications, a single API entry point). The brief requires at least six microservices,
with heavy workloads separated.

Microservices cost something: network latency, partial failures, distributed debugging
and more deployment units. A boundary should therefore follow a real difference in
load, failure impact, data ownership or rate of change. It should not follow every noun.

## Decision
Nine backend services plus one frontend:

| Service | Boundary reason |
|---------|-----------------|
| api-gateway | Single public entry and policy enforcement point |
| auth-service | Owns credentials. Smallest possible attack surface |
| catalogue-service | Read-heavy product data, cacheable |
| policy-analyzer-service | CPU-heavy, large uploads. Must not starve other features |
| vehicle-status-service | Public, high-traffic, unauthenticated |
| coverage-advisor-service | Independent financial-rule logic |
| order-service | Owns the purchase state machine |
| payment-service | Isolates money handling (compliance scope) |
| notification-service | Isolates slow, unreliable external providers |

Rejected alternatives:
- **Modular monolith.** Simpler to run, and honestly a better choice for a small real team.
  Rejected because the learning goal is microservices.
- **Merging order and payment.** Fewer hops, but card/payment compliance scope would then
  cover all order logic.
- **A separate "user profile" service.** Profile data is small and tied to auth, so it
  stays in auth-service for now.

## Consequences
- Every inter-service call needs timeouts and failure handling (ADR 0006 provides the helpers).
- A purchase spans three services, so it needs a state machine and idempotency (Phase 6).
- More moving parts locally. Mitigated by `scripts/run-all.ps1` and docker-compose.
