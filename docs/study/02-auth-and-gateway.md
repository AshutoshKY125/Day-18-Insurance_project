# Phase 02 — Authentication service and API gateway

**You will learn:** ORMs and SQLAlchemy 2.0; sessions and units of work; database
migrations with Alembic; Pydantic validation; password hashing with Argon2; JWTs;
access vs refresh tokens, rotation and reuse detection; user-enumeration and timing
defences; the API gateway / reverse-proxy pattern; path traversal; hop-by-hop headers;
CORS; security headers; token-bucket rate limiting; 502 vs 503 vs 504; FastAPI lifespan;
faking HTTP in tests with respx; end-to-end smoke tests; tracing one request across services.

**Prerequisites:** [Chapter 01](01-foundations.md). Primers used again here: ContextVar,
error envelope, timing attack, dependency injection, middleware, ASGI, liveness/readiness.

**Files covered:**
- Library additions: `insurewise_common/db.py`, `errors.py` (headers + 3 new errors),
  `fastapi_support.py` (security schemes)
- `services/auth-service/**` (21 source files + migration + 4 test files)
- `services/api-gateway/**` (8 source files + 4 test files)
- `scripts/smoke-test.ps1`, `docs/adr/0008-token-strategy.md`

---

## The big picture

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant G as api-gateway :8000
    participant A as auth-service :8001
    participant D as auth.db
    B->>G: POST /api/v1/auth/login {email, password}
    G->>G: match route -> auth, PUBLIC, bucket "auth"<br/>rate-limit check (10/min/IP)
    G->>A: same path + X-Internal-Key + X-Request-ID + X-Forwarded-For
    A->>A: verify internal key
    A->>D: SELECT user by email
    A->>A: Argon2id verify (~50-130 ms on purpose)
    A->>D: INSERT refresh_token (hash only), UPDATE last_login_at, COMMIT
    A-->>G: 200 {user, tokens: {access_token (JWT), refresh_token}}
    G-->>B: 200 + security headers + X-Request-ID
    B->>G: GET /api/v1/auth/me  Authorization: Bearer <JWT>
    G->>G: verify JWT signature/expiry/issuer/audience (no DB!)
    G->>A: X-User-Id: 1, X-User-Role: customer, X-Internal-Key (JWT NOT forwarded)
    A-->>G: 200 profile
    G-->>B: 200 profile
```

---

## Part A — Shared library additions

### A.1 `insurewise_common/db.py`

> **Primer — ORM (Object-Relational Mapper)**
> A relational database stores rows in tables. Python code works with objects. An ORM
> maps one to the other: a `User` class maps to the `users` table and a `User(...)` object
> to a row. You write `db.get(User, 7)` instead of `SELECT * FROM users WHERE id = 7`.
> **Benefits:** less SQL boilerplate, protection against SQL injection (values are always
> sent as bound parameters), and portability between databases.
> **Costs:** hidden queries, such as the classic "N+1 problem" (one query per item in a loop).
> **SQLAlchemy** is Python's standard ORM. Version 2.0 introduced the typed style used
> here (`Mapped[int]`, `mapped_column`).

```python
def utcnow() -> datetime:
    return datetime.now(UTC)
```
One clock for the whole project. `datetime.utcnow()` (deprecated since Python 3.12) returns
a **naive** datetime, with no timezone attached, which looks identical to an aware one but
silently breaks comparisons and conversions to IST.

```python
class UTCDateTime(TypeDecorator[datetime]):
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        ...
        if value.tzinfo is None:
            raise ValueError("Naive datetime given to a UTCDateTime column; use utcnow().")
        return value.astimezone(UTC)

    def process_result_value(self, value, dialect):
        ...
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
```
> **Primer — TypeDecorator**
> A way to add behaviour to an existing column type. `process_bind_param` runs when
> Python sends a value **to** the database, and `process_result_value` when a value comes
> **back**.

Why we need it: **SQLite has no datetime type**. It stores text like
`2026-12-01 10:01:20` and returns *naive* datetimes, while PostgreSQL's `timestamptz`
returns aware ones. Without this decorator, `stored.expires_at <= utcnow()` would crash on
SQLite ("can't compare offset-naive and offset-aware datetimes") but work on Postgres, a
bug you would only discover in one environment. The decorator also **refuses** naive input
(fail fast). A test stores 15:30 IST and gets back 10:00 UTC.

```python
def build_engine(url: str, *, echo: bool = False) -> Engine:
```
Explained in detail in its docstring. The key ideas:
- `check_same_thread=False`: FastAPI runs sync endpoints in a **thread pool**, so a
  pooled SQLite connection may be used by a different thread than the one that created it.
- `StaticPool` for `sqlite://` (in-memory): each new connection to an in-memory SQLite
  database gets a **brand-new empty database**. One shared connection makes all sessions
  see the same data, which tests rely on.
- `PRAGMA foreign_keys=ON`: SQLite *parses* foreign keys but ignores them unless told
  otherwise, a famous trap. The `test_foreign_keys_enforced` test proves they now work.
- `PRAGMA journal_mode=WAL`: write-ahead logging lets readers continue while one writer writes.
- `@event.listens_for(engine, "connect")`: runs our function on every new DB connection.
- `pool_pre_ping=True` (Postgres): checks a pooled connection with a tiny query before
  handing it out, because idle connections are often closed by the server or a firewall.

### A.2 `errors.py`: headers and three new errors

`AppError` gained `headers=`, because HTTP conventions attach headers to some errors:

| Status | Header | Why |
|--------|--------|-----|
| 401 | `WWW-Authenticate: Bearer ...` | RFC 6750: tells the client *how* to authenticate |
| 429 | `Retry-After: <seconds>` | Tells well-behaved clients when to try again |
| 503 | `Retry-After` | Same, for a temporarily unavailable dependency |

New classes: `PayloadTooLargeError` (413), `BadGatewayError` (502), `GatewayTimeoutError` (504).
Both framework handlers now pass `exc.headers` into the response.

