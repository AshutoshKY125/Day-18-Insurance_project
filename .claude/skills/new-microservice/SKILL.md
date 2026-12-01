---
name: new-microservice
description: Scaffold a new InsureWise backend microservice (FastAPI or Flask) with the standard layout, config, DB, health checks, tests, Dockerfile and README. Use whenever a new service under services/ is created.
---

# New microservice

Read `CLAUDE.md` §3–§9 first. The service must look exactly like every other service.

## Inputs to confirm
- Service name (kebab-case, ends in `-service` unless it is `api-gateway`).
- Framework: FastAPI (default) or Flask (only if CLAUDE.md says so).
- Port: take it from the service registry in CLAUDE.md §4. Never invent a port. If the
  service is not in the registry, add it there first.

## Steps
1. Create the folder tree from CLAUDE.md §6 under `services/<name>/`.
2. `app/config.py`: `Settings(BaseSettings)` with at least `SERVICE_NAME`, `PORT`,
   `DATABASE_URL` (default `sqlite:///./<short>.db`), `INTERNAL_API_KEY`, `LOG_LEVEL`,
   and the URLs of any services it calls. Expose a cached `get_settings()`.
3. `app/database.py`: SQLAlchemy 2.0 engine (`check_same_thread=False` only for SQLite),
   `SessionLocal`, `Base(DeclarativeBase)`, and `get_db()` that yields a session and always closes it.
4. `app/main.py`: a `create_app()` factory that
   - sets up shared JSON logging + request-id middleware from `insurewise_common`,
   - registers the shared error handlers (error envelope from CLAUDE.md §7),
   - mounts routers/blueprints under `/api/v1`,
   - exposes `GET /health` and `GET /ready` (the latter runs `SELECT 1`).
5. Alembic: `alembic init alembic`, then copy `alembic.ini` and `alembic/env.py` from
   auth-service. They read the URL from settings, use batch mode on SQLite, and render
   `UTCDateTime` as `sa.DateTime(timezone=True)` so migrations never import app code.
   Autogenerate the first migration, **read it**, then run `upgrade`, `downgrade base`,
   `upgrade` and `alembic check`.
6. `requirements.txt` with exact `==` pins of third-party runtime packages only (copy the
   versions used by existing services). `requirements-dev.txt` starts with
   `-r requirements.txt`, then `-e ../../libs/insurewise-common[fastapi,db]` (or `[flask,db]`,
   and no `db` for a service without a database), plus `pytest`, `pytest-cov`, `ruff`,
   `httpx2` (FastAPI TestClient), and `respx` if it calls other services.
7. `.env.example` listing every setting with a safe dummy value.
8. Every `/api/v1` route requires the internal key: mount routers on
   `APIRouter(prefix="/api/v1", dependencies=[Depends(require_internal_key)])`. `/health` and
   `/ready` stay outside it.
9. `Dockerfile`: written for all services together in Phase 8, when Docker can be run to
   verify it (`python:3.14-slim`, non-root user, requirements first for layer caching,
   `HEALTHCHECK` on `/health`, uvicorn for FastAPI, gunicorn for Flask).
10. Register the service: one line in `scripts/_common.ps1` (if missing), its rows in the
    gateway's `app/routing.py` + URL in its `app/config.py`, smoke checks in
    `scripts/smoke-test.ps1`, and `docker-compose.yml` (from Phase 8).
11. Tests: `tests/conftest.py` sets env vars (in-memory `DATABASE_URL`, test secrets)
    **before** importing the app, recreates tables per test, and gives a `client` that sends
    the internal key plus an `anonymous_client` that does not.
12. `README.md`: purpose, endpoints table (with error codes), data tables, run/test commands in PowerShell.

## Verify
```powershell
cd services\<name>
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port <port>   # FastAPI
```
Then `Invoke-RestMethod http://localhost:<port>/health` must return `status: ok`.

Finally, add the service's section to the current phase's study chapter (`write-study-chapter`).
