# 0008 — Short-lived JWT access tokens + rotating opaque refresh tokens

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
A logged-in browser needs a credential on every request. A long-lived JWT is convenient
but cannot be revoked: if it is stolen, the thief keeps access until it expires. Storing
every session server-side and checking it on each request would make the gateway hit a
database on every call.

## Decision
- **Access token:** a JWT signed with HS256, valid **15 minutes**, verified statelessly by
  the gateway (no database lookup).
- **Refresh token:** 384-bit random opaque string, valid **7 days**, stored **only as a
  SHA-256 hash** in auth-service, and **single use**:
  - every `/auth/refresh` revokes the presented token and issues a new pair (rotation);
  - presenting an already-revoked token means two parties hold it, so **all** of that
    user's refresh tokens are revoked (reuse detection, per RFC 9700 §4.14);
  - logout revokes the presented token and is idempotent.
- Login failures return one message and spend equal time (dummy Argon2 verify) whether or
  not the email exists, which prevents user enumeration.

## Consequences
- A stolen access token is useful for at most 15 minutes. A stolen refresh token is
  detected the first time both the thief and the user use it.
- The frontend must handle `TOKEN_EXPIRED` by calling `/auth/refresh` and retrying (Phase 7).
- Token storage in the browser (memory vs `localStorage` vs httpOnly cookie) is decided in
  Phase 7, together with its XSS/CSRF trade-offs.
