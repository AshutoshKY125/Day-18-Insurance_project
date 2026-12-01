# Phase 08 — Docker: PostgreSQL, Redis and the whole system in containers

**You will learn:** what containers, images and layers are; how a Dockerfile is built and
cached; multi-stage builds; why images run as a non-root user; the build context and
`.dockerignore`; Docker Compose (services, the private network and its DNS, volumes,
healthchecks, start-up order); entrypoints, PID 1 and graceful shutdown; PostgreSQL roles
and least privilege; distributed rate limiting with Redis and Lua; failing open vs failing
closed; serving a single-page app with nginx; Content-Security-Policy; configuration drift
between `.env` files; reconciling data after a migration to a new database.

**Prerequisites:** [Chapter 01](01-foundations.md) (config and `.env`), [Chapter 02](02-auth-and-gateway.md)
(token bucket, the gateway), [Chapter 05](05-coverage-advisor.md) (circuit breaker),
[Chapter 06](06-orders-payments-notifications.md) (outbox and leases),
[Chapter 07](07-frontend.md) (Vite build, XSS).

**Files covered:** `services/*/Dockerfile` (9), `frontend/Dockerfile`,
`frontend/nginx/default.conf.template`, `frontend/nginx/security-headers.inc.template`,
`docker/python-entrypoint.sh`, `docker/postgres/init-databases.sh`, `docker-compose.yml`,
`.dockerignore`, `.gitattributes`, `.env.example`, `scripts/setup.ps1` (`.env` merge),
`services/api-gateway/app/rate_limit.py`, `app/main.py`, `app/config.py`,
`tests/unit/test_redis_rate_limit.py`, the `requirements*.txt` changes,
`docs/adr/0014-containers-postgres-redis.md`.

---

## The big picture

```mermaid
flowchart LR
    B([Browser on Windows]) -->|127.0.0.1:5173| FE[frontend<br/>nginx]
    B -->|127.0.0.1:8000| GW[api-gateway]
    subgraph net [compose network: containers reach each other by name]
      GW -->|Lua script| R[(redis)]
      GW --> A[auth-service] & C[catalogue] & O[order-service] & More[...5 more]
      O --> P[payment-service]
      P -->|signed webhook| O
      A & C & O & P & More --> PG[(postgres<br/>auth, catalogue, orders,<br/>payment, ... 8 databases)]
    end
```

The application code is the same as in earlier phases. Only configuration changes:
`DATABASE_URL` points at Postgres, service URLs use container names, and `REDIS_URL` turns
on shared rate limiting.

> **Primer — Containers, images and layers**
> A **container** is an ordinary process that the Linux kernel isolates: it sees its own
> filesystem, network and process list, and can be limited in CPU and memory. Unlike a
> virtual machine there's no second operating system, which is why it starts in milliseconds and
> our gateway uses 63 MB. An **image** is the read-only filesystem a container starts from,
> built as a stack of **layers** (one per Dockerfile instruction). Layers are cached and
> shared: all eight Python images share the same `python:3.14.10-slim` base layers on disk.
> On Windows, Docker Desktop runs a small Linux VM through WSL 2, and our containers run there.

---

## Part A — The service images

### `services/order-service/Dockerfile` (the reference; the others follow it)

```dockerfile
FROM python:3.14.10-slim-bookworm AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY services/order-service/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt
COPY libs/insurewise-common /tmp/insurewise-common
RUN pip install "/tmp/insurewise-common[fastapi,db]"
```
- **An exact base image** (`3.14.10-slim-bookworm`, not `python:3`): a floating tag can change
  under you and turn yesterday's working build into today's broken one. It's the same rule as
  pinned requirements. `slim` leaves out compilers and documentation (about 45 MB instead of
  about 400 MB), and `bookworm` names the Debian release.
- **A virtualenv inside the image** at `/opt/venv`: everything the app needs lives in one
  folder, so the next stage can copy it in one line.
- **Requirements before code.** Docker reuses a cached layer as long as the instruction and
  its input files are unchanged. Copying `requirements.txt` alone first means editing
  `app/*.py` doesn't invalidate the slow `pip install` layer. A code-only rebuild takes seconds.
- The shared library is installed as a normal package (not editable), with the extras the
  service needs (`[fastapi,db]`, `[flask,db]`, or `[fastapi]` for the gateway).

