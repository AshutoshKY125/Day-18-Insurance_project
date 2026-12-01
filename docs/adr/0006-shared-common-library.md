# 0006 — A small shared library for cross-cutting code

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
Nine services all need the same request-ID handling, JSON logging, error envelope,
health endpoints, internal-key checks, money helpers and HTTP client defaults. Copying
that code nine times guarantees drift: one service would eventually log differently or
return a different error shape.

The opposite risk is a big "common" package full of business logic. That couples every
service together and recreates a monolith.

## Decision
Create `libs/insurewise-common`, a versioned Python package installed in editable mode
(`pip install -e`) into each service, with strict scope:
- **Allowed:** technical, business-agnostic code (logging, context, errors, security
  primitives, money arithmetic, pagination, HTTP client factory, health checks,
  framework glue).
- **Not allowed:** domain models, database models, pricing rules, clause rules or
  anything one service owns.
- Framework glue is split into `fastapi_support` and `flask_support` with optional
  extras (`[fastapi]`, `[flask]`), so no service installs a framework it does not use.
- The library declares version **ranges**. Services **pin** exact versions.

## Consequences
- Consistent behaviour across services, tested once (73 tests, about 99 % coverage).
- A breaking change to the library affects every service, so changes need their tests
  run everywhere (`scripts/test-all.ps1`).
- Docker builds must copy `libs/` into each image (the build context is the repo root).
