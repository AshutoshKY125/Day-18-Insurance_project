# 0013 — Frontend architecture: React SPA, one API client, tokens in memory + sessionStorage

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
Phase 7 adds the user interface for every feature. CLAUDE.md fixes the stack (React 18 +
Vite, JavaScript, CSS Modules, react-router-dom). Within it we had to decide how the UI talks
to the backend, where login tokens live, how money and dates are handled in the browser, and
which supporting libraries are worth adding.

## Decision
1. **Single-page app talking only to the gateway** (`VITE_API_BASE_URL`). No backend-for-
   frontend: the gateway already does auth, CORS and rate limits.
2. **One HTTP module**, `src/api/client.js`: base URL, bearer token, timeouts
   (AbortController), error normalisation into `ApiError`, `Retry-After`, and a
   **single-flight token refresh** (concurrent 401s share one refresh, because auth-service
   treats a reused refresh token as theft). Feature modules (`api/orders.js`, ...) are thin
   wrappers, guarded by contract tests (`api/endpoints.test.js`).
3. **Token storage:** access token (15 min) **in memory only**; refresh token (7 days) in
   **sessionStorage** so a reload keeps you logged in until the tab closes. Logout also revokes
   the refresh token server-side.
4. **Server state stays on the server.** Pages load data with a small `useApi` hook (abort on
   unmount, ignore stale responses). The only global client state is the login (React Context).
   Filters live in the URL (`useSearchParams`) so they are shareable and Back works.
5. **Money:** the UI accepts rupees as text and converts to integer paise with string
   arithmetic (`utils/money.js`), never `Number(x) * 100`. Dates display in IST.
6. **The client never decides prices or eligibility.** It mirrors server rules only to give
   instant feedback (validation, the AGE_MISMATCH re-price prompt); the server re-validates.
7. **Idempotency in the UI:** one `Idempotency-Key` per purchase attempt, kept across
   ambiguous failures (network error, timeout, 5xx) and replaced only after a definite 4xx.
8. **Accessibility is enforced, not hoped for:** `eslint-plugin-jsx-a11y`, label/description
   wiring in one `Field` component, focus management on navigation, text alongside every colour.
9. **New dev dependencies** (noted in CLAUDE.md §3): `eslint-plugin-jsx-a11y`,
   `eslint-plugin-react`, `eslint-plugin-react-hooks`, `eslint-plugin-react-refresh`,
   `eslint-config-prettier`, `@testing-library/user-event`, `@testing-library/jest-dom`,
   `jsdom`, `@vitest/coverage-v8`. No runtime dependency beyond React, ReactDOM and React Router.

## Alternatives considered
- **httpOnly cookie for the refresh token** (via a backend-for-frontend or gateway cookie
  support). Safer against XSS stealing the refresh token, and the usual production choice. It
  needs cookie handling, CSRF protection and `allow_credentials` CORS at the gateway: a backend
  change outside this phase. Recorded as the upgrade path.
- **localStorage for tokens:** survives tab close, but any XSS can read it for 7 days. Rejected.
- **Data-fetching library (TanStack Query, SWR):** caching, retries, deduplication. Excellent,
  but it hides exactly what the owner is here to learn; `useApi` is 40 lines.
- **Redux / Zustand:** no shared client state beyond login, so unnecessary.
- **TypeScript / a CSS framework:** excluded by CLAUDE.md.
- **A form library (React Hook Form, Formik):** forms are small; plain controlled inputs plus
  shared validators are easier to read.

## Consequences
- An XSS bug could read the in-memory access token and the session refresh token. Mitigations:
  React escapes output, no `dangerouslySetInnerHTML` anywhere (the inbox shows email text, not
  HTML), refresh-token rotation with reuse detection, short access-token life. A Content
  Security Policy is added when the app is served by nginx in Phase 8.
- Each browser tab has its own session (sessionStorage is per tab).
- The notification inbox endpoint is not paginated (latest 50); the UI matches it for now.