> **Primer — Multi-stage builds**
> One Dockerfile can contain several `FROM` stages. Later stages copy only selected files
> from earlier ones (`COPY --from=build ...`). Build tools, caches and temporary files stay
> in the discarded stage, so the final image is smaller and has less in it to attack. The
> frontend shows it most clearly: Node is about 150 MB, and the final nginx image has none of it.

```dockerfile
FROM python:3.14.10-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH"
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin insurewise
COPY --from=build /opt/venv /opt/venv
COPY --chmod=0755 docker/python-entrypoint.sh /usr/local/bin/entrypoint
WORKDIR /srv/insurewise/services/order-service
COPY services/order-service/alembic.ini ./
COPY services/order-service/alembic ./alembic
COPY services/order-service/app ./app
USER insurewise
```
- `PYTHONUNBUFFERED=1`: Python writes logs immediately instead of buffering them. Without
  it, `docker compose logs` can show nothing for a while, or lose the last lines in a crash.
  `PYTHONDONTWRITEBYTECODE=1`: no `.pyc` files, because the code folder is read-only anyway.
- **A non-root user (uid 10001).** By default, a container process runs as root. If an
  attacker found a bug in the app, they would be root inside the container, one kernel bug
  away from the host. As `insurewise` they can't even change the code: it is owned by root, and
  we checked that `touch x` fails with "Permission denied".
- **The repository layout is reproduced** (`/srv/insurewise/services/order-service`), so each
  `config.py`'s `REPO_ROOT = SERVICE_DIR.parent.parent` still points at the right place:
  `/srv/insurewise`, where the catalogue and vehicle images also get `data/fixtures`. We didn't
  need to change a single line of application code.
- **Only what runs is copied**: `app/`, `alembic/`, `alembic.ini`. There are no tests, no `.venv`,
  no SQLite files.
- `COPY --chmod=0755`: makes the script executable, independent of the Windows file system
  (which has no executable bit).

```dockerfile
EXPOSE 8006
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8006/ready', timeout=2)"]
ENTRYPOINT ["entrypoint"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8006", "--no-server-header"]
```
- `HEALTHCHECK` calls our `/ready` (database reachable, Chapter 01). It uses Python's own
  `urllib`, because slim images don't include curl. Docker marks the container
  `healthy`/`unhealthy`, and compose waits for `healthy` before starting what depends on it.
- `--host 0.0.0.0`: inside a container, `127.0.0.1` means "this container only", so the server
  must listen on all of the container's interfaces to be reachable from the network.
- `ENTRYPOINT` + `CMD`: Docker runs `entrypoint uvicorn app.main:app ...`. The entrypoint does
  its set-up, then runs the command it was given (next section).

### Differences between the nine images

| Image | What differs, and why |
|---|---|
| api-gateway | No database: no alembic files, healthcheck on `/health`. Extras `[fastapi]` only. |
| catalogue, vehicle-status | Also `COPY data/fixtures`: their seeds read the shared insurer list. |
| policy-analyzer | `ARG WITH_SAMPLES`: when `true`, installs `reportlab` (a dev dependency the demo seed needs to draw sample PDFs). The version is read from `requirements-dev.txt` with `grep`, so the pin lives in one place. Production builds leave it `false`. |
| vehicle-status, notification (Flask) | `gunicorn --workers 2 "app.main:create_app()"`. Flask's built-in server is for development only. |
| notification | Creates a writable `outbox/` folder (the only place it writes). |
| payment | Unchanged pattern. Running two replicas would be safe thanks to Phase 6's outbox **lease**. |

> **Primer — WSGI servers and workers (gunicorn)**
> Flask apps implement **WSGI**, a standard interface between Python web apps and servers.
> `flask run` is a convenience server: one process, not hardened. **gunicorn** starts several
> worker *processes*, each handling requests, and restarts any that crash. Two workers let
> one request wait for Postgres while another is served. FastAPI apps use the async standard
> **ASGI**, served by uvicorn. In containers we run one uvicorn process each, and scale by
> running more containers (replicas), so each container stays simple.

### `docker/python-entrypoint.sh`

```sh
set -eu

if [ -f alembic.ini ] && [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
    echo "[entrypoint] alembic upgrade head"
    alembic upgrade head
fi

if [ "${RUN_SEED:-false}" = "true" ] && [ -f app/seed.py ]; then
    echo "[entrypoint] python -m app.seed"
    python -m app.seed
fi

echo "[entrypoint] starting: $*"
exec "$@"
```
- `set -eu`: stop at the first failing command (`-e`) or undefined variable (`-u`). A failed
  migration must stop the container instead of starting a server on an outdated schema.