### A.3 `fastapi_support.py`: security schemes

```python
internal_key_scheme = APIKeyHeader(
    name=INTERNAL_KEY_HEADER,
    scheme_name="InternalKey",
    description="Shared service key (INTERNAL_API_KEY in the repo-root .env).",
    auto_error=False,
)
...
def guard(provided: str | None = Security(internal_key_scheme)) -> None:
    verify_internal_key(provided, get_expected_key())
```
In Phase 1 the guard read the header straight from `request.headers`, which kept it out of
the docs but also made the service hard to try by hand. Declaring it as an OpenAPI
**security scheme** puts an **Authorize** button on `/docs`: paste the key once and every
"Try it out" call sends it. `auto_error=False` stops FastAPI from raising its own 403 with
a different body shape, so we raise our `UnauthorizedError` and keep the envelope.

---

## Part B — auth-service

### Folder map

```
services/auth-service/
├── app/
│   ├── config.py        settings (env -> typed object)
│   ├── database.py      engine, SessionLocal, Base, get_db
│   ├── models.py        User, RefreshToken  (tables)
│   ├── schemas.py       RegisterRequest, LoginRequest, ... (API contract)
│   ├── repositories/    users.py, refresh_tokens.py  (queries)
│   ├── services/        passwords.py, tokens.py, auth.py  (business logic)
│   ├── api/             deps.py, v1/auth.py, v1/internal.py  (HTTP)
│   ├── main.py          create_app()
│   └── seed.py          demo users
├── alembic/ + alembic.ini   migrations
└── tests/               conftest.py, unit/, integration/
```

The dependency direction is strictly **api → services → repositories → models**. You can
test `services/auth.py` without HTTP, and you could put a CLI or a message consumer in
front of it without changing it.

### `requirements.txt` / `requirements-dev.txt`

```text
fastapi==0.165.0
uvicorn[standard]==0.55.0
...
pwdlib[argon2]==0.4.2
```
- `==` pins: the same versions everywhere (laptop, CI, Docker). An unpinned
  `pip install fastapi` next month could pull in a breaking release.
- `uvicorn[standard]` adds `watchfiles` (efficient `--reload`) and `httptools` (a faster
  HTTP parser). The square brackets select an **extra** (Chapter 01).
- Only *direct* dependencies are pinned. Their own dependencies (e.g. `starlette` under
  `fastapi`) float within the ranges those packages declare. Full "lock files" that pin
  everything (pip-tools, uv) are the next step up. They are mentioned, not used, to keep
  the toolchain small.
- The dev file adds `-e ../../libs/insurewise-common[fastapi,db]`. The library stays out
  of `requirements.txt` because in Docker it is copied and installed separately (Phase 8).
- `httpx2`: Starlette's `TestClient` now prefers this successor package. Installing it
  removes a deprecation warning. Our *runtime* code still uses `httpx`.

### `app/config.py`

```python
SERVICE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SERVICE_DIR.parent.parent
```
`__file__` is `.../services/auth-service/app/config.py`. One `.parent` gives `app/`, two
give the service folder, and two more give the repo root. Paths built from the file's own
location work no matter which directory you start the server from. Relative paths like
`"./auth.db"` would depend on the current directory.

```python
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", SERVICE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )
```
`pydantic-settings` fills each field from (highest priority first) real environment
variables, then the **last** env file that has it, then the default. `extra="ignore"` is
needed because the shared `.env` contains keys meant for other services.

```python
    jwt_secret: SecretStr
```
No default means the field is **required**: the service refuses to start without it.
`SecretStr` prints as `**********`, so an accidental `logger.info(settings)` cannot leak it.
You read the value deliberately with `.get_secret_value()`.

```python
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=120)

    @field_validator("jwt_secret", "internal_api_key")
    @classmethod
    def _long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters; run scripts/setup.ps1")
```
Settings are validated like any input. A typo such as `ACCESS_TOKEN_TTL_MINUTES=1500` or a
weak secret stops the service **at start-up** with a clear message, instead of becoming a
security hole in production.

```python
@lru_cache
def get_settings() -> Settings:
    return Settings()
```
`lru_cache` memoises the call, so files and env are read once. Tests can still swap
settings through FastAPI's `dependency_overrides` or by setting env vars before import.

### `app/database.py`

```python
engine = build_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
```
> **Primer — Engine, Session, Unit of Work**
> The **engine** owns the connection pool: one per process. A **session** is a short-lived
> workspace. You add, change and delete objects in it, and `commit()` writes **all** of
> those changes in one transaction (all or nothing). That grouping is the *unit of work*.
> We open one session per HTTP request.

- `autoflush=False`: SQLAlchemy won't silently send pending changes before every query. We
  flush explicitly where we need generated IDs (see the repositories).
- `expire_on_commit=False`: by default, after `commit()` every object "forgets" its
  attributes and reloads them on next access (another SELECT, possibly after the session is
  closed, which raises an error). We build responses right after committing, so we keep the values.

```python
def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```
A **yield dependency**: FastAPI runs the code before `yield`, injects the session, and runs
the `finally` after the response, even when the endpoint raised. Connections can never leak.
An uncommitted transaction is rolled back on `close()`.

### `app/models.py`

```python
class UserRole(StrEnum):
    CUSTOMER = "customer"
    ADMIN = "admin"
```
`StrEnum` members *are* strings (`UserRole.ADMIN == "admin"`), so they store naturally in a
`String` column and serialise to JSON without conversion, while code gets autocompletion
and typo protection.

```python
class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(10))
    ...
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
```
- `Mapped[str]` means NOT NULL, while `Mapped[str | None]` allows NULL. The **type hint
  decides nullability**.
- `unique=True` creates a UNIQUE constraint, the real guarantee against duplicate emails
  (see the race condition below). `index=True` makes `WHERE email = ?` a fast index lookup
  instead of a full table scan.
