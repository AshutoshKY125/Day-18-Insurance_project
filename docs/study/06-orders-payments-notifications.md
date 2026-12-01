# Phase 06 — Buying a policy: orders, payments and notifications

**You will learn:** state machines for workflows; idempotency keys; server-side pricing
and price snapshots; HMAC-signed webhooks and replay attacks; card tokenisation and why
our mock never sees card numbers; the **dual-write problem** and the **transactional
outbox**; at-least-once delivery and idempotent consumers; exponential backoff and
dead-lettering; **race conditions** and how a lease (conditional UPDATE) fixes one;
optimistic locking; free-look cancellation and pro-rata refunds; templated email
(Jinja2, MIME, escaping); background tasks; evolving a schema with a second migration;
reconciling data across three databases; a PowerShell argument-passing trap.

**Prerequisites:** [Chapter 05](05-coverage-advisor.md). Reused: service-to-service clients,
graceful degradation, Flask blueprints and `scoped_session`, UUIDs and IDOR, rate limits.

**Files covered:**
- Library: `insurewise_common/webhooks.py`, `notifications.py` (+ tests)
- `services/notification-service/**` (Flask, templates in `app/templates/email/`)
- `services/payment-service/**` (incl. a second migration)
- `services/order-service/**`
- auth-service: welcome email (`api/deps.py`, `api/v1/auth.py`, `config.py`)
- Gateway: three routes + `payment` bucket; `scripts/_common.ps1` (`-Only` fix),
  `scripts/seed_transactions.py`, `scripts/seed-transactions.ps1`, `scripts/smoke-test.ps1`
- `docs/adr/0012-purchase-flow-reliability.md`

---

## The big picture

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant G as Gateway
    participant O as order-service
    participant C as catalogue
    participant P as payment-service
    participant N as notification-service
    B->>G: POST /orders + Idempotency-Key
    G->>O: + X-User-Id
    O->>C: quote (server-side price)
    O->>O: order = pending_payment
    O->>P: create intent (Idempotency-Key)
    O-->>B: 201 {order, payment.intent_id}
    B->>G: POST /payments/intents/{id}/confirm {upi_test_success}
    G->>P: + X-User-Id
    P->>P: intent=succeeded + OUTBOX row (one commit)
    P->>O: signed webhook (retried from outbox if needed)
    O->>O: dedupe event → issued, policy number
    O--)N: policy_issued (after response)
    P--)N: payment_receipt (after response)
```

Why three services? Different **failure and compliance profiles** (ADR 0002): money
handling is isolated in payment-service (in real life, PCI-DSS scope), and slow or
unreliable email providers are isolated in notification-service so they can never block a purchase.

---

## Part A — Shared building blocks

### `insurewise_common/webhooks.py`

> **Primer — Webhooks**
> A *webhook* is a "reverse API call": instead of you polling a provider ("is it paid
> yet?"), the provider POSTs to *your* URL when something happens. Every payment gateway
> works this way. The danger: anyone who discovers the URL can POST a fake
> `payment.succeeded` and get a policy for free.

> **Primer — HMAC signatures**
> **HMAC** (Hash-based Message Authentication Code) = hash(secret + message), done in a
> way that resists tampering. The sender computes `HMAC-SHA256(secret, message)` and sends
> it, and the receiver recomputes it with the same secret. Matching means the message came
> from someone with the secret and wasn't changed by a single byte. Unlike a password in a
> header, the secret itself never travels.

```python
def _digest(secret: str, timestamp: int, body: bytes) -> str:
    message = f"{timestamp}.".encode() + body
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()

def sign(body: bytes, secret: str, *, timestamp: int | None = None) -> str:
    ts = int(time.time()) if timestamp is None else timestamp
    return f"t={ts},v1={_digest(secret, ts, body)}"