- **Migrations on start** bring the brand-new Postgres database to the current schema, using
  the same Alembic files we've run on SQLite since Phase 2. All seeds are idempotent
  ("0 created" on a restart, which we checked).
- `exec "$@"` **replaces** the shell with the server.

> **Primer — PID 1, signals and graceful shutdown**
> `docker stop` sends **SIGTERM** to the container's main process (PID 1), waits 10 s, then
> sends SIGKILL. If a shell stayed as PID 1 with uvicorn as its child, the shell would receive
> SIGTERM and might not pass it on: uvicorn would be killed mid-request after 10 s. With
> `exec`, uvicorn *is* PID 1, receives SIGTERM, finishes in-flight requests, and the payment
> dispatcher loop is cancelled and awaited (Chapter 06).

This is a POSIX `sh` script because it runs **inside Linux**. CLAUDE.md's "PowerShell only"
rule is about commands people type on Windows. `.gitattributes` forces LF line endings for
`*.sh`. A Windows CRLF ending would make the first line `#!/bin/sh\r`, and Linux would report
the confusing error `not found`.

### `.dockerignore`

The **build context** is the folder sent to Docker for building. For us that's the repo root,
because every image needs `libs/insurewise-common`. `.dockerignore` keeps things out of it:
- **`.env` files.** A secret baked into an image is in every copy of that image forever.
  Configuration arrives at run time from compose instead.
- `.venv`, `node_modules`, `*.db`, caches, `outbox`, `docs`, `tests`. These would make builds slow
  and images big, and Windows virtualenvs don't even work on Linux.
- **A trap we caught before building:** the file also excludes `**/*.md`, but the shared
  library's `pyproject.toml` says `readme = "README.md"`, and pip refuses to build a package
  whose declared README is missing. `!libs/insurewise-common/README.md` lets that one file back in.

---

## Part B — Postgres: one server, one door per service

### `docker/postgres/init-databases.sh`

```sh
create_service_db() {
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
        -v name="$1" -v pass="$2" <<'SQL'
CREATE ROLE :"name" LOGIN PASSWORD :'pass';
CREATE DATABASE :"name" OWNER :"name";
REVOKE ALL ON DATABASE :"name" FROM PUBLIC;
SQL
}
create_service_db auth "$AUTH_DB_PASSWORD"
...
```
The official Postgres image runs scripts in `/docker-entrypoint-initdb.d` **once**, when the
data volume is empty. Ours creates eight databases, each owned by its own login role.

> **Primer — Database roles and least privilege**
> A Postgres **role** is a user account. Every role is a member of `PUBLIC`, and by default
> `PUBLIC` may `CONNECT` to every database. `REVOKE ALL ... FROM PUBLIC` removes that, so only
> the owning role can connect. **Least privilege** means giving each component exactly the
> access it needs. CLAUDE.md rule 5 ("a service never reads another service's database") is
> now enforced by the database itself. We tested it: logged in as `orders`, opening the `auth`
> database fails with `permission denied ... User does not have CONNECT privilege`.

- `:"name"` and `:'pass'` are **psql variables**, quoted as an identifier and a literal by
  psql itself, so no password character can break out of the SQL. It's the same idea as
  parameterised queries in Python.
- The quoted heredoc delimiter `<<'SQL'` stops the *shell* from expanding anything inside.
- **One server rather than eight** keeps a laptop happy (one 58 MB process), while separate
  roles give the isolation that matters. ADR 0014 compares the options.

### Passwords: `.env.example` and the `setup.ps1` merge

Nine new keys (`POSTGRES_PASSWORD`, `AUTH_DB_PASSWORD`, ...) were added as `change-me…`
placeholders. `setup.ps1` used to write `.env` **only if it didn't exist**, so anyone with a
Phase 1–7 `.env` would never have received the new keys: compose would refuse to start
(`${AUTH_DB_PASSWORD:?run .\scripts\setup.ps1}`). This is **configuration drift**, and setup
now merges instead:
```powershell
    $existing = @(Get-Content $rootEnv | ForEach-Object { if ($_ -match '^([A-Z_]+)=') { $Matches[1] } })
    $missing = @($exampleLines | Where-Object { $_ -match '^([A-Z_]+)=' -and $existing -notcontains $Matches[1] })
```
Existing values are never touched (we checked that `JWT_SECRET` was unchanged), and missing keys
are appended with fresh random values. The random secrets are URL-safe base64, which matters
because they go inside `postgresql+psycopg://orders:<password>@postgres:5432/orders`.

