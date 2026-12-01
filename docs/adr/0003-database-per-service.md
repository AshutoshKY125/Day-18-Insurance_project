# 0003 — Database per service, SQLite locally and PostgreSQL in Docker

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
If services share one database, any service can join any other's tables. Schema changes
then break unrelated services, and the "microservices" become a distributed monolith.
The owner also wants zero-setup local development on Windows, where Docker Desktop is
not always running.

## Decision
- Each service owns its own database and is the only one allowed to read or write it.
  Data crosses boundaries only through APIs.
- The database is selected by one setting, `DATABASE_URL`:
  - local PowerShell runs: `sqlite:///./<service>.db` (a file in the service folder);
  - docker compose: `postgresql+psycopg://...` (one PostgreSQL server, one database per service).
- SQLAlchemy 2.0 is the ORM and Alembic manages migrations, so the same code runs on both engines.
- Code avoids database-specific features (e.g. Postgres-only JSON operators) unless they
  are wrapped behind the repository layer.

## Consequences
- No cross-service SQL joins. A screen needing data from two services calls two APIs
  (or the caller keeps a copy of what it needs, e.g. order-service stores the product
  name and price at purchase time).
- SQLite and PostgreSQL differ in places (types, concurrency, case sensitivity). The
  Docker run in Phase 8 catches those differences.
- One Postgres server for many databases is a laptop economy. In production each service
  would typically get its own managed instance.