```
> **Primer — Replay attacks**
> An attacker who captured one genuine signed webhook could resend it later. Signing the
> **timestamp together with the body**, and rejecting timestamps older than 5 minutes,
> stops this: an old message is rejected, and changing its timestamp breaks the signature.
> This is exactly Stripe's `Stripe-Signature: t=...,v1=...` scheme.

`verify()` must receive the **raw bytes**. Parsing JSON and re-serialising it can change
spacing or key order, which changes the hash. That's why order-service's webhook endpoint is
`async def` and reads `await request.body()` (Part D). The comparison uses
`hmac.compare_digest` (constant time, Chapter 01). The tests cover a tampered body, a wrong secret,
a replay after 301 s, a changed timestamp and malformed headers.

### `insurewise_common/notifications.py`

`NotificationClient.send()` **never raises**: it returns `False` and logs, with the email
masked. That is "fire-and-forget" made concrete: a paid policy stays issued even if email is
down. Every message carries a `dedupe_key` such as `policy_issued:<order id>`, so a
repeated event produces one email.

---

## Part B — notification-service (Flask)

### Templates: `domain/templates.py` and `templates/email/*.j2`

```python
    env = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(enabled_extensions=("html.j2",), default=False),
        undefined=StrictUndefined,
        ...
    )
    env.filters["inr"] = lambda paise: format_inr(int(paise))
```
> **Primer — Template injection and escaping (XSS)**
> If a user's name is `<script>steal()</script>` and an HTML email inserts it raw, the
> script becomes part of the page: that's **cross-site scripting (XSS)**. *Autoescaping*
> turns `<` into `&lt;`, so the name is *shown*, not *run*. We enable it **only for HTML**:
> in plain text, `&lt;` would be shown literally. The test
> `test_html_is_escaped_but_text_is_not` checks both.

- `StrictUndefined`: Jinja's default silently renders a missing variable as empty, giving
  "Dear ," and "Policy number:" with nothing after it. Strict mode raises, which we turn
  into a 422 `TEMPLATE_DATA_MISSING`. **Fail loudly rather than send a broken email.**
- **Custom filter `inr`:** callers send integer paise (the house rule), and the template
  writes `{{ amount_paise | inr }}`, giving `₹23,276.02`. Formatting lives in one place.
- `base.html.j2` + `{% extends %}` / `{% block content %}`: one layout and footer for all
  HTML emails (*template inheritance*).
- Wording lives in template files, so copy can change without code changes.

### Delivery: `services/delivery.py`

```python
    message = EmailMessage()
    ...
    message.set_content(row.body_text)                 # text/plain part
    message.add_alternative(html, subtype="html")      # text/html part
    path.write_bytes(bytes(message))
```
> **Primer — MIME multipart/alternative**
> An email can carry several versions of the same content. Mail clients show the
> "best" one they support (HTML) and fall back to plain text. Python's `email` package
> builds the standard format, and the result is a real `.eml` file any mail program opens.
> Swapping in a real provider (SES, SendGrid) would change only `_write_eml`.

**Idempotency:** `dedupe_key` is UNIQUE. A repeat returns the stored message with **200**
instead of **202**, and the `IntegrityError` branch handles two copies racing at once. The
test sends the same event twice and finds exactly one `.eml` file.

**Two blueprints, two audiences:** `/api/v1/internal/notifications` for services, and
`/api/v1/notifications` (the inbox) for users through the gateway. Each has its own
`before_request` guard. Users only ever see their own messages (404 otherwise).

---

## Part C — payment-service (the mock gateway)

### No card data, ever: `domain/methods.py`

> **Primer — Tokenisation and PCI-DSS**
> Card numbers are among the most regulated data in the world. Anyone who stores,
> processes or transmits them must comply with **PCI-DSS**, which means audits, network
> segmentation and encryption rules. Real merchants avoid this with **tokenisation**: the
> card is typed into the *gateway's* secure form, and the merchant only receives a
> meaningless token (`tok_1Nx...`).

Our mock goes further: there are no cards at all. `payment_method` is an enum of
**named test methods** (`upi_test_success`, `card_test_declined`...), like a gateway's test
mode. Sending `"4111111111111111"` is a plain 422 (tested). CLAUDE.md's rule "never
accept card numbers" is enforced by the *type system*.

### Intents and idempotency keys: `services/payments.py`

> **Primer — Idempotency keys**
> A client sends `POST /pay` and the connection drops. Did it go through? Retrying might
> charge twice, and not retrying might lose the purchase. The fix: the client generates a
> unique **Idempotency-Key** per logical operation and sends it with every retry. The
> server stores the key with the result, so a repeat returns the *same* result instead of
> doing the work again. This is standard at Stripe, PayPal and most payment APIs.

```python
    existing = db.scalar(select(PaymentIntent).where(PaymentIntent.idempotency_key == idempotency_key))
    if existing is not None:
        if (existing.order_ref, existing.amount_paise) != (data.order_ref, data.amount_paise):
            raise ValidationFailedError(..., code="IDEMPOTENCY_KEY_REUSED")
        return existing, False
```
A key reused for **different** data is a client bug, possibly a dangerous one (a different amount),
so it is rejected rather than answered with the old result. A UNIQUE constraint backs it
up for truly simultaneous requests (the race pattern from Chapter 02).

`confirm()` is idempotent **by state**: a `succeeded` intent is returned unchanged (a
double click charges once), while `failed` or `canceled` intents can't be paid (409). A new
attempt needs a new intent.

### The transactional outbox

> **Primer — The dual-write problem**
> After a successful payment, two things must happen: update our database, and tell
> order-service. These are two different systems, so they can't be one transaction:
> - commit, then call → if the process crashes (or the network fails) in between, the
>   payment is recorded but order-service **never hears about it**: paid, but no policy;
> - call, then commit → if the commit fails, order-service issued a policy for a payment that
>   **doesn't exist**.
> Either order can lose consistency. Retrying in memory doesn't help if the process dies.

> **Primer — Transactional outbox**
> Write the *message* into your own database, in the **same transaction** as the state
> change (an "outbox" table). Now both happen or neither does. A separate process (the
> *relay* or *dispatcher*) reads unsent outbox rows and delivers them, retrying until it
> succeeds. Crashes can delay the message, but never lose it.

```python
    db.add(event)
    # ONE commit for both the status change and its event: the transactional outbox.
    db.commit()
```
Then the confirm endpoint tries `dispatcher.deliver(...)` **immediately**, which is the fast
path that lets the customer see "policy issued" on the next screen. If that fails, the row
stays `pending` and the lifespan's background loop retries it.

### `services/dispatcher.py`

```python
def backoff_seconds(attempts: int) -> int:
    return min(2**attempts, MAX_BACKOFF_SECONDS)
```
> **Primer — Exponential backoff and dead letters**
> Retrying a failing receiver every second hammers it while it is trying to recover.
> **Exponential backoff** waits 2, 4, 8, 16... seconds (capped at 5 minutes). After the
> maximum number of attempts the message is marked `dead`: a **dead letter** that needs a
> human. (Real systems also add *jitter*, a random spread, so thousands of clients don't
> retry in sync.)

> **Primer — At-least-once delivery and idempotent consumers**
> If order-service processed an event but its "200 OK" was lost, we will deliver it
> **again**. Guaranteeing *exactly once* over a network is impossible. The practical
> recipe is **at-least-once delivery + an idempotent consumer**: the receiver remembers
> event ids and ignores repeats (order-service's `processed_events`, Part D).

The body is serialised **once** (`sort_keys=True`, compact separators), and those exact
bytes are signed and sent.

### The race found by testing live, and the lease that fixed it

The live outage experiment (Part F) paid an order while order-service was stopped, then
restarted it. The policy was issued, but the outbox row said **`attempts: 1`** after one
failure and one success. A lost increment means two writers updated the same row from the
same starting value. What happened:
- The request thread's immediate delivery attempt was stuck about 3 s on connection timeouts.
- A new row's `next_attempt_at` defaults to its creation time, so it was "due" at once.
- The background dispatcher, in **another thread**, loaded the same row and tried too.
- Both read `attempts = 0`, both wrote `1`, and both attempted delivery.

> **Primer — Race conditions on shared rows**
> A *race condition* happens when the outcome depends on the timing of concurrent actors.
> "Read a row, decide, write it back" is unsafe if someone else can do the same in between:
> one update is lost. Two standard fixes:
> **Pessimistic:** lock the row while working (`SELECT ... FOR UPDATE`, or for job queues
> `FOR UPDATE SKIP LOCKED` on PostgreSQL).
> **Conditional update / lease:** a single `UPDATE ... WHERE <still available>`. The database
> applies it atomically, so only one caller sees `rowcount == 1`.

```python
def claim(db: Session, event: OutboxEvent, lease_seconds: int = LEASE_SECONDS) -> bool:
    now = utcnow()
    result = db.execute(
        update(OutboxEvent)
        .where(
            OutboxEvent.id == event.id,
            OutboxEvent.status == "pending",
            or_(OutboxEvent.locked_until.is_(None), OutboxEvent.locked_until < now),
        )
        .values(locked_until=now + timedelta(seconds=lease_seconds))
    )
    db.commit()
    if result.rowcount != 1:
        return False
    db.refresh(event)
    return True
```
- Whoever wins the UPDATE owns the event until `locked_until`. Everyone else skips it.
- The lease **expires** (30 s, longer than any delivery), so a worker that crashed
  mid-delivery doesn't block the event forever.
- `db.refresh(event)` re-reads the row, because the counter we're about to increment might
  have changed since we loaded it.
- The new column arrived as a **second Alembic migration** (`a487c9b → 8cabbf9`), applied to
  a database already full of real rows and rolled back and forward to check it. **You never
  edit a migration that has already run**: you add a new one.

The regression test `test_only_one_worker_can_claim_an_event` uses two separate sessions:
A claims, B is refused, and an expired lease can be taken over. Re-running the live experiment
gave `attempts: 2`.

### Background task in the lifespan: `main.py`

```python
        task = asyncio.create_task(_dispatcher_loop(app, settings))
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
```
`asyncio.create_task` starts the loop alongside the web server. On shutdown it is cancelled
and **awaited**, so it finishes cleanly instead of being killed mid-delivery. Each iteration
runs its blocking DB and HTTP work in a thread (`run_in_threadpool`), and a `try/except` keeps
one bad iteration from killing the loop. Tests set `DISPATCHER_INTERVAL_SECONDS=3600` and
call `dispatch_pending()` directly, which makes them deterministic.

---

## Part D — order-service (the orchestrator)

### The state machine: `domain/state.py`

> **Primer — Finite state machines**
> A workflow is a set of **states** and the **transitions** allowed between them,
> triggered by **events**. Writing them as one table, `(state, trigger) → next state`,
> makes illegal moves impossible and the rules reviewable at a glance. The alternative,
> `if status == ...` checks spread across many functions, eventually disagrees with itself.

```python
TRANSITIONS: dict[tuple[OrderStatus, Trigger], OrderStatus] = {
    (OrderStatus.PENDING_PAYMENT, Trigger.PAYMENT_SUCCEEDED): OrderStatus.ISSUED,
    (OrderStatus.PENDING_PAYMENT, Trigger.PAYMENT_FAILED): OrderStatus.PAYMENT_FAILED,
    (OrderStatus.PENDING_PAYMENT, Trigger.CANCEL): OrderStatus.CANCELLED,
    (OrderStatus.PAYMENT_FAILED, Trigger.RETRY_PAYMENT): OrderStatus.PENDING_PAYMENT,
    (OrderStatus.PAYMENT_FAILED, Trigger.CANCEL): OrderStatus.CANCELLED,
    (OrderStatus.ISSUED, Trigger.FREE_LOOK_REFUND): OrderStatus.REFUNDED,
}
```
`_move()` applies a transition **and** appends an `OrderEvent` row with the reason, an
append-only **audit trail** that the customer sees as the order's history. `can()`
drives the UI flags `can_cancel` and `can_retry_payment`, so the frontend never
re-implements the rules.

### Creating an order: `services/orders.py::create`

1. **Idempotency:** `(user_id, idempotency_key)` is UNIQUE (`uq_order_idempotency`), and
   a SHA-256 **request hash** detects a key reused for a different order.
2. **Server-side pricing:** catalogue re-quotes. `OrderCreate` has `extra="forbid"`, so a
   client-sent `total_premium_paise` is a 422 (tested: you can't buy for ₹0.01 by editing
   the request).
3. **Eligibility** that needs both the person and the product:
   - **Age misstatement:** the term quote's `age` must equal the age from the date of
     birth. Insurers dispute claims when the age differs, so we stop it at purchase;
   - a **nominee** is required for life cover;
   - a **vehicle number** is required for motor cover.
4. **Buyer contact** from auth-service (`/internal/users/{id}`). If auth is down we continue
   without the email, because only notifications need it.
5. **Snapshot:** product name, insurer, price lines and total are **copied into the
   order**. If the catalogue later changes its price, this order still shows what the
   customer agreed to pay. This is a snapshot, a different idea from Chapter 03's
   *denormalisation* for speed: here the copy is the **legal record**.
6. `order_ref = ORD-2026-000042` is a human-friendly reference, while URLs use the unguessable UUID.
7. **Start the payment** with `Idempotency-Key = <order>-attempt-<n>`. A network retry of
   one attempt reuses its intent, and a deliberate retry after a decline gets a new one.

### The clients encode business decisions: `clients/services.py`

| Dependency fails | Decision | Why |
|------------------|----------|-----|
| catalogue | **503**, nothing created | no server price, no sale |
| auth | continue, email = None | only emails need it |
| payment (create intent) | keep the order, `can_retry_payment` | customer retries from "My orders" |
| payment (refund) | **503**, nothing changed | never mark refunded unless money moved |

Catalogue's 422 **passes through with its own code and details** (`AGE_NOT_ELIGIBLE`,
`COVER_OUT_OF_RANGE` with `min/max`), so the UI can explain exactly what's wrong. A first
version left these clients at 38% test coverage, because the API tests replace them with
fakes. Dedicated `respx` tests now cover every mapping (97%).

### Handling payment events: `handle_payment_event`

```python
    if db.scalar(select(ProcessedEvent.id).where(ProcessedEvent.event_id == event_id)):
        return "duplicate"
    ...
    elif data["intent_id"] != order.payment_intent_id:
        outcome = "stale_intent"
    elif event_type == "payment.succeeded" and order.status == OrderStatus.PENDING_PAYMENT:
        _issue(order, notify)
    elif event_type == "payment.succeeded" and order.status == OrderStatus.CANCELLED:
        clients.payments.refund(... idempotency_key=f"auto-refund-{order.public_id}")
```
- **Idempotent consumer:** a duplicate event id → no-op. A UNIQUE `event_id` covers two
  copies arriving at the same instant.
- **Stale intent:** after a decline and retry, a late event about the *old* intent must not
  touch the new attempt (tested).
- **Money arriving for a cancelled order** (the customer cancelled while the payment was in
  flight): refund automatically and note it in the history. Never keep money you sold nothing for.
- Issuing a policy: number `IW/HLT/2026/000042`, cover from **today (IST)** to the day before the
  anniversary (`add_years` handles 29 February), or the full term for life cover.

**The webhook route is outside the internal-key guard** and is authenticated by its signature,
the way real gateway webhooks work: they come from outside your network and can't carry your
internal secrets. It still lives under `/api/v1/internal/`, so the gateway never exposes it (tested).

### Free-look cancellation: `domain/policy.py` + `cancel`

> **Primer — Free-look period**
> A new policyholder may return the policy within a set period for a refund, a cooling-off
> right. Under IRDAI's 2024 policyholder-protection rules it is **30 days** for new life and
> health policies. **Motor policies have none.** The refund is the premium minus a
> proportionate charge for the days already covered (real policies may also deduct
> stamp duty and medical-test costs).

```python
    days_covered = max((today - cover_start).days, 0)
    charge = (Decimal(total_paise) * days_covered / 365).quantize(Decimal("1"), ROUND_HALF_UP)
    return max(total_paise - int(charge), 0)
```
**Order of operations matters:** call the refund **first**, and change the state only if it
succeeded. If payment-service is down, the customer gets a 503 and the policy is still
`issued` (tested), never `refunded` without the money.

### Optimistic locking: `models.py`

> **Primer — Optimistic vs pessimistic locking**
> *Pessimistic:* lock the row while you work, and others wait. Safe, but slow under contention.
> *Optimistic:* don't lock. Every row has a `version`, and the UPDATE says
> `... WHERE id = ? AND version = <the version I read>`, then bumps it. If someone else
> changed the row in between, zero rows match and the update fails instead of silently
> overwriting their work. This is best when conflicts are rare, as with orders.

```python
    version: Mapped[int] = mapped_column(default=1)
    ...
    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012
```
SQLAlchemy does all of this automatically and raises `StaleDataError`, which `main.py` turns
into 409 `CONCURRENT_UPDATE` ("refresh and try again"). The test opens two sessions, commits
one, and shows the second fails. (`noqa: RUF012`: the linter warns about mutable class
attributes, but SQLAlchemy is *meant* to read this one.)

### Emails after the response, with composed dependencies: `api/deps.py`

```python
def notify_later(
    background: BackgroundTasks, client: Annotated[NotificationClient, Depends(notifier)]
) -> Callable[..., None]:
    def notify(template: str, **kwargs) -> None:
        background.add_task(client.send, template, **kwargs)
    return notify
```
- `BackgroundTasks` run **after the response is sent**: the customer sees "policy issued"
  without waiting for the email service.
- The use-case layer receives a plain `notify` function, so it neither knows nor cares that
  FastAPI exists (layering rule).
- A first draft read `app.dependency_overrides` by hand to make this testable. Declaring
  `Depends(notifier)` instead lets FastAPI apply overrides automatically: **dependencies
  compose**.

---

## Part E — Smaller changes

- **auth-service welcome email**, sent as a background task with `dedupe_key=welcome:<user id>`.
  Tests replace the notifier with a fake through `dependency_overrides`, so no real HTTP happens.
- **Gateway:** `/api/v1/orders`, `/api/v1/payments` and `/api/v1/notifications` are login-only.
  The first draft put payments in the `auth` bucket. Because buckets are keyed by
  **name + IP**, payments and logins would have *shared* one 10/min allowance. Payments now
  have their own `payment` bucket (20/min), and `test_every_route_bucket_has_a_limiter` catches
  a misspelt bucket name before it becomes a runtime `KeyError`.
- **The PowerShell trap:** `powershell.exe -File setup.ps1 -Only a,b,c` passes **one string**
  `"a,b,c"`, not an array; only in-console calls build arrays from commas. Every `-Only` call
  from another shell had silently matched nothing. `Get-ExistingServices` now splits on commas
  and **throws on unknown names**, so a typo is loud instead of a quiet no-op.

---

## Part F — Proving it works

### Smoke test: 70 live checks (+15)

The buy flow through the gateway as the demo user: order (201), same key (200, same
order), no key (422), payment methods, UPI payment, policy issued via the signed webhook,
**policy and receipt emails in the inbox** (polled briefly, since they are sent after the
response), free-look refund, a declined card → `payment_failed` → retry → term policy
issued, the webhook unreachable from outside, and `.eml` files in the outbox.

**The first run failed, and the system was right.** The smoke data asked for
`sum_insured_paise = 2000000000`, which is **₹2 crore**, not the intended ₹20 lakh
(`200000000`). Catalogue refused it with `COVER_OUT_OF_RANGE` (`max_paise: 1000000000`),
order-service passed the exact code and limits through, and nothing was created. The same
typo sat unnoticed in the order-service test fixture, because the **fake** catalogue doesn't
validate. Paise make money exact, but they make magnitudes easy to get wrong by ×10, so a
comment now spells out `20 × 1,00,000 × 100`.

### Seeding through the APIs: `scripts/seed_transactions.py`

Orders, payments and emails span three databases that must agree. Writing them directly
would mean re-implementing the business rules in a script, where they would drift. Instead
the script calls the real services (directly with the internal key, skipping public rate
limits) with `Idempotency-Key: seed-order-NNN`. 100 orders took 8.8 s: 85 issued,
8 payment failed, 5 pending, 2 cancelled. A second run reported "already existed: 100".

### Reconciliation across three databases

A small script compared the databases directly:
```text
issued orders: 88  successful payments: 88  policy emails: 88
issued without matching successful payment: []
issued without policy email: []
webhook outbox: {'delivered': 109}      duplicate emails: 0
```
> **Primer — Reconciliation**
> In distributed systems, "it should be consistent" must be *checked*. Finance teams
> reconcile ledgers against bank statements daily, and engineering teams run the same kind
> of job between services: *every issued policy has exactly one successful payment*.
> Mismatches are investigated, not assumed away.

### The live outage experiment

1. Create an order. 2. **Kill order-service.** 3. Pay (succeeds: payment-service doesn't need
order-service to take money). 4. The outbox row is `pending, attempts 1, ConnectTimeout`.
5. Restart order-service. 6. About 7 s later the dispatcher delivers: the order is `issued`, and the
outbox row is `delivered, attempts 2`.

The first run of this experiment is what exposed the race (Part C).

### An honest note about one test run

Once, the auth-service suite reported "1 failed, 48 passed" in the same command that had just
reinstalled the shared library. Six later runs all passed, and the failing test's name wasn't
captured. The most likely cause is the reinstall in the same command, but that isn't
proven. If it ever reappears, record the test name before re-running.

---

## Commands used in this phase

```powershell
# each new service (FastAPI or Flask)
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "..."
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m pytest -q --cov=app
# second payment migration (schema evolution)
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "outbox delivery lease"
.\.venv\Scripts\python.exe -m alembic downgrade -1
# whole system
cd ..\..
.\scripts\setup.ps1 -Only order-service,payment-service,notification-service -SkipFrontend
.\scripts\run-all.ps1
.\scripts\smoke-test.ps1
.\scripts\seed-transactions.ps1
.\scripts\stop-all.ps1
```

## Try it yourself

1. `.\scripts\run-all.ps1`, log in as the demo user at <http://127.0.0.1:8006/docs>
   (Authorize: internal key + `UserId` 1), and `POST /api/v1/orders` twice with the
   same `Idempotency-Key`. Then change one field and send it again.
2. Open the newest `.eml` in `services\notification-service\outbox\` with Outlook or Notepad.
3. Repeat the outage experiment: stop order-service in its window, pay, look at
   `outbox_events` in `payment.db` (DB Browser for SQLite), then restart it and watch the order.

## Check yourself

1. Why does every money-moving request carry an Idempotency-Key, and what happens if a
   key is reused with a different amount?
2. Why does order-service ask catalogue for the price instead of trusting the browser?
3. What does signing the timestamp together with the body protect against?
4. Explain the dual-write problem and how the transactional outbox solves it.
5. Why can't webhook delivery be exactly-once, and what makes it safe anyway?
6. What race did the live test reveal, and why does a conditional UPDATE fix it?
7. Why must the old Alembic migration not be edited to add `locked_until`?
8. Why is a free-look refund requested **before** the order is moved to `refunded`?
9. What happens if a payment succeeds for an order the customer has already cancelled?
10. Optimistic vs pessimistic locking: which do orders use and why?
11. Why is `StrictUndefined` used for email templates?
12. Why were payments given their own rate-limit bucket?

<details><summary>Answers</summary>

1. Retries after a timeout must not repeat the effect (double charge). A reused key with
   different data is rejected (`IDEMPOTENCY_KEY_REUSED`) rather than silently returning the old result.
2. A client can edit any request. Only a server-computed price can be trusted.
3. Replay attacks: an old captured webhook is rejected by the time window, and changing
   the timestamp breaks the signature.
4. Updating our DB and notifying another system can't be one transaction, so either order can lose
   consistency on a crash. Writing the message into our DB in the same transaction and relaying
   it later means it can be delayed but never lost.
5. A lost acknowledgement forces a resend. Receivers de-duplicate by event id (idempotent consumer).
6. The request thread and the background dispatcher delivered the same event concurrently,
   losing an `attempts` increment. A single conditional UPDATE lets exactly one of them
   claim the row.
7. It has already run on existing databases. Changes go in a new migration so every
   environment applies them in order.
8. So the state never says "refunded" unless the money actually moved. If the refund fails, nothing changes.
9. order-service refunds it automatically and records a history note. The order stays cancelled.
10. Optimistic (`version` column): conflicts are rare, and failing with 409 is better than
    locking rows on every read.
11. A missing variable becomes an error (422) instead of an email with blanks.
12. Buckets are keyed by name + IP. Sharing `auth` would make payments and logins consume one allowance.
</details>

## Glossary additions
Webhook · HMAC · Replay attack · Tokenisation · PCI-DSS · Idempotency key · Payment intent ·
State machine · Audit trail · Snapshot (price) · Age misstatement · Nominee · Dual-write
problem · Transactional outbox · Relay / dispatcher · At-least-once delivery · Idempotent
consumer · Exponential backoff · Jitter · Dead letter · Race condition · Lost update ·
Lease (conditional UPDATE) · `FOR UPDATE SKIP LOCKED` · Optimistic locking · Free-look
period · Pro-rata refund · XSS · Autoescaping · `StrictUndefined` · MIME multipart/alternative ·
Template inheritance · BackgroundTasks · Schema evolution · Reconciliation