### Code changes for Postgres: one line per service

Each `requirements.txt` gained `psycopg[binary]==3.3.9`, the PostgreSQL driver that
SQLAlchemy uses for `postgresql+psycopg://` URLs (`[binary]` ships a pre-compiled C library,
so no compiler is needed in the image). That's all. Decisions from earlier phases paid off:
- `UTCDateTime` (Chapter 02) maps to Postgres `timestamptz`, so times are correct with no
  SQLite special-casing.
- auth-service's seed already calls `setval(pg_get_serial_sequence('users','id'), ...)` after
  inserting users with explicit ids. In Postgres a `SERIAL` sequence does **not** move past ids
  you insert yourself, so without this the next sign-up would fail with a duplicate key. We
  checked: `count=50, max(id)=50, users_id_seq=50`.
- Catalogue search uses `ilike` (Chapter 03). SQLite's `LIKE` ignores case and Postgres's
  doesn't, so `like` would have quietly broken search here.
- `render_as_batch` only on SQLite (Chapter 02), so the same migrations run on both databases.

---

## Part C — Redis: rate limits shared by every gateway replica

### Why the in-memory limiter isn't enough

The token bucket from Chapter 02 lives in the gateway process's memory. Run three gateway
replicas behind a load balancer, and each has its own buckets: a client gets **three times**
the limit. The counters have to live somewhere all replicas share. That's Redis: an in-memory
data store that answers in well under a millisecond.

### `app/rate_limit.py`: the Lua script

```lua
local t = redis.call('TIME')
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local state = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
...
tokens = math.min(capacity, tokens + math.max(0, now_ms - ts) * refill_per_ms)
local allowed = 0
if tokens >= 1 then
  tokens = tokens - 1
  allowed = 1
end
redis.call('HSET', KEYS[1], 'tokens', tostring(tokens), 'ts', tostring(now_ms))
redis.call('PEXPIRE', KEYS[1], math.ceil(capacity / refill_per_ms) + 1000)
```
> **Primer — Atomicity with Redis Lua scripts**
> "Read the bucket, compute, write it back" from two replicas at once is the lost-update
> race of Chapter 06: both read 1 token, both allow, and the limit is broken. Redis runs a Lua
> script **atomically**: no other command runs in between. So the whole read-refill-spend-
> write cycle is one indivisible step, without locks. (`MULTI`/`WATCH` transactions are the
> alternative, but they need retry loops.)

- **Redis's clock (`TIME`), not the gateway's.** Two replicas on two machines may disagree by
  a second, which would make refills jump. One clock for all removes the problem.
- **`PEXPIRE`:** a bucket untouched for one refill period is full again, so it carries no
  information and Redis deletes it. Memory stays bounded without a cleanup job (the in-memory
  limiter needed `_evict_if_full` for this). We saw `ttl_ms=45002` on a live key.
- Tokens are returned as a **string**: Redis converts Lua numbers to integers, and `104.036`
  would arrive as `104`.
- `register_script` sends the script's SHA1 (`EVALSHA`) and uploads the full text only if
  Redis answers `NOSCRIPT`.

### Failing open, with a circuit breaker

```python
    async def acquire(self, key: str) -> RateDecision:
        if self._breaker.allow():
            try:
                allowed, tokens = await self._script(
                    keys=[f"{self._prefix}:{key}"],
                    args=[self.capacity, self.refill_per_second / 1000],
                )
            except (RedisError, OSError) as exc:
                self._breaker.record_failure()
                logger.warning("redis rate limiter unavailable, using local bucket: %s", exc)
            else:
                ...
        return self.fallback.check(key)
```
> **Primer — Fail open vs fail closed**
> When a safety mechanism breaks, should the system let traffic through (**fail open**) or
> block it (**fail closed**)? A payment authorisation must fail closed: no confirmation, no
> sale. A rate limiter that fails closed turns "Redis restarted" into "the whole website is
> down". We fail open **partially**: each replica falls back to its own in-memory bucket, which
> is less precise (N replicas allow up to N times the limit) but still bounded.

