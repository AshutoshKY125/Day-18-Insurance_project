# auth-service (FastAPI, port 8001)

Owns user accounts and sessions: registration, login, token refresh (with rotation and
reuse detection), logout, and the current user's profile. It is the only service that
stores credentials.

## Endpoints

All `/api/v1/*` routes require `X-Internal-Key`. Browsers reach them through the gateway
at the same path.

| Method | Path | Auth | Purpose | Success | Error codes |
|--------|------|------|---------|---------|-------------|
| POST | `/api/v1/auth/register` | public | Create account + session | 201 `AuthResponse` | 409 `EMAIL_TAKEN`, 422 |
| POST | `/api/v1/auth/login` | public | Email + password login | 200 `AuthResponse` | 401 `INVALID_CREDENTIALS` |
| POST | `/api/v1/auth/refresh` | public | Rotate refresh token → new pair | 200 `TokenPair` | 401 `INVALID_REFRESH_TOKEN`, `REFRESH_TOKEN_EXPIRED`, `REFRESH_TOKEN_REUSED` |
| POST | `/api/v1/auth/logout` | public | Revoke a refresh token (idempotent) | 204 | — |
| GET | `/api/v1/auth/me` | user (`X-User-Id`) | Current user's profile | 200 `UserOut` | 401, 404 `USER_NOT_FOUND` |
| GET | `/api/v1/auth/admin/stats` | **admin** (`X-User-Role: admin`) | User counts and the 5 newest sign-ups | 200 `UserStats` | 401, 403 `ADMIN_ONLY` |
| GET | `/api/v1/internal/users/{id}` | internal only | User lookup for other services | 200 `UserOut` | 404 |
| GET | `/health`, `/ready` | none | Liveness / readiness | 200 / 503 | — |

Interactive docs: <http://127.0.0.1:8001/docs>. Click **Authorize** and paste
`INTERNAL_API_KEY` from the repo-root `.env`. For `/me`, also set `UserId` to e.g. `1`.

## Token contract (shared with api-gateway)

Access token = JWT, HS256, 15 min. Claims: `sub` (user id as string), `role`, `type="access"`,
`iss="insurewise-auth"`, `aud="insurewise"`, `iat`, `exp`, `jti`.
Refresh token = 64 random URL-safe characters, 7 days, stored only as a SHA-256 hash, single use.

## Data

| Table | Notes |
|-------|-------|
| `users` | unique email, Argon2id `password_hash`, `role` (`customer`/`admin`), `is_active` |
| `refresh_tokens` | `token_hash` (unique), `expires_at`, `revoked_at`, `replaced_by_id` (rotation chain) |

Demo data: `python -m app.seed [--reset]` creates 50 users (ids 1–50).
`demo@insurewise.in` (customer) and `admin@insurewise.in` (admin), password `Password@123`.

## Run and test (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8001 --reload
.\.venv\Scripts\python.exe -m pytest -q --cov=app
```

Create a migration after changing `app/models.py`:

```powershell
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe the change"
```

Always read the generated file before running `alembic upgrade head`.
