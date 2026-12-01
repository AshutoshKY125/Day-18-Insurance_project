# 0007 — JWT at the gateway, internal key between services

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
Authenticated features (buy a policy, see orders, save analyses) live in several
services. Each could verify JWTs itself, or the gateway could do it once.

## Decision
- `auth-service` issues a short-lived **access JWT** (15 min) and a **refresh token** (7 days).
- `api-gateway` verifies the JWT signature and expiry for every route marked
  `auth_required`, strips any client-supplied `X-User-*` headers, and forwards
  `X-User-Id`, `X-User-Role` and `X-Internal-Key`.
- Services trust `X-User-Id` **only** when `X-Internal-Key` is valid (constant-time
  comparison). A request that reaches a service directly with a forged `X-User-Id` but no
  valid key is rejected with 401.
- Locally, HS256 with a shared secret from the root `.env`. The production upgrade path
  (asymmetric keys + JWKS, mTLS) is documented in `docs/architecture.md` §7.

## Consequences
- Token logic lives in two places only (issuing in auth, verifying in the gateway).
- Services stay simple: they read a header.
- The internal key is a shared secret. If it leaks, every service is exposed. Acceptable
  for a learning project with a clear upgrade path.