- **The circuit breaker from Chapter 05**, shared by all five buckets because they share one
  Redis. After 3 failures it opens and the gateway stops trying Redis for 15 s, so an outage
  doesn't add a timeout to every request. Socket timeouts are 250 ms (`redis_timeout_seconds`).
- **Live result:** with Redis stopped, 8 requests in a row all returned 200, and only **3**
  warnings were logged (then the breaker opened). After Redis came back and the cool-down
  ended, buckets appeared in Redis again.
- Both limiters now share one method, `await limiter.acquire(key)`, so `main.py` doesn't care
  which one it has. `build_limiters()` picks Redis when `REDIS_URL` is set (Docker) and memory
  otherwise (local runs).
- `create_app(..., redis_client=...)` lets tests inject a fake: **dependency injection** again.

### `tests/unit/test_redis_rate_limit.py`

`fakeredis` is an in-memory imitation of Redis, and with `lupa` installed it runs **real Lua**,
so the tests exercise the actual script without a Redis server (CLAUDE.md: tests mustn't need
other services). Highlights:
- `test_two_gateway_replicas_share_one_count`: two clients on one `FakeServer` act as two
  gateway processes. A third request across both is refused.
- `test_breaker_stops_calling_a_dead_redis`: a stand-in Redis that always fails is called
  exactly 3 times for 10 requests.
- A ruff false alarm: rule S105 flagged `TOKEN_BUCKET_LUA` as a "hardcoded password" because
  of the word TOKEN. The first fix put `# noqa` right after the opening `"""`, which is
  *inside* the string, so the comment would have become part of the Lua code (where `#` isn't
  even a comment). For multi-line strings, ruff reads `noqa` from the line with the **closing** quotes.

---

## Part D — The frontend image

### `frontend/Dockerfile`

```dockerfile
FROM node:22.23.5-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
ARG VITE_API_BASE_URL=http://localhost:8000/api/v1
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.28.2-alpine AS runtime
```
- `npm ci` (not `npm install`) installs exactly the lock file and fails if `package.json`
  disagrees with it: reproducible builds. The lock file made on Windows lists every
  platform's optional binaries, so Linux gets its own esbuild and Rollup builds.
- `VITE_API_BASE_URL` is a **build argument**, because Vite bakes it into the JavaScript
  (Chapter 07). It's `localhost:8000` because the **browser**, on Windows, makes the calls,
  not the nginx container.
- The final image is **83 MB**: nginx plus `dist/`, with no Node and no source code.
  `nginx-unprivileged` runs as a normal user, which is why it listens on 8080 (ports below
  1024 need root). Compose maps it to `127.0.0.1:5173`, the same address as `npm run dev`, so
  the gateway's CORS list needs no change.

### `frontend/nginx/default.conf.template`

```nginx
    location /assets/ {
        include /etc/nginx/conf.d/security-headers.inc;
        add_header Cache-Control "public, max-age=31536000, immutable" always;
        try_files $uri =404;
    }
    location / {
        include /etc/nginx/conf.d/security-headers.inc;
        add_header Cache-Control "no-cache" always;
        try_files $uri $uri/ /index.html;
    }
```
- **SPA fallback:** `/orders/123` isn't a file. `try_files ... /index.html` serves the app,
  and React Router shows the page. We checked that `/orders/123` returns 200 with HTML.
- **Caching:** built assets have content hashes in their names, so they can be cached for a
  year (`immutable`). `index.html` must be `no-cache`, or browsers keep an old page that
  points at deleted asset names.
- **The nginx `add_header` gotcha:** an `add_header` inside a `location` *replaces* every
  `add_header` inherited from the server block. Security headers set once at server level would
  silently disappear from every location that adds `Cache-Control`. That's why each location
  includes the same `security-headers.inc`.
- **Templates:** files in `/etc/nginx/templates/` are run through `envsubst` at start-up, so
  `${API_ORIGIN}` becomes `http://localhost:8000`. The image's script substitutes only variables
  that are actually defined, so nginx's own `$uri` survives (we checked).

### `security-headers.inc.template`: Content-Security-Policy

> **Primer — Content-Security-Policy (CSP)**
> A response header listing where a page may load things from. The browser refuses everything
> else. `script-src 'self'` means scripts only from our own origin, and **no inline scripts**.
> Most XSS attacks inject an inline `<script>` or load one from the attacker's server, so CSP
> is a second wall behind React's escaping (Chapter 07). `connect-src 'self' ${API_ORIGIN}`
> limits `fetch` to our site and the gateway, so stolen data can't be sent anywhere else.
> `frame-ancestors 'none'` forbids other sites from framing ours (clickjacking).

