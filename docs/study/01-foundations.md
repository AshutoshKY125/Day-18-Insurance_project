# Phase 01 — Foundations: repository skeleton, shared library, scripts

**You will learn:** monorepos; git ignore and line-ending rules; editor and lint config;
environment variables and secrets; Python packaging and editable installs; context
variables; structured logging; error envelopes and HTTP status codes; timing attacks;
why money is never a float; pagination; HTTP timeouts and retries; liveness vs readiness;
ASGI middleware; FastAPI dependencies; Flask request hooks; pytest; PowerShell scripting;
ADRs.

**Prerequisites:** [Chapter 00](00-introduction.md).

**Files covered:**
- Root: `.gitignore`, `.gitattributes`, `.editorconfig`, `ruff.toml`, `.env.example`, `README.md`
- `libs/insurewise-common/`: `pyproject.toml`, `README.md`, all modules in
  `src/insurewise_common/`, all tests in `tests/`
- `scripts/`: `_common.ps1`, `setup.ps1`, `run-all.ps1`, `stop-all.ps1`, `status.ps1`,
  `test-all.ps1`, `seed-all.ps1`
- `docs/`: `architecture.md`, `adr/*.md`

---

## Part A — The repository

> **Primer — Monorepo**
> A *monorepo* keeps many projects (here: 9 services, a library, a frontend) in **one**
> git repository. The alternative, *polyrepo*, gives each service its own repository.
> **Monorepo pros:** one clone, atomic changes across services (change the library and
> every service in one commit), shared tooling (one `ruff.toml`, one set of scripts).
> **Cons:** the repo grows large, and CI has to be smart enough to test only what changed.
> Google, Meta and many start-ups use monorepos. Microservices are about *runtime*
> independence (separate processes, databases and deployments), not about separate repositories.