- `default=utcnow` passes the **function** (no parentheses), so SQLAlchemy calls it for each
  insert. `default=utcnow()` would freeze one timestamp at import time, a classic bug.
- `onupdate=utcnow` refreshes `updated_at` on every UPDATE.

```python
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
```
A **relationship** is a Python-side link (`user.refresh_tokens`), not a column. The foreign
key lives on `RefreshToken.user_id`. `cascade="all, delete-orphan"` deletes a user's tokens
together with the user. `ondelete="CASCADE"` on the foreign key does the same at
database level, for deletes that bypass the ORM.

`RefreshToken.replaced_by_id` is a **self-referencing** foreign key that records the
rotation chain (token 1 → 2 → 3). This is invaluable when investigating a theft.

### `app/schemas.py`

> **Primer — Pydantic models as API contracts**
> A Pydantic model declares the *shape* of data with types and constraints. FastAPI uses
> it to (1) parse and validate the JSON body, returning 422 with field-level errors on
> failure, (2) serialise responses, dropping fields not in the model, and (3) generate
> the OpenAPI documentation. **Separate models for input and output** (`RegisterRequest`
> vs `UserOut`) are what stop the `password_hash` column from ever reaching a response.

```python
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)
    phone: str | None = Field(default=None, pattern=r"^[6-9]\d{9}$", ...)
```
- `EmailStr` uses the `email-validator` package for syntax only (no DNS lookup).
- `max_length=128` on passwords: Argon2 deliberately costs CPU and memory, so hashing a
  10 MB "password" would be a cheap denial-of-service. Upper bounds on input are security controls.
- The phone regex: Indian mobiles are 10 digits starting 6–9.

```python
    _email = field_validator("email")(_normalise_email)
```
A reusable validator applied to a field. `Asha@Example.IN` and `asha@example.in` must be
the **same account**, so emails are normalised (stripped and lower-cased) *before*
uniqueness is checked.