**Testing it both ways.** Every page of the containerised app was visited with a
`securitypolicyviolation` listener attached: **0 violations**, CSS applied, and API calls
allowed. Then we played attacker: an injected inline script did **not** run
(`script-src-elem blocked inline`), and a script from another site was refused. A side effect
showed the policy working too: the Phase 7 page checker loaded pages in iframes, and
`frame-ancestors 'none'` now (correctly) forbids that.

---

## Part E — `docker-compose.yml`

> **Primer — Docker Compose**
> One YAML file describes a multi-container application: images or build instructions,
> environment, ports, volumes, health checks and start-up order. `docker compose up` creates a
> private **network** on which each service is reachable by its **name**: Docker runs a small
> DNS server, so `http://order-service:8006` just works. **Volumes** are storage that outlives
> containers, like the database files.

Points worth reading slowly:
- **Least-privilege environment.** Each service lists exactly the variables it needs.
  `env_file: .env` would have given every container every password. order-service gets
  `PAYMENT_WEBHOOK_SECRET` and the `orders` database password, and never `JWT_SECRET` or
  auth's database password.
- **`${VAR:?message}`:** compose refuses to start if the variable is missing, with our
  message. An empty secret would otherwise be a silent, serious bug.
- **YAML anchors** (`x-common-env: &common-env`, then `<<: *common-env`) share repeated blocks.
  Compose ignores top-level keys starting with `x-`.
- **`depends_on: condition: service_healthy`:** services start only when Postgres's
  `pg_isready` healthcheck passes. A plain `depends_on` only waits for the container to
  *start*, and Postgres needs a few seconds more before it accepts connections.
- Services don't depend on each other. They're built to tolerate peers starting late
  (timeouts, retries, graceful degradation from Chapter 05, outbox retries from Chapter 06).
- **Ports bound to `127.0.0.1`:** reachable from this computer only, not from the office Wi-Fi.
  Postgres is on 55432 (so it doesn't clash with a locally installed Postgres), and Redis
  isn't published at all.
- **Redis without persistence** (`--save ""`, `--appendonly no`) and with `maxmemory`:
  counters are disposable. `volatile-ttl` evicts the keys closest to expiry first.
- **The outbox bind mount:** emails written inside the container land in
  `services\notification-service\outbox` on Windows, so the smoke test's `.eml` check works unchanged.
- **The named volume `pgdata`** survives `docker compose down` (we restarted the whole stack:
  86 issued orders before and after). `down -v` deletes it.

---

## Part F — What happened when we ran it

1. **Docker Desktop was installed but stopped.** We started it and waited for the engine (8 CPUs, 16 GB).
2. **The first build took 82 s** for 11 images, from 274 MB (gateway) to 376 MB (analyzer
   with reportlab), plus 83 MB for the frontend.
3. **Port 8000 was taken.** Windows reported the owner as `wslrelay.exe`, which is misleading:
   that's WSL's port forwarder. `docker ps -a` showed the real cause: another project's
   containers (a different compose project) had a restart policy and came back when Docker Desktop
   started, holding 8000, 8006 and 8007. With the owner's permission they were stopped (not
   deleted). **Lesson:** `restart: unless-stopped` / `always` brings containers back after
   every Docker restart, so check `docker ps` when ports are mysteriously busy.
4. **All 12 containers were healthy.** Migrations ran on fresh Postgres databases, and seeds
   created exactly the volumes CLAUDE.md asks for: 12 insurers, 60 products, 50 users,
   500 vehicles, 2 demo analyses and 1 plan.
5. **The smoke test: 70/70 on the first run**, unchanged, against Postgres and Redis.
6. **Transaction seed and reconciliation across three Postgres databases:** 86 issued orders,
   86 successful unrefunded payments, 87 policy emails (86 + the smoke test's refunded
   policy, which got its email before the refund), 107/107 webhooks delivered, and
   0 duplicate emails.
