# 0014 — Containers: one image per service, PostgreSQL with a role per service, Redis for rate limits

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
Phase 8 must run the whole system production-like with one command (`docker compose up`),
on PostgreSQL instead of SQLite, with Redis for the gateway's counters (ADR 0003, ADR 0007),
without changing application code paths: the switch must stay "only `DATABASE_URL`".

## Decision
1. **One multi-stage Dockerfile per service**, built from the repo root (the shared library
   lives outside each service). Stage 1 builds a virtualenv; stage 2 copies only the venv
   and the code. Images run as an unprivileged user (uid 10001) with root-owned, read-only
   code, and mirror the repo layout so `config.py` paths work unchanged.
2. **Exact base-image versions** (`python:3.14.10-slim-bookworm`, `postgres:17.12-alpine`,
   `redis:8.12.0-alpine`, `node:22.23.5-alpine`, `nginx-unprivileged:1.28.2-alpine`), the
   same reproducibility rule as pinned requirements.
3. **One PostgreSQL server, one database AND one login role per service** (created by
   `docker/postgres/init-databases.sh`, passwords generated into `.env` by `setup.ps1`).
   `CONNECT` is revoked from `PUBLIC`, so "a service never reads another service's database"
   (CLAUDE.md §4 rule 5) is enforced by the database, not just by convention.
4. **Migrations and idempotent seeds run in the container entrypoint** before `exec`-ing the
   server, so the server is PID 1 and receives SIGTERM.
5. **Redis-backed token bucket** in the gateway when `REDIS_URL` is set: an atomic Lua script
   using Redis server time, keys with TTLs. **Fails open to an in-process bucket** behind a
   shared circuit breaker (short 250 ms socket timeouts). Without `REDIS_URL` (local runs) the
   in-memory limiter is used, as before.
6. **Flask services run under gunicorn** (2 worker processes); FastAPI under uvicorn (one
   process per container: scale with replicas, not workers).
7. **Frontend served by unprivileged nginx** with a strict Content-Security-Policy, SPA
   fallback and immutable caching for hashed assets. The API origin in the CSP is set at
   container start (envsubst), the API base URL at build time (`VITE_*`).
8. **Least-privilege configuration:** compose passes each service only the secrets it uses,
   `${VAR:?}` fails fast when `.env` lacks a value, and ports are published on 127.0.0.1 only.
   Redis is not published at all.
9. New dependencies: `psycopg[binary]` (all DB services), `gunicorn` (Flask services, Docker
   only), `redis` (gateway), `fakeredis` + `lupa` (gateway tests).

## Alternatives considered
- **One Postgres container per service:** truest isolation, but 8 database servers on a laptop
  (~60 MB each, 8 ports, 8 volumes). A role per database gives the access isolation that matters.
- **A shared Dockerfile with a `SERVICE` build argument:** less repetition, but CLAUDE.md asks for
  one Dockerfile per service, and per-service files make each image's differences explicit
  (fixtures, gunicorn, sample PDFs). The repeated lines are deliberate.
- **A separate one-off "migrate" job** (`docker compose run migrate`) instead of the entrypoint:
  better with many replicas (no concurrent migration attempts) and the usual Kubernetes
  pattern (an init container or job). With one replica per service the entrypoint is simpler;
  revisit when scaling out.
- **Fail closed when Redis is down** (reject requests): safer against abuse, but turns a cache
  outage into a full site outage. The local fallback keeps limits approximately right.
- **Rate limiting in nginx or a dedicated gateway product (Kong, Envoy):** production-grade, but
  hides the algorithm the owner is learning, and our gateway already owns the policy.
- **Proxying `/api` through nginx (same origin, no CORS):** fewer moving parts in the browser,
  but would make the Docker setup behave differently from local runs. Kept the gateway origin.

## Consequences
- `docker compose up --build` gives the full system in about 1.5 minutes on first build (cached
  rebuilds take seconds); `scripts/smoke-test.ps1` runs unchanged against it.
- Requests from the host reach the gateway from Docker's network gateway address, so per-IP
  rate limits treat all local traffic as one client (true per-client limits need the real
  client IP from a trusted proxy header).
- Redis keeps no data on disk; restarting it resets the rate-limit counters (harmless).
- The database volume persists across `docker compose down`; `down -v` deletes it.
