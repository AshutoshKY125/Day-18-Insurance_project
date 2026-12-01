# 0011 — Graceful degradation with a circuit breaker for optional dependencies

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
The coverage advisor computes a plan by itself, and then *optionally* enriches it with
priced products from catalogue-service (8+ HTTP calls). If catalogue-service is down or
slow, there are three options: fail the whole request (503), wait as long as it takes, or
return the plan without suggestions.

The first implementation degraded correctly but slowly. With catalogue-service stopped,
**every** request took about 3.6 s (connect attempts + retries on Windows) before giving up.

## Decision
- The plan is the core value, and suggestions are optional, so the advisor **degrades
  gracefully**: it returns the plan with `suggestions.available = false` and an honest note.
- All suggestion calls share **one time budget** (`asyncio.wait_for`, 4 s) instead of
  per-call timeouts that could add up.
- A process-wide **circuit breaker** (`insurewise_common.circuit_breaker`) opens after 2
  consecutive failures. For 30 s no calls are attempted (instant degradation), then one
  trial call decides whether to close it again.
- The advisor's `/ready` checks **only its own database**. Making readiness depend on
  catalogue-service would take the advisor out of the load balancer even though it can
  still serve its main purpose. That would turn a partial outage into a full one.
- The advisor calls catalogue-service **directly** with the internal key, not via the
  gateway, so internal traffic doesn't consume users' rate limits or depend on public routing.

## Consequences
- Measured live: with catalogue-service down, requests 1-2 took ~3.6 s and requests 3+
  took ~6 ms.
- The breaker state is per process. Several advisor replicas each learn independently
  (acceptable). A shared breaker (Redis) would need more coordination.
- Unit tests use fakes for catalogue-service, so they cannot prove the two services agree
  on JSON shapes. The live smoke test ("live product suggestions priced by
  catalogue-service") is the contract check. Consumer-driven contract tests (e.g. Pact)
  would be the next step.