7. **Every host request appears to come from `172.19.0.1`** (Docker's network gateway). The
   per-IP limiter therefore treats all of your browser tabs and scripts as one client. Real per-client
   limits behind a proxy need the client address from a **trusted** `X-Forwarded-For` header.
8. **Memory:** about 0.9 GB in total. A FastAPI service is about 80 MB, a Flask service with
   two gunicorn workers about 146 MB, Postgres 58 MB, Redis 6 MB and nginx 8 MB.

---

## Commands used in this phase

```powershell
Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
docker version
.\scripts\setup.ps1 -Only api-gateway -SkipSeed -SkipFrontend   # merged 9 new .env keys
docker build -f services/order-service/Dockerfile -t insurewise/order-service:dev .
docker run --rm --entrypoint id insurewise/order-service:dev
docker build -f frontend/Dockerfile -t insurewise/frontend:dev .
docker compose config --quiet
docker compose build
docker compose up -d
docker compose ps
docker compose logs -f order-service
docker compose exec -T postgres psql -U postgres -d catalogue -tAc "select count(*) from products"
docker compose exec -T redis redis-cli --scan --pattern "insurewise:ratelimit:*"
docker compose stop redis
docker compose start redis
docker stats --no-stream
.\scripts\smoke-test.ps1
.\scripts\seed-transactions.ps1
docker compose down
```

## Try it yourself

1. `docker compose up -d`, then `docker compose ps`. Watch containers go from `starting` to `healthy`.
2. Open a shell in a container: `docker compose exec order-service sh`, then run `id`,
   `ls`, and `touch x`. Why does the last one fail?
3. Connect a database tool (DBeaver, pgAdmin) to `localhost:55432` as `postgres`. Then try
   to connect to the `auth` database with the `orders` role and its password from `.env`.
4. `docker compose stop redis`, use the site, and read `docker compose logs api-gateway`.
5. In the browser DevTools, open the Network tab, click any request to `localhost:5173`, and
   read the `Content-Security-Policy` response header.
6. `docker compose down`, then `up -d` again. Your orders are still there. Now try
   `down -v` and `up -d`: a brand-new, freshly seeded system.

## Check yourself

1. Why is `requirements.txt` copied and installed before the application code?
2. What does a multi-stage build remove from the final image, and why does it matter?
3. Why do the images run as uid 10001, and why is the code owned by root?
4. Why does the entrypoint end with `exec "$@"`?
5. How is "a service never reads another service's database" enforced in Docker?
6. Why must the rate-limit update run as a Lua script, and why does it use Redis's `TIME`?
7. What happens to rate limiting when Redis is down, and why was that choice made?
8. Why does every nginx `location` include the security headers again?
9. Why is `VITE_API_BASE_URL` a build argument, and why `localhost` rather than `api-gateway`?
10. Why did `setup.ps1` need to merge keys into an existing `.env`?

<details><summary>Answers</summary>

1. Layer caching: the slow install layer is reused until the requirements change, so code
   edits rebuild in seconds.
2. Build tools, caches and temporary files (and, for the frontend, all of Node). The result is a smaller
   image, faster pulls, and less software to attack.
3. A compromised app isn't root, and can't modify its own code.
4. The server replaces the shell as PID 1, so it receives SIGTERM and shuts down gracefully.
5. Each service has its own Postgres role that owns only its database, and CONNECT is revoked
   from PUBLIC. Any other database refuses the connection.
6. Redis runs a script atomically, so two replicas can't both spend the last token (a lost
   update). One clock avoids skew between machines.
7. Each replica falls back to an in-process bucket (fail open, but bounded), and a circuit
   breaker stops retrying Redis for 15 s. A Redis outage mustn't take the whole site down.
8. In nginx, an `add_header` in a location replaces all inherited `add_header`s, so headers set
   only at server level would vanish.
9. Vite bakes it into the JavaScript at build time. The browser on Windows calls the API, and
   it can't resolve container names.
10. New keys (database passwords) would never reach an existing `.env`, and compose would
    refuse to start: configuration drift.
</details>

## Glossary additions
Container · Image · Layer · Build context · `.dockerignore` · Multi-stage build · Base image ·
Non-root container · Healthcheck · Entrypoint · PID 1 · SIGTERM / graceful shutdown · Docker
Compose · Service discovery (DNS) · Volume · Bind mount · `depends_on` condition · Port
publishing · WSGI / ASGI · gunicorn · Postgres role · Least privilege · Sequence (`setval`) ·
Redis · Lua script atomicity · Fail open / fail closed · Content-Security-Policy · envsubst ·
Configuration drift · Restart policy