```python
    @field_validator("password")
    @classmethod
    def _password_strength(cls, value: str) -> str:
        if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            raise ValueError("password must contain at least one letter and one digit")
```
NIST SP 800-63B (the US government's digital identity guideline) recommends **length over
complexity rules**, because "must contain a symbol" mostly produces `Password1!`. We
keep the rules light: 8+ characters with a letter and a digit.

`RegisterRequest` has no `role` field. A client sending `"role": "admin"` has it silently
dropped, and the test `test_register_cannot_create_admin` proves it. This is called
**mass-assignment protection**.

### `app/services/passwords.py`

> **Primer — Password hashing**
> Never store passwords, not even encrypted (encryption can be reversed by whoever has the
> key). Store a **one-way hash**. At login, hash the attempt and compare.
> A plain fast hash (SHA-256) is still wrong for passwords: a GPU computes billions per
> second, so a leaked table of SHA-256 hashes of human-chosen passwords falls quickly.
> **Password hashing functions** (Argon2id, bcrypt, scrypt) are deliberately **slow and
> memory-hard**, and each hash includes a random **salt**, so identical passwords produce
> different hashes and precomputed "rainbow tables" are useless.

```python
_hasher = PasswordHash.recommended()
```
Argon2id with pwdlib's current recommended parameters. A stored hash looks like
`$argon2id$v=19$m=65536,t=3,p=4$<salt>$<hash>`: algorithm, version, memory (64 MiB),
iterations (3), parallelism (4), salt and hash. It is **self-describing**, so parameters
can be raised later and old hashes still verify.

```python
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing-equalisation")

def verify_password_or_dummy(plain: str, encoded_hash: str | None) -> bool:
    if encoded_hash is None:
        _hasher.verify(plain, _DUMMY_HASH)
        return False
    return _hasher.verify(plain, encoded_hash)
```
> **Primer — User enumeration**
> If "unknown email" answers in 1 ms but "wrong password" takes 100 ms (because only the
> second runs Argon2), an attacker can test a list of emails and learn which have accounts,
> then target them with phishing or password guessing. The defence is twofold: **the same
> message** for both failures, and **the same time**, achieved by verifying against a dummy hash.

### `app/services/tokens.py`

> **Primer — JWT (JSON Web Token)**
> Three Base64URL parts joined by dots: `header.payload.signature`.
> *Header* `{"alg":"HS256","typ":"JWT"}`. *Payload* = **claims** such as
> `{"sub":"7","exp":1733050000}`. *Signature* = HMAC-SHA256(header.payload, secret).
> **Anyone can read the payload** (it is encoded, not encrypted), so never put secrets in it.
> **Nobody can change it** without the secret, because the signature would no longer match.
> A verifier with the secret can therefore trust the claims **without a database lookup**.

```python
    claims = {
        "sub": str(user_id),
        "role": role,
        "type": "access",
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": issued_at,
        "exp": issued_at + lifetime,
        "jti": uuid.uuid4().hex,
    }
```
Registered claim names come from RFC 7519. `sub` must be a string by the spec, and PyJWT
enforces it. `type` is our own claim. It prevents some *other* kind of token signed with the
same key (a future email-verification token, say) from being accepted as an access token.

```python
        algorithms=[settings.jwt_algorithm],
```
> **Primer — the "alg" attack**
> A JWT's header says which algorithm signed it. Early libraries *believed* the header, so
> an attacker could send `"alg": "none"` with no signature and be accepted. The rule:
> **the verifier decides the algorithm**, never the token. Tests `test_alg_none_*` prove
> both auth-service and the gateway reject such tokens.

```python
def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()
```
Why is fast SHA-256 fine here when it wasn't for passwords? Slow hashing protects
**low-entropy** secrets (what humans choose). A refresh token has **384 random bits**, so
guessing one is impossible at any hash speed. Hashing still matters: a leaked database
yields no usable tokens.

### `app/repositories/*.py`

```python
def add(db: Session, user: User) -> User:
    db.add(user)
    db.flush()
    return user
```
`flush()` sends the INSERT inside the **open** transaction, so the database assigns
`user.id`, but does not commit. Repositories **never commit**: the use case decides when the
whole unit of work is done.

```python
def revoke_all_for_user(db: Session, user_id: int, when: datetime) -> int:
    result = db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=when)
    )
    return result.rowcount
```
A **bulk UPDATE**: one SQL statement instead of loading every token into Python.
`.is_(None)` produces `IS NULL`. In SQL, `= NULL` is never true, which is a classic SQL gotcha.

### `app/services/auth.py`: the use cases

**register:**
```python
    if user_repo.get_by_email(db, data.email) is not None:
        raise ConflictError("An account with this email already exists.", code="EMAIL_TAKEN")
    ...
    try:
        user_repo.add(db, user)
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "An account with this email already exists.", code="EMAIL_TAKEN"
        ) from exc
```
> **Primer — Race condition (check-then-act)**
> Two sign-ups for the same email arrive at the same millisecond. Both run the check, both
> see "no such user", and both try to insert. The application-level check alone **cannot**
> prevent this. The database's UNIQUE constraint can: the second INSERT fails with
> `IntegrityError`, which we translate to the same 409. The check exists for a friendly
> error in the common case. The constraint is the guarantee.
> `test_register_race_is_caught_by_unique_constraint` forces this path by monkeypatching the check.

`role=UserRole.CUSTOMER` is hard-coded. Public sign-up can never create an admin.

**login:**
```python
    user = user_repo.get_by_email(db, data.email)
    password_ok = verify_password_or_dummy(data.password, user.password_hash if user else None)

    if user is None or not password_ok or not user.is_active:
        logger.info("login failed", extra={"email": mask_email(data.email)})
        raise UnauthorizedError(INVALID_CREDENTIALS, code="INVALID_CREDENTIALS")
```
The password is verified **before** the `user is None` decision, so both paths spend
Argon2 time. A deactivated account gets the same message, so it does not reveal that the
account exists. The log masks the email (Chapter 01, `privacy.py`).

**refresh (rotation + reuse detection):**

> **Primer — Access vs refresh tokens**
> A JWT cannot be "un-issued": until `exp`, it is valid wherever it travels. So access
> tokens are made **short-lived** (15 min). Re-entering a password every 15 minutes would
> be unbearable, so the client also gets a long-lived **refresh token** that it exchanges
> for a new access token. Refresh tokens are stored server-side, so they **can** be revoked.

```python
    if stored.revoked_at is not None:
        revoked = token_repo.revoke_all_for_user(db, stored.user_id, now)
        db.commit()
        ...
        raise UnauthorizedError(..., code="REFRESH_TOKEN_REUSED")
```
**Rotation:** every refresh revokes the presented token and issues a new one. **Reuse
detection:** if a *revoked* token is presented, two parties have it (the user and a thief).
We cannot tell which is which, so we revoke **all** of the user's sessions and both must
log in again. This turns a silent, long-lived compromise into a short, noisy one.
`test_refresh_reuse_revokes_every_session` plays this out, and so does the live smoke test.
ADR 0008 records the decision.

**logout** is idempotent: unknown or already-revoked tokens are ignored, so a
double-clicked "Log out" never shows an error.

### `app/api/deps.py` and `app/api/v1/*.py`

```python
require_internal_key = internal_key_guard(_internal_key)
require_user = current_user_dependency(_internal_key)
```
Configured once and imported by routers.

```python
DbDep = Annotated[Session, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(settings_dep)]
```
> **Primer — `Annotated` dependencies**
> `Annotated[Session, Depends(get_db)]` bundles "the type is Session" with "FastAPI fills it
> using get_db". Defining it once as `DbDep` keeps endpoint signatures short and identical
> everywhere. This is the style recommended by current FastAPI documentation.

```python
@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED, ...)
def register(body: RegisterRequest, db: DbDep, settings: SettingsDep) -> AuthResponse:
    user, tokens = auth_service.register(db, body, settings)
    return AuthResponse(user=UserOut.model_validate(user), tokens=_token_pair(tokens))
```
- `def`, not `async def`: SQLAlchemy here is synchronous (blocking). FastAPI runs `def`
  endpoints in a **thread pool**, so a blocking DB call never freezes the event loop. Writing
  `async def` with blocking code inside would freeze every request. **Rule:** blocking code
  goes in `def`, `await`-able code in `async def`.
- `status_code=201`: Created. Registration creates a resource.
- `UserOut.model_validate(user)` reads attributes from the ORM object (thanks to
  `from_attributes=True`) and keeps **only** the output fields.
- `responses={409: ...}` documents error cases in `/docs`.

`/logout` returns `Response(status_code=204)`: "success, no body".

`internal.py` exposes `GET /api/v1/internal/users/{id}` for other services (order-service in
Phase 6). The gateway never routes `/internal/` paths (Part C).

### `app/main.py`

```python
    app.include_router(
        build_health_router(settings.service_name, {"database": sqlalchemy_check(engine)})
    )
    api_v1 = APIRouter(prefix="/api/v1", dependencies=[Depends(require_internal_key)])
    api_v1.include_router(auth.router)
    api_v1.include_router(internal.router)
    app.include_router(api_v1)
```
- Health routes are **outside** `/api/v1` and need no key, because Docker must reach them.
- `dependencies=[...]` on a router applies the guard to **every** route in it. One line
  secures the whole API, and nobody can forget the guard on a new endpoint.
  (`test_every_api_route_requires_internal_key` checks four routes.)
- **Defence in depth:** the services also sit on a private network (Docker, Phase 8). The key
  check is a second wall in case the network wall is misconfigured.

### Alembic migrations

> **Primer — Database migrations**
> Code changes are versioned in git, and the **database schema** needs the same treatment.
> A *migration* is a small script with `upgrade()` (apply a change) and `downgrade()`
> (undo it). Alembic records the current version in a table `alembic_version` and runs
> only the missing migrations, in order. Everyone (your laptop, CI, production) reaches the
> same schema by running `alembic upgrade head`. `Base.metadata.create_all()` cannot
> *change* an existing table, and migrations can.

**`alembic.ini`** (trimmed to the essentials): `script_location`, a date-prefixed
`file_template` so files sort chronologically, `prepend_sys_path = .` so `import app` works,
and logging config. The database URL is deliberately **not** here.

**`alembic/env.py`**:
```python
from app import models  # noqa: F401 - importing registers every table on Base.metadata
...
target_metadata = Base.metadata
DATABASE_URL = get_settings().database_url
```
Autogenerate compares `target_metadata` (what the models say) with the live database (what
exists) and writes the difference. Models only register on `Base.metadata` when their
module is **imported**, hence the "unused" import.

```python
        "render_as_batch": DATABASE_URL.startswith("sqlite"),
        "compare_type": True,
```
SQLite cannot `ALTER COLUMN`. **Batch mode** emulates it (create new table → copy rows →
drop old → rename). `compare_type` also detects changed column types.

**A real bug we hit and fixed.** The first autogenerated migration contained
`insurewise_common.db.UTCDateTime(timezone=True)` **without importing it**, so it would have
crashed with `NameError`. Two lessons:
1. **Always read generated migrations before applying them** (this is in the `add-endpoint` skill).
2. **Migrations are frozen history.** They must not import application code, which may be
   renamed or deleted later. The fix is a `render_item` hook that writes our custom type as
   the plain `sa.DateTime(timezone=True)`:
```python
def render_item(type_: str, obj: object, autogen_context: object) -> str | bool:
    if type_ == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    return False
```

We then verified the migration both ways: `upgrade head` → `downgrade base` → `upgrade head`
→ `alembic check` ("No new upgrade operations detected" means models and database agree).

### `app/seed.py`

- `build_users()` is **pure** (no database), so it is easy to test for determinism.
- `random.Random(SEED)` is a *private* generator. Seeding the global `random` would affect
  every other library using it.
- `fake.seed_instance(SEED)` makes Faker (`en_IN` locale) deterministic too. The same 50
  users appear on every machine, so later services can rely on user ids 1–50.
- **Idempotent:** existing emails are skipped, so running it twice creates 50 users and then 0.
  `--reset` wipes this service's tables first.
- Each user gets its **own** Argon2 hash (its own salt), even with the same password, just
  like real data. This takes about 5 s, which the test avoids by monkeypatching the hasher.

**A second real bug, caught by the phase review.** To shorten a long line, `rng.choice(domain)`
was moved *before* `rng.randint(1, 99)`. The code looked equivalent, but a seeded random
generator produces a **sequence**: swapping two calls swaps which number each one gets, so
**every** generated user changed. Re-running the seed then "created 46 users" instead of 0.
It was still idempotent per email, but the dataset had silently drifted. Fixes:
- the original call order is restored, with a comment warning that order defines the data;
- `test_dataset_fingerprint_is_stable` pins users 3 and 50, so any future accidental change
  fails a test instead of drifting silently;
- users now get **explicit ids 1–50** (later services' seeds refer to them), and
  `_sync_postgres_sequence` moves PostgreSQL's id counter past them. A Postgres *sequence*
  does not notice rows inserted with explicit ids, so the next sign-up would otherwise get
  id 1 and crash with a duplicate key. SQLite uses `MAX(id) + 1` and needs nothing.

Lesson: "deterministic" data is only deterministic while the generator code stays exactly
the same, so protect that with a test.

### Tests

`tests/conftest.py` sets `DATABASE_URL=sqlite://` and test secrets **before** importing
the app, because `app.database` builds its engine at import time. The autouse fixture
creates the tables before each test and drops them after, so **no test can depend on
another**.

| File | Highlights |
|------|-----------|
| `unit/test_passwords_and_tokens.py` | salted Argon2id; JWT round trip; expired, tampered, wrong-secret, `alg=none`, wrong audience and wrong type all rejected |
| `unit/test_schemas_and_seed.py` | normalisation; weak or oversized passwords; bad phones and emails; short secrets refused; seed deterministic, idempotent, resettable |
| `integration/test_auth_api.py` | the whole API through `TestClient`: register/duplicate/race, no password echo, no admin self-registration, indistinguishable login failures, rotation, reuse detection, expiry, idempotent logout, `/me`, internal key on every route, health without a key |

**Result: 46 tests, 100 % coverage of `app/services`, 96 % overall.**

---

## Part C — api-gateway

> **Primer — API gateway / reverse proxy**
> A **reverse proxy** receives requests on behalf of servers behind it and forwards them
> (the opposite of a *forward* proxy, which acts for clients). An **API gateway** is a
> reverse proxy with API policies: routing, authentication, rate limiting, CORS and
> request IDs. Clients learn one address. Services stay private and simple. Cross-cutting
> policy lives in one place. Production examples: Kong, AWS API Gateway, NGINX, Envoy and
> Traefik. Ours is about 300 lines of FastAPI so that every step is visible.

### `app/routing.py`

```python
ROUTES: tuple[RouteRule, ...] = (
    RouteRule("/api/v1/auth/me", "auth", AuthMode.REQUIRED),
    RouteRule("/api/v1/auth", "auth", AuthMode.PUBLIC, rate_limit="auth"),
)
```
The route table **is data**. Each later phase adds rows. Paths are forwarded unchanged, so
the table only chooses the destination and the policy.

```python
    candidates = [r for r in routes if path == r.prefix or path.startswith(r.prefix + "/")]
    ...
    return max(candidates, key=lambda r: len(r.prefix))
```
- `path.startswith(r.prefix + "/")` matches on a **segment boundary**. A plain
  `startswith("/api/v1/auth")` would also match `/api/v1/authx` (tested).
- **Longest prefix wins**, so `/api/v1/auth/me` (REQUIRED) beats `/api/v1/auth` (PUBLIC).
  Order in the tuple does not matter.

```python
def _validate_path(path: str) -> None:
    if "\\" in path or posixpath.normpath(path) != path.rstrip("/") or "//" in path:
        raise BadRequestError("Malformed request path.", code="INVALID_PATH")
```
> **Primer — Path traversal**
> `..` means "parent folder". `/api/v1/auth/../internal/users/1` passes a naive check
> ("starts with /api/v1/auth, which is public") but a server that normalises the path
> serves `/api/v1/internal/users/1`, which is internal. Attackers also URL-encode it
> (`%2e%2e`) to slip past string checks. The defence: **reject any path that is not already
> in normal form**. `posixpath.normpath` removes `.`/`..` segments, so if the result differs,
> the path contained them. The integration test sends the *encoded* form and gets 400 `INVALID_PATH`.

`BLOCKED_SEGMENTS = {"internal"}` gives a **404** (not 403) for any internal path, so the
gateway does not even confirm the route exists.

### `app/auth.py`

```python
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _invalid("Authorization header must be 'Bearer <token>'.")
```
`partition(" ")` splits on the first space and always returns three parts (no IndexError).
The scheme is case-insensitive per the HTTP spec.

```python
            leeway=settings.jwt_leeway_seconds,
```
Clocks on different machines drift. A 10-second **leeway** stops a token minted by a
slightly-fast auth server from being rejected as "not yet valid" or "just expired".
(Tested: 3 s late passes, 60 s late fails.)

```python
    except jwt.ExpiredSignatureError as exc:
        raise _invalid("Access token expired.", code="TOKEN_EXPIRED") from exc
    except jwt.InvalidTokenError as exc:
        raise _invalid("Access token is invalid.") from exc
```
`ExpiredSignatureError` is a *subclass* of `InvalidTokenError`, so it must be caught
**first**. The separate `TOKEN_EXPIRED` code lets the frontend refresh silently, while any
other failure sends the user to the login page.

**A bad token is always an error**, even on OPTIONAL routes. Treating it as a guest would hide bugs.
**PUBLIC routes ignore tokens entirely**, so a stale token cannot break the login page (tested).

### `app/rate_limit.py`

> **Primer — Rate limiting algorithms**
> **Fixed window:** count requests per calendar minute. It is simple, but allows 2× bursts
> at window edges (59 s + 61 s).
> **Sliding window:** count requests in the last 60 s. It is accurate but must remember timestamps.
> **Token bucket:** a bucket of N tokens refilled continuously at N per minute, where each
> request spends one. It allows short bursts up to N and enforces the average rate. Memory
> is two numbers per client. It is used by AWS, Stripe and NGINX (as "leaky bucket").

```python
        else:
            elapsed = now - bucket.updated_at
            bucket.tokens = min(self.capacity, bucket.tokens + elapsed * self.refill_per_second)
            bucket.updated_at = now
```
**Lazy refill**: no background timer. Tokens are topped up from the elapsed time whenever
the client shows up again.

```python
        wait = (1 - bucket.tokens) / self.refill_per_second
        return RateDecision(False, 0, max(1, math.ceil(wait)))
```
`Retry-After` is the exact time until the next whole token, rounded up.

- `time.monotonic` never jumps backwards (unlike wall-clock time), and it is **injectable**:
  tests pass a `FakeClock` and "advance time" instantly instead of sleeping.
- **No lock needed**: the method contains no `await`, so on asyncio's single thread it
  always runs start to finish.
- `_evict_if_full` bounds memory. A flood of spoofed source IPs must not grow the dict until
  the process dies (another denial-of-service).
- Limits are **per process**. With three gateway replicas each would allow 10/min, so Phase 8
  can move the counters to Redis.

Two buckets: `auth` (10/min, on login/register/refresh to slow password guessing) and
`default` (120/min).

### `app/proxy.py`

```python
HOP_BY_HOP = frozenset({"connection", "keep-alive", ..., "host", "content-length"})
```
> **Primer — Hop-by-hop headers**
> Some headers describe the *connection between two machines*, not the message:
> `Connection`, `Keep-Alive`, `Transfer-Encoding`, `Upgrade`... (RFC 9110). A proxy must
> not pass them on, because the next hop is a *different* connection. We also drop `Host`
> (httpx sets the upstream's host) and `Content-Length` (httpx recomputes it).

```python
GATEWAY_OWNED = frozenset({INTERNAL_KEY_HEADER.lower(), USER_ID_HEADER.lower(), ..., "authorization", "cookie"})
```
**Anti-spoofing.** Any client copy of a header only the gateway may set is deleted
*before* we add the trusted ones. Without this line, `X-User-Id: 1` from a browser would
reach a service as if the gateway had asserted it. `Authorization` is dropped too: services
never need the raw JWT, and fewer copies means fewer places it can leak (logs, error reports).

```python
    if request.client:
        headers["X-Forwarded-For"] = request.client.host
```
**Overwrite, never append.** The gateway is the edge. A client-supplied `X-Forwarded-For`
is just a string the client chose.

```python
async def read_body_limited(request: Request, max_bytes: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > max_bytes:
        raise PayloadTooLargeError(details={"max_bytes": max_bytes})
    ...
    async for chunk in request.stream():
        size += len(chunk)
        if size > max_bytes:
            raise PayloadTooLargeError(...)
```
Check the declared length first (cheap), then **count while streaming**, because a chunked
upload has no `Content-Length` and a client may lie about it. Both paths are tested.

```python
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        raise DependencyUnavailableError(..., headers={"Retry-After": "5"}) from exc
    except httpx.TimeoutException as exc:
        raise GatewayTimeoutError(details={"service": upstream_name}) from exc
    except httpx.HTTPError as exc:
        raise BadGatewayError(details={"service": upstream_name}) from exc
```
> **Primer — 502 vs 503 vs 504**
> **503 Service Unavailable:** could not reach the upstream (down, restarting). It is
> usually safe to retry soon, hence `Retry-After`.
> **504 Gateway Timeout:** reached it, but it did not answer in time. The request **may
> have been processed**, so blind retries of non-idempotent requests are dangerous.
> **502 Bad Gateway:** got an answer that was not valid HTTP.
> Distinguishing them tells operators where to look.
> Order matters: `ConnectTimeout` is a `TimeoutException`, so the connect cases are caught first.

```python
    skip = HOP_BY_HOP | {"content-encoding", REQUEST_ID_HEADER.lower()}
```
httpx **automatically decompresses** gzip responses, so the upstream's `Content-Encoding:
gzip` would now be a lie, and the browser would try to un-gzip plain JSON. We drop it.

`response.headers.append(...)` rather than assignment keeps **repeated** headers such as
multiple `Set-Cookie`.

### `app/security_headers.py`

| Header | Protects against |
|--------|------------------|
| `X-Content-Type-Options: nosniff` | Browser "sniffing" JSON as HTML/JS (an XSS vector) |
| `X-Frame-Options: DENY` + CSP `frame-ancestors 'none'` | Clickjacking (our responses inside an invisible iframe) |
| `Content-Security-Policy: default-src 'none'` | If a response is ever opened as a page, it may load nothing |
| `Referrer-Policy: no-referrer` | Leaking URLs to third parties |
| `Cache-Control: no-store` (default) | Tokens and personal data stored in browser or proxy caches |

It uses the same pure-ASGI pattern as `RequestContextMiddleware` (Chapter 01): wrap `send`
and edit headers on `http.response.start`. `Cache-Control` is set only **if the upstream did
not**, so a future catalogue can opt into caching.

### `app/main.py`

> **Primer — CORS (Cross-Origin Resource Sharing)**
> Browsers apply the **same-origin policy**: JavaScript from `http://localhost:5173` may
> not read responses from `http://localhost:8000` (a different port is a different origin)
> unless that server says so with `Access-Control-Allow-Origin`. For non-simple requests
> (JSON bodies, `Authorization` headers) the browser first sends an `OPTIONS` **preflight**
> asking "may I?". CORS protects **users** (another site's JavaScript cannot read our API
> with their browser), and it is enforced by the browser. It is **not** server-side access
> control: curl ignores it.

```python
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        ...
        expose_headers=["X-Request-ID", "Retry-After"],
        max_age=600,
    )
```
- An explicit origin list, never `*` with credentials.
- `allow_credentials=False`: we authenticate with the `Authorization` header, not cookies.
- `expose_headers`: by default JavaScript can read only a few "safe" response headers.
  The frontend needs `X-Request-ID` (to show on error screens) and `Retry-After`.
- `max_age`: browsers cache the preflight result, which saves an extra round trip per request.
- Added **last**, so it is **outermost**: even 401/429/503 responses carry CORS headers.
  Otherwise the browser reports a misleading "CORS error" instead of the real status.

```python
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        ...
        app.state.upstreams = {name: build_async_client(url, internal_key, timeout=timeout) ...}
        try:
            yield
        finally:
            for client in app.state.upstreams.values():
                await client.aclose()
```
> **Primer — Lifespan**
> Code before `yield` runs once at **start-up**, and code after it once at **shutdown**.
> It is the right place for long-lived resources: connection pools, HTTP clients, caches.
> It replaces the older `@app.on_event("startup")`.

```python
    @app.api_route("/api/{path:path}", methods=PROXY_METHODS, include_in_schema=False)
    async def proxy(request: Request) -> Response:
        rule = match_route(request.url.path)
        decision = app.state.limiters[rule.rate_limit].check(...)
        ...
        identity = None
        if rule.auth is not AuthMode.PUBLIC:
            identity = authenticate(request.headers.get("authorization"), settings)
            if identity is None and rule.auth is AuthMode.REQUIRED:
                raise missing_token_error()
        body = await read_body_limited(request, settings.max_body_bytes)
        return await forward(...)
```
One catch-all route (`{path:path}` matches slashes too). The **order of checks is
deliberate, cheapest and most protective first**: route → rate limit (before any crypto, so
a flood is cheap to reject) → authentication → body (only read once the caller is allowed) →
forward. This handler is `async def` because it only awaits network I/O.

### Tests

> **Primer — Faking HTTP with respx**
> The gateway's job is talking to other services, but tests must not need them running.
> **respx** intercepts httpx at the transport layer: `auth_upstream.post(LOGIN).mock(
> return_value=httpx.Response(200, json=...))` makes "auth-service" answer instantly.
> `side_effect=httpx.ConnectError(...)` simulates it being down.
> `route.calls.last.request` lets the test **inspect what the gateway actually sent**,
> which is how we prove headers were stripped or added.

| File | Proves |
|------|--------|
| `unit/test_routing_and_limits.py` | longest prefix; segment boundaries; internal blocked; traversal and malformed paths; bucket burst, block, refill, independence and bounded memory (fake clock) |
| `unit/test_authenticate.py` | guest, valid, case-insensitive scheme, malformed headers, expired (own code), clock-skew leeway; forged, wrong type, non-numeric sub, wrong audience or issuer, garbage, `alg=none` |
| `integration/test_gateway.py` | trusted headers added and spoofed ones stripped; JWT not forwarded; query strings; upstream errors passed through; 401 without calling upstream; identity forwarded; 404/400 safety; 503/504/502 mapping; login rate limit with a separate bucket; 413 by declared length **and** chunked streaming; CORS allowed/denied; security headers; upstream `Cache-Control` respected |

**Result: 53 tests, 99 % coverage.**

---

## Part D — Proving it end to end

### `scripts/smoke-test.ps1`

Unit tests prove parts. Integration tests prove one service with fakes around it. A
**smoke test** proves the *real* pieces work together over real HTTP: "turn it on and check
nothing is smoking". Ours runs 16 checks against the live gateway: register → duplicate →
wrong password → login → `/me` → no-token 401 → rotation → reuse detection → seeded demo
login → logout → internal route hidden → direct call without key rejected → spoofed identity ignored.

`Invoke-Api` exists because Windows PowerShell's `Invoke-WebRequest` **throws** on any
4xx/5xx. We catch `WebException` and read the status and the error body
(`$_.ErrorDetails.Message`), because testing error responses is half the point.

### Tracing one request through two services

We restarted both services with output captured and sent one login with
`X-Request-ID: trace-demo-42`. Searching both logs for that ID returned:

```json
{"service": "auth-service", "logger": "app.services.auth", "message": "login succeeded", "request_id": "trace-demo-42", "user_id": 1}
{"service": "auth-service", "logger": "insurewise.access", "message": "request completed", "request_id": "trace-demo-42", "status": 200, "duration_ms": 136.78}
{"service": "api-gateway", "logger": "httpx", "message": "HTTP Request: POST http://127.0.0.1:8001/api/v1/auth/login \"HTTP/1.1 200 OK\"", "request_id": "trace-demo-42"}
{"service": "api-gateway", "logger": "insurewise.access", "message": "request completed", "request_id": "trace-demo-42", "status": 200, "duration_ms": 174.62}
```
Reading it:
- auth-service spent ~137 ms, mostly the deliberately slow Argon2 verification.
- The gateway's total was ~175 ms, so proxying added ~38 ms (the first connection and
  process warm-up. Later requests reuse the pooled connection).
- **One ID ties four log lines in two processes together.** This is distributed tracing in
  its simplest form. Tools like OpenTelemetry generalise it with spans and timing trees.

---

## Commands used in this phase

```powershell
# library
cd libs\insurewise-common
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q --cov=insurewise_common

# auth-service
cd ..\..\services\auth-service
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m alembic init alembic
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "create users and refresh tokens"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic downgrade base
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\python.exe -m ruff format .
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest -q --cov=app --cov-report=term-missing

# api-gateway
cd ..\api-gateway
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q --cov=app

# everything together
cd ..\..
.\scripts\run-all.ps1
.\scripts\smoke-test.ps1
.\scripts\status.ps1
.\scripts\stop-all.ps1
```

## Try it yourself

```powershell
.\scripts\run-all.ps1
$login = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/auth/login `
    -ContentType 'application/json' -Body '{"email":"demo@insurewise.in","password":"Password@123"}'
$login.tokens.access_token            # paste it into https://jwt.io to read the claims
Invoke-RestMethod http://127.0.0.1:8000/api/v1/auth/me -Headers @{ Authorization = "Bearer $($login.tokens.access_token)" }
```
Then open <http://127.0.0.1:8001/docs>, click **Authorize**, paste `INTERNAL_API_KEY` from
`.env`, and try the endpoints directly.

## Check yourself

1. Why is `default=utcnow` correct and `default=utcnow()` a bug?
2. What does `db.flush()` do that `db.commit()` does not, and the other way round?
3. The app checks for an existing email before inserting. Why do we still need a UNIQUE constraint?
4. Why is SHA-256 acceptable for refresh tokens but not for passwords?
5. An attacker sends a JWT with header `{"alg": "none"}`. What stops it?
6. What happens when a refresh token is used twice, and why is that the right reaction?
7. Why does the gateway delete the client's `X-User-Id` header before forwarding?
8. `GET /api/v1/auth/%2e%2e/internal/users/1`: what does the gateway answer, and why?
9. Why is CORS not a security control for the API server itself?
10. A request returns 504. Is it safe to retry a payment request automatically?
11. Why are auth-service endpoints `def` while the gateway's proxy is `async def`?
12. Why must migrations not import application code?

<details><summary>Answers</summary>

1. With `utcnow` the function is called for every insert. With `utcnow()` it is called
   once at import, and every row gets the same timestamp.
2. `flush` sends pending SQL inside the open transaction (IDs become available) without
   making it permanent. `commit` makes the whole transaction permanent and visible to others.
3. Two concurrent requests can both pass the check (a race). Only the database constraint
   is atomic.
4. Refresh tokens are 384-bit random values, so guessing is impossible regardless of hash
   speed. Passwords are low-entropy, and slow hashing is what makes guessing them expensive.
5. Both verifiers pass `algorithms=["HS256"]`. The verifier, not the token, decides the
   algorithm, so the token is rejected.
6. All of the user's refresh tokens are revoked. Two parties hold the token and we cannot
   tell which one is legitimate, so everyone must log in again.
7. Otherwise any client could claim to be any user. Services trust that header because only
   the gateway sets it.
8. 400 `INVALID_PATH`. The decoded path contains `..`, which could normalise into an
   internal route.
9. The browser enforces it to protect users. Non-browser clients ignore it entirely.
10. No. The upstream may already have processed it. Payments use idempotency keys (Phase 6).
11. auth-service uses blocking SQLAlchemy calls, which belong in `def` (thread pool). The
    gateway only awaits non-blocking httpx calls.
12. Migrations are frozen history and must keep working after the app code changes or is deleted.
</details>

## Glossary additions
ORM · Engine · Session · Unit of work · Flush · TypeDecorator · Naive vs aware datetime ·
Migration · Autogenerate · Batch mode · Pydantic model · Mass assignment · Password hashing ·
Salt · Argon2id · User enumeration · JWT · Claims · Access token · Refresh token · Token
rotation · Reuse detection · Race condition · Reverse proxy · API gateway · Path traversal ·
Hop-by-hop header · X-Forwarded-For · CORS · Preflight · Same-origin policy · Clickjacking ·
Token bucket · Leeway (clock skew) · Lifespan · respx · Smoke test · 502/503/504 ·
Defence in depth · Distributed tracing