We ran `git init -b main` to create the repository with `main` as the default branch name
(GitHub's default), and `git config core.autocrlf false` so that `.gitattributes` alone
controls line endings (explained below).

### `.gitignore`

**Purpose.** Lists files git must never track.

**Walk-through.**

```gitignore
.env
.env.*
!.env.example
```
- `.env` holds real secrets. If it is committed once, it stays in the git history forever,
  even after deletion, and bots scan GitHub for leaked keys within minutes.
- `.env.*` also ignores variants like `.env.production`.
- `!` means *except*: `.env.example` (safe placeholders) **is** committed, so others know
  which settings exist.

```gitignore
__pycache__/
*.py[cod]
.venv/
.pytest_cache/
.ruff_cache/
.coverage
htmlcov/
```
These are **generated** files: bytecode caches, virtual environments and test/coverage
output. Anything that can be regenerated from source does not belong in git. A `.venv`
also contains machine-specific absolute paths, so it would not work on anyone else's
computer anyway.

```gitignore
*.db
outbox/
uploads/
.run/
data/sample-policies/*.pdf
docs/*.pdf
```
Runtime data (SQLite databases, simulated emails, uploaded PDFs, PID files) and generated
outputs (sample PDFs, the final study PDF). Scripts recreate them.

```gitignore
.claude/settings.local.json
```
Personal Claude Code permissions. The *skills* in `.claude/skills/` are shared and stay tracked.

### `.gitattributes`

> **Primer — Line endings**
> A text file marks "new line" with invisible characters: **LF** (`\n`) on Linux/macOS,
> **CRLF** (`\r\n`) on Windows. Mixed endings cause noisy diffs (every line looks changed)
> and broken shell scripts (`bash` chokes on `\r`).

```gitattributes
* text=auto eol=lf
*.ps1  text eol=crlf
*.pdf  binary
```
- Line 1: git detects text files, stores them with LF in the repository, and checks them
  out with LF.
- Line 2: PowerShell scripts are the exception. They are checked out with CRLF because
  Windows PowerShell 5.1 and some Windows tools expect it.
- `binary`: never touch line endings or show text diffs for PDFs, images or databases.

**Why this way.** Without `.gitattributes`, each developer's `core.autocrlf` setting
decides, and two developers can fight over every line. This file makes the repository
decide.

### `.editorconfig`

**Purpose.** Tells any editor (VS Code, PyCharm, Notepad++…) the basic formatting
rules: UTF-8, final newline, 4-space indent for Python, 2 for JS/JSON/YAML, CRLF for `.ps1`.
`root = true` stops the editor from looking for further `.editorconfig` files in parent folders.
`[*.md] trim_trailing_whitespace = false` exists because in Markdown two trailing spaces
mean a line break.

### `ruff.toml`

> **Primer — Linter vs formatter**
> A **formatter** rewrites code layout (spaces, quotes, line wrapping) so everyone's code
> looks the same and diffs show only real changes. A **linter** reads code and reports
> likely *problems*: unused imports, undefined names, security smells, bad patterns.
> **Ruff** does both and is written in Rust, so it is 10–100× faster than the older
> Python tools it replaces (black, flake8, isort, pyupgrade, bandit).

```toml
line-length = 100
target-version = "py312"
extend-exclude = [".venv", "alembic/versions"]
```
- 100 characters is a common modern compromise (black's default is 88, PEP 8 says 79).
- `target-version` tells ruff which syntax is allowed. `py312` lets it suggest modern
  forms like `class Page[T]`.
- Generated migration files are excluded: we did not write them by hand.

```toml
[lint]
select = ["E", "W", "F", "I", "B", "UP", "N", "S", "SIM", "RUF"]
ignore = ["B008"]
```
Each letter group is a rule family (explained in the inline comments). Notable ones:
`S` = *bandit* security checks (hard-coded passwords, `assert` used for security, weak
random), `B` = *bugbear* likely-bug patterns. `B008` warns against function calls in
default arguments, but `Depends(...)` in defaults is exactly how FastAPI is designed to
be used, so we ignore it.

```toml
[lint.per-file-ignores]
"**/tests/**" = ["S101", "S105", "S106"]
"**/seed.py" = ["S311"]
```
In tests, `assert` is the whole point (S101) and fake passwords are fine (S105/S106).
Seed scripts may use `random` (S311 warns that `random` is not cryptographically secure,
which matters for tokens, not for dummy data).

**Why one file at the root?** Ruff searches upward from each file for its config, so all
nine services and the library share these rules automatically.

### `.env.example`

> **Primer — Environment variables & 12-factor config**
> An *environment variable* is a named value the operating system passes to a program
> (`$env:JWT_SECRET` in PowerShell). The [Twelve-Factor App](https://12factor.net/config)
> methodology says configuration that differs between environments (laptop, staging,
> production), such as URLs, secrets and feature flags, must come from the environment,
> **not** from code. Then the same build runs everywhere and secrets never enter git.
> A `.env` file is a developer convenience: a text file of `KEY=value` lines that a
> library loads into settings at start-up.

```dotenv
JWT_SECRET=change-me-local-dev-only-jwt-secret-0123456789
INTERNAL_API_KEY=change-me-local-dev-only-internal-key
PAYMENT_WEBHOOK_SECRET=change-me-local-dev-only-webhook-secret
LOG_LEVEL=INFO
ENVIRONMENT=local
```
- These are the **shared** values that several services must agree on (for example, the
  gateway must verify JWTs with the same secret auth-service signs them with).
- The `change-me…` values are placeholders. `setup.ps1` replaces every value starting with
  `change-me` with 64 random characters when it creates your real `.env`.
- Layering (CLAUDE.md §3): each service reads the root `.env`, then its own
  `services/<name>/.env` (service values win), and real environment variables override
  both. Docker passes real environment variables, so no `.env` files are needed in containers.

---

## Part B — The shared library `libs/insurewise-common`

**Why a library at all?** See ADR 0006. Nine services need the same plumbing. Copying it
nine times guarantees the copies drift apart. The rule is strict: **technical code only,
no business logic.**

### `pyproject.toml`

> **Primer — Python packaging**
> A *package* is a folder of modules with an `__init__.py`. A *distribution* is that
> package made installable with `pip`. `pyproject.toml` (PEP 518/621) is the modern,
> standard file that describes a distribution: its name, version, dependencies and which
> *build backend* turns the source into something installable.
> An **editable install** (`pip install -e path`) does not copy the code into
> `site-packages`. It installs a pointer to your source folder, so edits take effect
> immediately without reinstalling. That is ideal for a library developed alongside the
> services that use it.

```toml
[build-system]
requires = ["setuptools>=75"]
build-backend = "setuptools.build_meta"
```
pip reads this first. It installs `setuptools` in an isolated build environment and asks
it to build the package.

```toml
[project]
name = "insurewise-common"
requires-python = ">=3.12"
dependencies = [
    "pydantic>=2.10,<3",
    "httpx>=0.28,<1",
]
```
- The **distribution** name uses a hyphen (`insurewise-common`). The **import** name uses
  an underscore (`insurewise_common`), because hyphens are not valid in Python identifiers.
- **Ranges, not pins.** A *library* says "I work with pydantic 2.10 up to (not including)
  3". The *application* (each service) then pins one exact version in its
  `requirements.txt`. If the library pinned exact versions too, two libraries pinning
  different versions of pydantic could never be installed together ("dependency hell").
- `<3` guards against the next **major** version, which by semantic versioning may break APIs.

```toml
[project.optional-dependencies]
fastapi = ["fastapi>=0.115"]
flask = ["flask>=3.0"]
dev = [...]
```
*Extras.* `pip install -e "..\..\libs\insurewise-common[flask]"` installs the core plus
Flask only. A Flask service never downloads FastAPI.

```toml
[tool.setuptools.packages.find]
where = ["src"]
```
> **Primer — The `src/` layout**
> The code lives in `src/insurewise_common/`, not directly in `insurewise_common/`. This
> stops Python from accidentally importing the *source folder* (because it sits in the
> current directory) instead of the *installed* package. With `src/`, the tests really
> test the package as installed, so packaging mistakes are caught early.

### `src/insurewise_common/__init__.py`

Marks the folder as a package and holds `__version__`. The module docstring states the
library's scope rule, so anyone opening the package sees the "no business logic" boundary first.

### `headers.py`

```python
REQUEST_ID_HEADER = "X-Request-ID"
INTERNAL_KEY_HEADER = "X-Internal-Key"
USER_ID_HEADER = "X-User-Id"
USER_ROLE_HEADER = "X-User-Role"
IDEMPOTENCY_KEY_HEADER = "Idempotency-Key"
```
**Why constants?** A typo in a string (`"X-Request-Id"` vs `"X-Request-ID"`) fails
silently. A typo in a constant name fails loudly with a `NameError`. HTTP header names
are case-insensitive on the wire, but one spelling keeps code and logs searchable.
The `X-` prefix marks a custom header (a historical convention: RFC 6648 deprecates it
for new *standards*, but it is still common for private headers).

### `context.py`

> **Primer — Request ID (correlation ID)**
> One click in the browser may touch the gateway, order-service, catalogue-service and
> payment-service. If each writes logs independently, how do you find the four log lines
> that belong to *that* click among millions? Give the click a unique ID at the entry
> point, pass it along in a header on every hop, and print it in every log line. Then
> searching for `request_id=9f2c…` shows the whole journey.

> **Primer — `ContextVar`**
> FastAPI runs many requests **concurrently on one thread** using `async`/`await`. A
> normal global variable `current_request_id = ...` would be overwritten by whichever
> request ran last. `threading.local()` does not help either, because it is the same
> thread. A `contextvars.ContextVar` gives **each asyncio task** (and each thread) its own
> value. Each request runs in its own task, so each request sees its own ID.

```python
_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
```
Module-level and "private" (leading underscore). Other code uses the functions below,
never the variable directly, so the storage could change without breaking callers.

```python
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
```
**Security.** The incoming header is controlled by whoever sends the request. Without
validation, someone could send `X-Request-ID: abc"}\n{"level":"CRITICAL"...` and forge
log lines (*log injection*). We accept only 1–64 letters, digits, dot, underscore and
hyphen. Anything else is replaced with a fresh ID.

```python
def new_request_id() -> str:
    return uuid.uuid4().hex
```
`uuid4()` is 122 random bits, so collisions are practically impossible. `.hex` gives 32
characters without hyphens.

```python
def set_request_id(value: str | None):
    """Set the current request ID and return a token that can restore the old value."""
    return _request_id.set(value)


def reset_request_id(token) -> None:
    """Restore the request ID that was active before :func:`set_request_id`."""
    _request_id.reset(token)
```
`set()` returns a **token** that remembers the previous value. `reset(token)` restores
it. This is cleaner than setting `None` afterwards, because nested contexts restore
correctly.

### `logging_setup.py`

> **Primer — Structured logging**
> Classic logs are free text: `INFO 10:15 user 7 registered`. To find all errors for
> user 7 you need fragile regexes. *Structured* logs are data, one JSON object per line:
> `{"level":"INFO","message":"user registered","user_id":7,"request_id":"9f2c"}`.
> Log platforms (ELK, Loki, Datadog, CloudWatch) index the fields, so you can query
> `user_id=7 AND level=ERROR`.

```python
_STANDARD_ATTRS = frozenset(
    vars(logging.LogRecord("", logging.INFO, "", 0, "", None, None)).keys()
) | {"message", "asctime", "taskName"}
```
Python's logger stores everything about a log call on a `LogRecord` object. When you call
`logger.info("x", extra={"user_id": 7})`, `user_id` becomes an attribute of that record.
To find the *extra* fields, we build a blank record, collect the names of the attributes
every record has, and later copy only the **other** attributes into the JSON.

```python
class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "message": record.getMessage(),
        }
```
- A **Formatter** turns a record into text. A **Handler** decides where the text goes.
- Timestamps are **UTC** with milliseconds and an explicit `+00:00`. Servers in different
  time zones then still sort correctly. India is UTC+05:30, and converting is the
  viewer's job.
- `getMessage()` applies `%`-style arguments (`logger.info("hi %s", name)`).
- `service` is added to every line because, in a central log store, lines from nine
  services are mixed together.

```python
        request_id = getattr(record, "request_id", None) or get_request_id()
```
Prefer an ID passed explicitly with `extra=` (error handlers do this, see later), and fall
back to the context variable.

```python
        return json.dumps(payload, default=str, ensure_ascii=False)
```
`default=str` converts non-JSON types (datetime, Decimal, UUID) to strings instead of
raising, because a logger must never crash the app. `ensure_ascii=False` keeps `₹` and
Hindi names readable instead of `₹`.

```python
def configure_logging(service_name: str, level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    ...
    root.handlers.clear()
    root.addHandler(handler)
```
- Logs go to **stdout** (factor XI of 12-factor). Docker and Kubernetes collect stdout,
  so the app never manages log files or rotation.
- `handlers.clear()` makes the function safe to call twice (no duplicated lines).

```python
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "werkzeug"):
        framework_logger = logging.getLogger(name)
        framework_logger.handlers.clear()
        framework_logger.propagate = True
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
```
Loggers form a tree by dotted name (`uvicorn.access` is a child of `uvicorn`, which is a
child of root). Uvicorn and Werkzeug (Flask's server) attach their own plain-text
handlers. We remove them and set `propagate = True` so their records flow up to our root
JSON handler. Their *access* logs are silenced because our middleware writes a richer
access line (with request ID and duration).

### `privacy.py`

```python
def mask_email(email): ... return f"{local[:1]}***@{domain}"
def mask_phone(phone): ... return "*" * 6 + digits[-4:]
```
**Why.** Logs are copied widely and kept for a long time. India's **DPDP Act 2023** and the
EU's GDPR both require minimising personal data. Masking keeps logs useful
("which domain?", "which last 4 digits?") without exposing full identifiers.
`split("@", 1)` splits only on the first `@`. The functions return `"***"` for empty
or malformed input instead of raising, because they are called while logging.

### `errors.py`

> **Primer — HTTP status codes**
> The first digit tells the class: **2xx** success (200 OK, 201 Created, 204 No Content),
> **4xx** *client* error, where the request is wrong and retrying it unchanged will fail again
> (400 Bad Request, 401 Unauthorized = "who are you?", 403 Forbidden = "I know who you
> are, and no", 404 Not Found, 409 Conflict, 422 Unprocessable, 429 Too Many Requests), and
> **5xx** *server* error, where it is not the client's fault and a retry may work (500, 502, 503, 504).

> **Primer — Error envelope**
> If every endpoint returns errors in a different shape, the frontend needs special-case
> code everywhere. An *envelope* is one fixed shape for all errors:
> `{"error": {"code", "message", "details", "request_id"}}`. `code` is a stable
> machine-readable string the frontend can branch on. `message` is for humans and may be
> reworded. `request_id` lets a user report "it failed, ID 9f2c…" and support can find the logs.

```python
class AppError(Exception):
    status_code: int = 500
    code: str = "INTERNAL_ERROR"
    default_message: str = "An unexpected error occurred."

    def __init__(self, message=None, *, code=None, details=None) -> None:
        self.message = message or self.default_message
        if code:
            self.code = code
        self.details = details or {}
        super().__init__(self.message)
```
- **Class attributes** hold defaults per error type. Subclasses override them
  (`NotFoundError.status_code = 404`).
- The `*` makes `code` and `details` **keyword-only**: `NotFoundError("msg", code="X")` is
  allowed but `NotFoundError("msg", "X")` is not, which prevents argument mix-ups.
- `self.code = code` creates an **instance** attribute that shadows the class attribute
  for this one exception only. The test `test_error_envelope_and_overrides` proves the class
  default stays unchanged.
- `super().__init__(self.message)` makes `str(exc)` show the message in tracebacks.

**Why domain exceptions instead of `HTTPException`?** Business code
(`services/pricing.py`) should not know it is running behind HTTP. It might run in a
seed script or a background job. It raises `NotFoundError`, and *one* handler per
framework converts that to HTTP. This is the layering rule of CLAUDE.md §6.

`STATUS_TO_CODE` maps statuses the *framework* raises (unknown route → 404, wrong
method → 405) to our codes, so even those errors use the envelope.

### `security.py`

```python
@dataclass(frozen=True, slots=True)
class CurrentUser:
    id: int
    role: str = "customer"
```
- `dataclass` generates `__init__`, `__repr__` and `__eq__`.
- `frozen=True` makes it immutable, so no code can accidentally change who the user is mid-request.
- `slots=True` uses less memory and rejects typos like `user.idd = 3`.

> **Primer — Timing attack**
> `a == b` on strings stops at the first different character. Comparing a guess that
> starts with the right character takes a few nanoseconds longer than one that does not.
> With enough requests and statistics, an attacker can recover a secret one character at
> a time by measuring response times. `hmac.compare_digest` always examines every
> character, so the time leaks nothing.

```python
def keys_match(provided: str | None, expected: str) -> bool:
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.encode(), expected.encode())
```
The empty check matters: if a misconfigured service had `expected = ""`, a request with
no header must **not** match it.

```python
def parse_user(user_id, role) -> CurrentUser | None:
    if not user_id:
        return None
    try:
        uid = int(user_id)
    except ValueError as exc:
        raise UnauthorizedError("Malformed user identity header.") from exc
    if uid <= 0:
        raise UnauthorizedError(...)
```
`raise … from exc` keeps the original error as `__cause__`, so tracebacks show both.
Non-numeric or non-positive IDs are treated as an authentication failure, never silently
coerced.

The trust model (ADR 0007) in one sentence: **a service believes `X-User-Id` only if the
same request carries the correct `X-Internal-Key`**, because only the gateway knows that
key and only the gateway sets `X-User-Id` after verifying a JWT.

### `money.py`

> **Primer — Why money is never a `float`**
> Floats are binary fractions. `0.1` has no exact binary form (just as 1/3 has no exact
> decimal form), so `0.1 + 0.2 == 0.30000000000000004`. Add GST to ten thousand premiums
> and the total is off by paise, and accounting reconciliation fails. Professional
> systems store money as **integers of the smallest unit** (paise, cents) and use
> **`Decimal`** (exact base-10 arithmetic) only when converting or dividing.

```python
GST_RATE_BPS = 1800
```
A **basis point** (bp) is 1/100 of a percent, so 18 % = 1800 bp. Rates held as integers
are exact too.

```python
def rupees_to_paise(amount: Decimal | int | str) -> int:
    if isinstance(amount, float):
        raise TypeError("Use str or Decimal for money, never float.")
    value = Decimal(str(amount)) * PAISE_PER_RUPEE
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
```
- Rejecting `float` is *fail-fast*: the bug surfaces where it is introduced.
- `Decimal(str(amount))` makes a string first, because `Decimal(0.1)` would capture the float error.
- `quantize(Decimal("1"))` rounds to a whole number of paise. `ROUND_HALF_UP` is
  commercial rounding (0.5 → 1). Python's default is *banker's rounding* (0.5 → 0, 1.5 → 2),
  which surprises users on invoices.

```python
def gst_breakup(base_premium_paise: int, rate_bps: int = GST_RATE_BPS) -> tuple[int, int]:
    gst = apply_rate_bps(base_premium_paise, rate_bps)
    return gst, base_premium_paise + gst
```
GST is computed once, rounded, then added. Total = base + GST always holds exactly, so
an invoice never shows numbers that do not add up.

```python
def format_inr(paise: int, *, with_symbol: bool = True) -> str:
```
Indian grouping is 3 digits, then 2s: `1,23,45,678` (lakh/crore), not `12,345,678`. The
loop peels two digits at a time from the left part (`head`) after reserving the last
three (`tail`). The tests cover 0, below ₹1, a thousand, a lakh, a crore and negatives.

### `pagination.py`

> **Primer — Pagination**
> Returning all 50,000 rows makes the response slow, uses lots of memory and freezes the
> browser. *Offset pagination* asks for `page` and `page_size` and the database runs
> `LIMIT page_size OFFSET (page-1)*page_size`. Returning `total` lets the UI show
> "Page 2 of 3". (For huge, fast-changing tables, *cursor* pagination is better. Offset is
> simpler and fine here.)

```python
class PageParams(BaseModel):
    page: int = Field(default=1, ge=1, ...)
    page_size: int = Field(default=20, ge=1, le=MAX_PAGE_SIZE, ...)
```
`ge`/`le` are Pydantic constraints (≥, ≤). A client asking for `page_size=1000000` gets a
422 instead of overloading the database: an upper limit is a security control.

```python
class Page[T](BaseModel):
    items: list[T]
    total: int = Field(ge=0)
    ...
    @computed_field
    @property
    def pages(self) -> int:
        return math.ceil(self.total / self.page_size) if self.total else 0
```
> **Primer — Generics (`Page[T]`)**
> `T` is a *type parameter*, a placeholder filled in at use: `Page[ProductOut]`,
> `Page[OrderOut]`. One class serves every list endpoint, while editors and FastAPI's
> OpenAPI docs still know the exact item type. `class Page[T]` is the Python 3.12 syntax
> (PEP 695) for what older code wrote as `class Page(BaseModel, Generic[T])`.

`@computed_field` puts a derived value into the JSON output. It is never stored, so it can
never disagree with `total`.

### `http_clients.py`

> **Primer — Timeouts and retries**
> If service A calls service B with **no timeout** and B hangs, A's worker waits forever.
> As requests pile up, A runs out of workers and hangs too, then whoever calls A does the
> same. This is a **cascading failure**. A timeout turns "hang" into a fast, handleable error.
> **Retries** help with brief blips (a container restarting). Retrying is only safe when
> repeating the request cannot do harm. A request that never *connected* never reached the
> server, so it is always safe to retry. A POST that timed out *after* being sent may
> already have charged a card, which is why payments use idempotency keys (Phase 6).

```python
DEFAULT_TIMEOUT = httpx.Timeout(5.0, connect=2.0)
DEFAULT_CONNECT_RETRIES = 2
```
5 s for the whole read/write, but only 2 s to establish the connection: a dead host
should fail fast.

```python
def build_async_client(base_url, internal_key, *, timeout=DEFAULT_TIMEOUT, retries=...):
    return httpx.AsyncClient(
        base_url=base_url,
        headers=_base_headers(internal_key),
        timeout=timeout,
        transport=httpx.AsyncHTTPTransport(retries=retries),
        event_hooks={"request": [_add_request_id_async]},
    )
```
- `base_url` lets callers write `client.get("/api/v1/products")`.
- `AsyncHTTPTransport(retries=2)` retries **connection** errors only, which is exactly the
  safe kind described above.
- **Event hooks** run on every outgoing request. `_add_request_id` copies the current
  request ID from the context variable into the `X-Request-ID` header, which is how the ID
  hops from service to service without every caller remembering to add it.
- The hook does not overwrite an `X-Request-ID` the caller set explicitly (tested).
- Clients should be **created once and reused**. Each client keeps a connection pool, and
  re-opening TCP/TLS connections on every call is slow.

### `health.py`

> **Primer — Liveness vs readiness**
> Orchestrators (Docker, Kubernetes) poll two different questions.
> **Liveness, `/health`: "Is the process alive?"** If it fails, the container is *restarted*.
> **Readiness, `/ready`: "Can it serve traffic now?"** If it fails, traffic is *withheld*
> but the process keeps running.
> Liveness must **not** check the database. If the DB goes down, restarting all nine
> services would not fix it and would create a restart storm. Readiness *should* check it,
> so load balancers stop sending requests that would fail anyway.

```python
def run_checks(checks):
    for name, check in checks.items():
        try:
            check()
            results[name] = "ok"
        except Exception:
            logger.warning("readiness check failed", extra={"check": name}, exc_info=True)
            results[name] = "fail"
```
A broad `except Exception` is normally a smell, but here the *job* is to turn any failure
into a "fail" report. The probe itself must never crash. The failure is still logged with
its traceback (`exc_info=True`).

```python
def sqlalchemy_check(engine):
    def check() -> None:
        from sqlalchemy import text
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    return check
```
- A **closure**: the inner function remembers `engine`. It returns a zero-argument
  function, which is the shape `run_checks` expects.
- `SELECT 1` is the cheapest possible query that proves the DB accepts connections.
- The import is *inside* the function so the gateway (which has no database and no
  SQLAlchemy) can import `health.py` without an error.

### `fastapi_support.py`

> **Primer — ASGI**
> **ASGI** (Asynchronous Server Gateway Interface) is the contract between a Python web
> *server* (uvicorn) and a web *application* (FastAPI/Starlette). An ASGI app is just an
> async callable `app(scope, receive, send)`:
> `scope` is a dict describing the connection (type, method, path, headers),
> `receive()` gets incoming body chunks,
> and `send(message)` emits the response, first `http.response.start` (status + headers),
> then one or more `http.response.body`.
> Its older synchronous sibling is **WSGI**, which Flask uses.

> **Primer — Middleware**
> Middleware wraps the application like layers of an onion. Each request passes through
> every layer on the way in, and each response on the way out. Middleware suits concerns
> that apply to *every* request: request IDs, timing, CORS, compression.

```python
class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
```
The middleware *is* an ASGI app wrapping another ASGI app. Non-HTTP scopes (`lifespan`
start-up/shutdown events, websockets) pass straight through.

```python
        incoming = Headers(scope=scope).get(REQUEST_ID_HEADER)
        request_id = sanitize_request_id(incoming) or new_request_id()
        scope.setdefault("state", {})["request_id"] = request_id
        token = set_request_id(request_id)
```
- `Headers(scope=scope)` is a case-insensitive view of the raw header list.
- Storing the ID in `scope["state"]` makes it available as `request.state.request_id`.
  This matters because exception handlers for *unexpected* errors run **outside** this
  middleware (in Starlette's outermost `ServerErrorMiddleware`), after our `finally` block
  has reset the context variable. `request.state` survives, the context variable does not.

```python
        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)
```
We cannot edit the response after it is sent, so we wrap `send`: when the start message
goes out, we note its status (for the access log) and add the header. `nonlocal` lets
the inner function assign to the outer variable.

```python
        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            access_logger.info("request completed", extra={...})
            reset_request_id(token)
```
`finally` runs whether the app succeeded or raised, so every request gets exactly one access
line. `status_code` starts at 500 so a crash before any response is logged as a failure.
`time.perf_counter()` is a monotonic high-resolution clock suited to measuring durations
(wall-clock time can jump when the system clock is adjusted).

**Why pure ASGI instead of `@app.middleware("http")`?** That decorator uses
`BaseHTTPMiddleware`, which is slower, has had bugs with streaming responses and
background tasks, and runs the endpoint in a separate task. Context variables flow *down*
into that task, but anything the endpoint changes in the context is invisible back in the
middleware. Pure ASGI runs everything in one task and has none of these problems.

**The exception handlers.**

```python
    @app.exception_handler(AppError)
    async def handle_app_error(request, exc):
        return _error_response(request, exc.status_code, exc.code, exc.message, exc.details)
```
FastAPI looks up handlers by exception class (including parent classes), so one handler
covers `NotFoundError`, `ConflictError` and all the others.

```python
    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request, exc):
        fields = jsonable_encoder(_clean_validation_errors(list(exc.errors())))
```
FastAPI validates request bodies with Pydantic *before* calling your endpoint. Its default
error includes the `input` that failed, so a bad login body would echo the **password** back
and possibly into logs and proxies. `_clean_validation_errors` keeps only
`loc` (where), `msg` (what) and `type` (which rule). `jsonable_encoder` converts any
leftover non-JSON values.

```python
    @app.exception_handler(StarletteHTTPException)
```
Catches framework-raised errors: unknown route (404), wrong method (405). We register
Starlette's class, not FastAPI's subclass, so errors raised inside Starlette's router
are caught too.

```python
    @app.exception_handler(Exception)
    async def handle_unexpected(request, exc):
        error_logger.exception("unhandled error", extra={"request_id": _request_id_of(request)})
        return _error_response(request, 500, "INTERNAL_ERROR", "An unexpected error occurred.")
```
The last line of defence. `logger.exception` logs the full traceback **for developers**.
The client gets a generic message, because tracebacks reveal file paths, library versions
and sometimes data, all of which help attackers. The test
`test_unexpected_error_is_500_without_leaking` checks that the secret text never reaches
the response.

> **Primer — Dependency injection (FastAPI `Depends`)**
> Instead of an endpoint fetching what it needs (DB session, current user, settings)
> itself, it *declares* parameters, and the framework builds and supplies them:
> `def me(user: CurrentUser = Depends(require_user))`. Benefits: reuse (write the auth
> logic once), testability (tests can override any dependency), and readability (the
> signature says what the endpoint needs).

```python
def internal_key_guard(get_expected_key: KeyProvider) -> Callable[..., None]:
    def guard(provided: str | None = Security(internal_key_scheme)) -> None:
        verify_internal_key(provided, get_expected_key())
    return guard
```
- A **factory**: it returns a dependency function configured for one service.
- It takes a *function* that returns the key, not the key itself. Settings can then be
  replaced in tests, and the current value is read on every request.
- *(Updated in Phase 2.)* The header is declared as an OpenAPI **security scheme**
  (`APIKeyHeader`), which gives every service's `/docs` page an **Authorize** button.
  Chapter 02 §A.3 explains the change.

`current_user_dependency(..., required=False)` returns `None` for guests. The policy
analyzer uses this: anyone can analyse a PDF, but logged-in users get their history saved.

`build_health_router` returns an `APIRouter` with `/health` and `/ready`.
`run_in_threadpool` runs the blocking DB check in a worker thread. Calling blocking code
directly inside `async def` would freeze the event loop, and with it **every** request on
that process.

### `flask_support.py`

Same features, the Flask way. Comparing the two files is the fastest way to learn the
frameworks' differences.

| Concern | FastAPI | Flask |
|---------|---------|-------|
| Per-request setup/teardown | ASGI middleware | `before_request`, `after_request`, `teardown_request` hooks |
| Per-request storage | `request.state`, context var | `flask.g` (an object that lives for one request) |
| Error → response | `@app.exception_handler(Cls)` | `@app.errorhandler(Cls)` |
| Reusable auth | `Depends(dependency)` | decorator `@require_internal_key(...)` or a helper called in the view |
| Grouping routes | `APIRouter` | `Blueprint` |
| Validation errors | `RequestValidationError` (automatic) | `pydantic.ValidationError` raised by `Model.model_validate(...)` in the view |

```python
    @app.before_request
    def start_request_context() -> None:
        incoming = request.headers.get(REQUEST_ID_HEADER)
        g.request_id = sanitize_request_id(incoming) or new_request_id()
        g.request_started = time.perf_counter()
        g.request_id_token = set_request_id(g.request_id)
```
`request` and `g` look like globals but are **context-local proxies**: Flask makes them
point at the current request's objects, per thread.

```python
    @app.teardown_request
    def clear_request_context(_exc: BaseException | None) -> None:
        token = g.pop("request_id_token", None)
        if token is not None:
            reset_request_id(token)
```
`teardown_request` runs **always**, even after errors, so it is the right place for
cleanup. `after_request` is skipped if a response could not be produced.

```python
def require_internal_key(get_expected_key: KeyProvider):
    def decorator(view):
        @functools.wraps(view)
        def wrapper(*args, **kwargs):
            verify_internal_key(request.headers.get(INTERNAL_KEY_HEADER), get_expected_key())
            return view(*args, **kwargs)
        return wrapper
    return decorator
```
> **Primer — Decorators with arguments**
> `@require_internal_key(get_key)` is called **first** with `get_key` and returns the real
> decorator, which receives the view function and returns a `wrapper` that runs the check
> before calling the view. That gives three nested functions: configuration → decoration → call.
> `functools.wraps` copies the view's name onto the wrapper. Flask uses function names as
> endpoint IDs, so without `wraps` two decorated views would both be called "wrapper" and
> Flask would refuse to start.

### The tests (`libs/insurewise-common/tests/`)

> **Primer — pytest essentials**
> **Test discovery:** pytest finds files `test_*.py` and functions `test_*`.
> **Plain `assert`:** pytest rewrites asserts to show both sides on failure.
> **Fixtures:** `@pytest.fixture def client(): ...` builds something a test needs.
> A test receives it by naming a parameter `client`, and each test gets a fresh one.
> **`@pytest.mark.parametrize`** runs one test function with many inputs, so each row
> is reported separately.
> **`pytest.raises(Err)`** asserts that a block raises.
> **Coverage** (`--cov`) reports which lines ran during tests. It tells you what is
> *untested*, not whether tests are *good*.

| File | What it proves |
|------|----------------|
| `test_money.py` | Rounding half-up, float rejected, GST exactness, Indian grouping incl. crores and negatives |
| `test_context_privacy_security.py` | Safe/unsafe request IDs (incl. log-injection attempt), masking, constant-time key check, identity parsing |
| `test_logging_pagination_errors.py` | JSON log shape, request ID + extras + exceptions in logs, `configure_logging` routing, pagination limits, envelope shape, per-instance code override |
| `test_fastapi_support.py` | A tiny FastAPI app with every helper installed: health/ready (incl. 503), request-ID echo, every error type → envelope, no input echo, no traceback leak, internal key, forged identity rejected |
| `test_flask_support.py` | The same scenarios for Flask, plus 405 Method Not Allowed |
| `test_http_clients.py` | Default timeouts/headers, request-ID propagation and non-overwrite |

A notable test:

```python
def test_current_user_requires_header_and_key(client):
    assert client.get("/me").status_code == 401
    assert client.get("/me", headers={"X-User-Id": "7"}).status_code == 401
```
The second line is a **negative security test**: someone reaching a service directly and
claiming to be user 7 without the internal key must be rejected. Security properties
deserve explicit tests, because nothing else would notice them breaking.

`TestClient(app, raise_server_exceptions=False)`: by default the test client re-raises
server errors to make debugging easy. Here we want to see the 500 *response* a real client
would get.

**Result:** 73 tests pass, 99 % line coverage.

---

## Part C — PowerShell scripts

> **Primer — PowerShell essentials used here**
> `$var` variables, `@( )` array, `@{ }` hashtable (dictionary), `| Where-Object { $_ … }`
> filters a pipeline (`$_` = current item), `Join-Path` builds paths safely,
> `Push-Location`/`Pop-Location` change directory and come back, `try { } finally { }` guarantees
> cleanup, `[CmdletBinding()] param(...)` declares script parameters (`-Only`, `-Reset`),
> and `[switch]` is an on/off flag.
> **Windows PowerShell 5.1** (built into Windows) has no `&&`/`||` and no `??`, so we use
> `;` and `if`.

### `_common.ps1`

**Purpose.** The single list of components every script uses, plus helpers. Other scripts
**dot-source** it: `. "$PSScriptRoot\_common.ps1"`. The leading `.` runs the file *in the
caller's scope*, so its variables and functions become available, much like an import.
`$PSScriptRoot` is the folder of the running script, so scripts work from any current directory.

```powershell
$Services = @(
    @{ Name = 'api-gateway';  Port = 8000; Framework = 'fastapi'; SeedOrder = 0 }
    ...
)
```
Adding a service = adding one line. `SeedOrder` encodes data dependencies (users before
orders).

```powershell
function Get-ExistingServices {
    param([string[]]$Only)
    $Services | Where-Object {
        (Test-Path (Join-Path $_.Path 'requirements.txt')) -and
        ((-not $Only) -or ($Only -contains $_.Name))
    }
}
```
A service "exists" once its `requirements.txt` does. This is why every script already works
today, when no service exists yet: they simply skip what is not built.

```powershell
function Invoke-Native {
    param([scriptblock]$Command, [string]$What)
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$What failed with exit code $LASTEXITCODE" }
}
```
**An important PowerShell gotcha.** `$ErrorActionPreference = 'Stop'` only affects
PowerShell *cmdlets*. When an external program (`python`, `pip`, `npm`) fails, it returns
a non-zero **exit code** and PowerShell carries on happily. You must check
`$LASTEXITCODE`. Wrapping that in one function means no script forgets it.

```powershell
function New-RandomSecret {
    $bytes = New-Object byte[] 48
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    ([Convert]::ToBase64String($bytes)).Replace('+', '-').Replace('/', '_').TrimEnd('=')
}
```
Uses the operating system's **cryptographically secure** random generator, not
`Get-Random`, which is predictable. 48 bytes = 384 bits of entropy. Base64 is made URL-safe
and `=`-free so the value never confuses `.env` parsing.

**ASCII-only rule.** Windows PowerShell 5.1 reads a `.ps1` file without a byte-order mark
as the legacy ANSI code page, so `₹` or curly quotes would turn into garbage or even
syntax errors. We verified every script with a regex search for non-ASCII bytes and
PowerShell's own parser.

### `setup.ps1`

Steps, in order:
1. **Prerequisites.** `py -3 -c "..."` prints the Python version. `[version]'3.14' -lt
   [version]'3.12'` compares versions properly (string comparison would think "3.9" > "3.12").
2. **Root `.env`.** Only if missing (never overwrite someone's secrets). Each line matching
   `^([A-Z_]+)=change-me` gets a fresh random secret. `$Matches[1]` holds the captured key name.
3. **Library venv** + `pip install -e '.[dev]'`.
4. **Per service:** create `.venv` if missing → install `requirements-dev.txt` (falls back
   to `requirements.txt`) → copy `.env.example` → run Alembic migrations → run the seed.
5. **Frontend:** `npm install`.

It is **idempotent**: safe to re-run, and it repairs what is missing. Scripts that are safe
to re-run are much friendlier than "run once or break".

> **Primer — Virtual environment (venv)**
> A venv is a private folder with its own Python executable and installed packages.
> Without venvs, every project shares one global set of packages, so service A needing
> `pydantic 2.14` and service B needing `2.10` would conflict. One venv per service
> mirrors production, where each service is a separate container with its own dependencies.
> `.\.venv\Scripts\python.exe -m pip ...` uses that venv's Python explicitly, so you never
> need to "activate" it and can never install into the wrong environment.

### `run-all.ps1`

- For each service with a venv, it skips any port already answering `/health` (avoids
  double starts), then:
  ```powershell
  $proc = Start-Process -FilePath 'powershell.exe' `
      -ArgumentList @('-NoExit', '-NoProfile', '-Command', $command) `
      -WorkingDirectory $svc.Path -PassThru
  ```
  This opens a new window. `-NoExit` keeps it open so you can read the logs or a crash
  message. `-NoProfile` skips your personal profile for a predictable environment.
  `-PassThru` returns the process object so we can save its PID. The backtick `` ` `` at
  the end of a line continues the command on the next line.
- The command sets the window title (`$Host.UI.RawUI.WindowTitle`) and starts uvicorn
  (FastAPI, `--reload`) or `flask run --debug` (Flask). Both restart on file save.
- PIDs are saved to `.run\pids.json` (merged with earlier runs).
- It then **polls** `/health` until every service answers or the time limit
  (`-WaitSeconds`, default 40) passes, and prints the `/docs` link for each healthy service.

### `stop-all.ps1`

`taskkill /PID <id> /T /F` kills the **whole process tree**. Closing the window alone
would leave uvicorn's reloader child processes running and holding the port. As a safety
net, `Get-NetTCPConnection -LocalPort <port> -State Listen` finds any process still
listening on an InsureWise port and stops it.

### `test-all.ps1`

Runs `ruff check`, `ruff format --check` and `pytest --cov` for the library and each
service, plus ESLint/Vitest for the frontend, and collects results into a table.
`exit 1` on any failure gives CI (GitHub Actions, Phase 9) a non-zero exit code, which is
how a pipeline knows to fail.

### `seed-all.ps1` and `status.ps1`

`seed-all` sorts services by `SeedOrder` and runs `python -m app.seed [--reset]` in each.
`@seedArgs` is **splatting**: it passes an array's items as separate arguments.
`status` shows a table of Health/Ready per service by calling their endpoints.

---

## Part D — Documentation

### `docs/architecture.md`

Context diagram (who uses the system), container diagram (what runs), the reason behind
each service boundary, sequence diagrams for login, an authenticated call and the purchase
flow, a cross-cutting concerns table, deployment views and **known limitations**. Writing
limitations down is a sign of engineering maturity: it shows the trade-offs were deliberate.

> **Primer — Mermaid**
> A text format for diagrams that GitHub renders automatically inside Markdown:
> ` ```mermaid flowchart LR A --> B ``` `. Diagrams in text can be diffed, reviewed and
> kept in sync with code, unlike images.

### `docs/adr/`

> **Primer — Architecture Decision Record (ADR)**
> A one-page record of a single significant decision: **Context** (forces at play),
> **Decision** (what we chose, and what we rejected), **Consequences** (good and bad).
> ADRs are immutable. To change a decision you write a new ADR that *supersedes* the
> old one, so the history of reasoning is preserved.

| ADR | Decision in one line |
|-----|----------------------|
| 0001 | We record decisions as ADRs |
| 0002 | Nine services. Each boundary justified by load, failure, data or change rhythm |
| 0003 | Each service owns its database. SQLite locally, Postgres in Docker, same code |
| 0004 | Offline, explainable rule engine for clause extraction, behind an `Extractor` interface |
| 0005 | FastAPI for seven services, Flask for two. Pydantic in both |
| 0006 | A small shared library for technical (never business) code |
| 0007 | JWT verified once at the gateway. Services trust identity headers only with the internal key |

---

## Diagram — how the Phase 1 pieces will be used by every service

```mermaid
flowchart LR
    subgraph Service process
        MW[RequestContextMiddleware<br/>or Flask hooks] --> EP[Endpoint]
        EP -->|raise NotFoundError| EH[Exception handlers]
        EP -->|Depends / decorator| SEC[internal key + CurrentUser]
        EP --> CL[http_clients<br/>timeout + retry + X-Request-ID]
        EH --> ENV[error_body envelope]
        MW --> LOG[JsonFormatter -> stdout]
    end
    CL -->|X-Request-ID, X-Internal-Key| Other[Other service]
    Orchestrator -->|/health, /ready| Service
```

## Commands used in this phase

```powershell
git init -b main
git config core.autocrlf false
cd libs\insurewise-common
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q --cov=insurewise_common --cov-report=term-missing
.\.venv\Scripts\python.exe -m ruff format .
.\.venv\Scripts\python.exe -m ruff check .
cd ..\..
.\scripts\setup.ps1
.\scripts\test-all.ps1
.\scripts\status.ps1
.\scripts\run-all.ps1
.\scripts\seed-all.ps1
.\scripts\stop-all.ps1
```

## Check yourself

1. Why is `.env` ignored but `.env.example` committed?
2. Why does the library declare `pydantic>=2.10,<3` while a service pins `pydantic==2.14.4`?
3. Why can't a normal global variable hold the current request ID in FastAPI?
4. A client sends `X-Request-ID: hello world`. What ID do our logs use, and why?
5. What does `hmac.compare_digest` protect against?
6. Why does `rupees_to_paise(10.5)` raise instead of converting?
7. Why must `/health` not check the database?
8. Why do we remove `input` from validation errors?
9. In PowerShell, why is `$ErrorActionPreference = 'Stop'` not enough after `pip install`?
10. What happens if a service receives `X-User-Id: 7` without `X-Internal-Key`?

<details><summary>Answers</summary>

1. `.env` holds real secrets, which would stay in git history forever. `.env.example`
   documents the required settings with safe placeholders.
2. Libraries use ranges so they can be installed alongside other libraries. Applications
   pin exact versions for reproducible builds.
3. Many requests run concurrently on one thread, so a global would be overwritten. A
   `ContextVar` is per-task.
4. A newly generated 32-hex ID. The space fails the safe-character regex, which prevents
   log injection.
5. Timing attacks that guess a secret character by character from response times.
6. By the time a value is a float, precision may already be lost. Failing fast exposes the bug.
7. A DB outage would make every service fail liveness and be restarted repeatedly
   (a restart storm) without fixing anything.
8. The input could be a password or other secret, and it would be echoed to the client and logs.
9. That preference applies only to cmdlets. Native programs signal failure via
   `$LASTEXITCODE`, which must be checked explicitly.
10. 401 Unauthorized. Identity headers are trusted only together with a valid internal key.
</details>

## Glossary additions
Monorepo · Line endings (LF/CRLF) · Linter · Formatter · Environment variable ·
12-factor app · Editable install · src layout · Semantic versioning · Request/correlation
ID · ContextVar · Log injection · Structured logging · Error envelope · Timing attack ·
Basis point · Banker's rounding · Pagination · Generic type · Cascading failure ·
Liveness probe · Readiness probe · ASGI · WSGI · Middleware · Dependency injection ·
Closure · Decorator · Fixture · Coverage · Virtual environment · Dot-sourcing ·
Splatting · Idempotent · ADR · Mermaid
