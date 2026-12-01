# Phase 05 — Coverage advisor: honest maths, and calling another service safely

**You will learn:** inflation, real return and present value; the needs-based method for
life cover (vs Human Life Value and income multiples); how to size health cover, floaters
and super top-ups; publishing assumptions; cross-field validation; false precision;
service-to-service calls; async fan-out with `asyncio.gather`; time budgets; graceful
degradation; **circuit breakers**; why readiness must not depend on other services; calling
blocking code from async code; contract testing.

**Prerequisites:** [Chapter 04](04-policy-analyzer.md). Reused primers: optional auth,
IDOR, timeouts and retries (Chapter 01), respx (Chapter 02), lifespan (Chapter 02).

**Files covered:**
- `services/coverage-advisor-service/app/domain/` (`assumptions.py`, `planner.py`)
- `app/schemas.py`, `app/clients/catalogue.py`, `app/services/advice.py`, `app/api/*`,
  `app/models.py`, `app/main.py`, `app/seed.py`, all tests
- `libs/insurewise-common/src/insurewise_common/circuit_breaker.py` (+ tests)
- Gateway route rows, `scripts/smoke-test.ps1` (Phase 5 checks)
- `docs/adr/0011-graceful-degradation-and-circuit-breaker.md`

---

## The big picture

```mermaid
sequenceDiagram
    participant B as Browser
    participant G as api-gateway
    participant A as coverage-advisor
    participant C as catalogue-service
    B->>G: POST /api/v1/advisor/plans {age, income, family, loans...}
    G->>A: forward (+ X-User-Id if logged in)
    A->>A: build_plan(profile): pure maths, microseconds
    alt circuit breaker closed
        par term products
            A->>C: GET /products?category=term_life&sort=claim_ratio
            A->>C: POST /products/a/quote, /b/quote ... (concurrently)
        and health products
            A->>C: GET /products?category=health&plan_type=family_floater
            A->>C: POST quotes (concurrently)
        end
        C-->>A: prices (or 422 / errors per product)
    else breaker open (catalogue recently failing)
        A->>A: skip calls: suggestions unavailable (instant)
    end
    A-->>G: plan (+ suggestions or a note), 201 + saved if logged in
    G-->>B: plan
```

Feature C of the project: *"a guided financial planning tool that helps young
professionals determine how much insurance they actually need without sales jargon."*
The two key words are **actually** (needs-based maths, not "as much as possible") and
**without sales jargon** (plain explanations, honest "you don't need this").

---

## Part A — The money maths

> **Primer — Inflation, real return, present value**
> **Inflation**: prices rise (we assume 6%/year), so ₹100 next year buys what ₹94 buys today.
> **Return**: money invested safely grows (we assume 7.5%/year: FDs, debt funds).
> **Real return** is the growth *after* inflation: (1.075 / 1.06) − 1 ≈ **1.42%**. It is not
> simply 7.5 − 6 = 1.5. Because both grow multiplicatively, you divide, not subtract
> (the *Fisher equation*).
> **Present value (PV)**: how much money *today* is equivalent to a future stream of
> payments. If your family needs ₹5 lakh a year (in today's prices) for 31 years, they don't
> need 31 × 5 lakh today, because the unspent money keeps earning a real 1.42%.

> **Primer — Annuity factor**
> The present value of ₹1 a year for *n* years at rate *r* is
> **(1 − (1 + r)^−n) / r**. For r = 1.415% and n = 31 it is **24.95**: you need about 25
> years' worth of expenses, not 31, because of the interest earned meanwhile. (If r = 0
> the formula divides by zero, and the answer is simply *n*, which the code handles.)

```python
def annuity_factor(rate: Decimal, years: int) -> Decimal:
    if years <= 0:
        return Decimal(0)
    if rate == 0:
        return Decimal(years)
    return (1 - (1 + rate) ** -years) / rate
```
`Decimal` supports negative integer powers exactly like floats do, but without
binary-fraction error.

> **Primer — Three ways to size life cover**
> **Income multiple** ("10–15× your salary"): quick, but ignores your actual family,
> debts and savings. A single person and a parent of three get the same number.
> **Human Life Value (HLV)**: present value of all your future earnings minus your own
> consumption, which is closer to the truth but needs salary projections.
> **Needs-based** (used here): *what would your family actually need?* Living costs for the
> years they depend on you + debts + goals − what they already have. It answers the
> question directly and explains itself line by line.
> We compute needs-based and **show the income multiple next to it** as a sanity check.

### `domain/assumptions.py`: assumptions as published data

```python
@dataclass(frozen=True)
class Assumptions:
    inflation_percent: Decimal = Decimal("6.0")
    safe_return_percent: Decimal = Decimal("7.5")
    expense_continuation_percent: int = 70
    retirement_age: int = 60
    child_independence_age: int = 25
    ...
    @property
    def real_return(self) -> Decimal:
        return (1 + self.safe_return_percent / 100) / (1 + self.inflation_percent / 100) - 1
```
- Every number the planner uses lives here, **with a reason** in `EXPLANATIONS`, and is
  published at `GET /api/v1/advisor/assumptions`. A planner that hides its assumptions is a
  sales tool. This is the "no sales jargon" requirement turned into an API.
- `frozen=True`: assumptions can't be changed by accident at runtime. Tests can pass a
  different `Assumptions(...)` because every planner function takes `a: Assumptions = DEFAULT`.
- `ASSUMPTIONS_VERSION` is stored with saved plans: if we change an assumption later, old
  plans still say which numbers produced them (the same idea as the analyzer's
  `ruleset_version`).
- `expense_continuation_percent = 70`: when an earner dies, the household's costs don't
  vanish, but their personal costs (food, travel, phone) stop.
- `INSURER_INCOME_MULTIPLES`: insurers sell at most about 25× income under 35, down to 10×
  above 50 (fewer working years left to replace). The plan warns if the need is bigger.

### `schemas.py`: the questionnaire

```python
#: Reusable constrained type: an amount of money in paise, never negative, never absurd.
MoneyPaise = Annotated[int, Field(ge=0, le=MAX_MONEY)]
...
    home_loan_paise: MoneyPaise = 0
```
**A bug avoided:** the first draft created one `Money = Field(...)` object and assigned it
to several fields. A `FieldInfo` object is meant to describe *one* field, and sharing it is
fragile. An `Annotated` **type alias** is the idiomatic way: the constraint travels with
the type, and each field gets its own default.

```python
    model_config = ConfigDict(extra="forbid", ...)

    @model_validator(mode="after")
    def _consistent(self) -> "ProfileIn":
        if self.spouse_annual_income_paise and not self.has_spouse:
            raise ValueError("spouse income given but has_spouse is false")
```
> **Primer — Cross-field validation**
> `Field(ge=0)` checks one field alone. Some rules involve **several** fields: a spouse's
> income without a spouse is contradictory even though each value is valid alone.
> `@model_validator(mode="after")` runs once all fields are parsed and can compare them.
> `extra="forbid"` rejects unknown keys, so a typo like `childrens_ages` becomes a 422 instead
> of being silently ignored (and the child silently not counted).

`MAX_MONEY` (₹1,000 crore) rejects absurd values: a user typing their income in paise
twice over shouldn't get a ₹10¹³ plan.

### `domain/planner.py`: walk-through with the worked example

The example profile: **29, metro, ₹18L income, ₹60k/month expenses, non-earning
spouse, child aged 2, ₹40L home loan, ₹3L savings.**

```python
def support_years(p: ProfileIn, a: Assumptions = DEFAULT) -> int:
    years = 0
    if p.children_ages:
        years = max(years, a.child_independence_age - min(p.children_ages))
    if p.has_spouse and p.spouse_annual_income_paise == 0:
        years = max(years, a.retirement_age - p.age)
    if p.dependent_parents:
        years = max(years, a.parent_support_years)
    return max(years, 0)
```
The family depends on this income for the **longest** of: until the youngest child is 25
(23 years), until a non-earning spouse would have retired (31 years), or 15 years for
parents. Here that is **31**.

| Step | Calculation | Amount |
|------|-------------|--------|
| Yearly need | ₹60,000 × 12 × 70% | ₹5,04,000 |
| Living costs | ₹5,04,000 × 24.954 (annuity factor), rounded to ₹1,000 | ₹1,25,77,000 |
| + Home loan | | ₹40,00,000 |
| − Savings | | −₹3,00,000 |
| = Need | | ₹1,62,77,000 |
| Rounded **up** to ₹10 lakh | | **₹1.7 crore**, for 31 years |
| Rule of thumb (10–15× ₹18L) | | ₹1.8–2.7 crore |

```python
def round_up(paise: int, step: int) -> int:
    return -(-paise // step) * step
```
`//` rounds **down** (floor). Negating twice turns it into a **ceiling**: −(−162 // 10) = −(−17) = 17.
A safety net is never rounded down.

**False precision.** The first output showed "₹1,25,76,949.64", an estimate about 31 years
into the future quoted to the paisa. That suggests a precision the assumptions can't
support. `round(_paise(exact), -5)` rounds to the nearest ₹1,000 (10⁵ paise). Rule:
**show estimates at the precision of their least precise input.**

**Honesty in the output:**
- `if not p.has_dependants:` → `needed=False` with the reason *"Nobody depends on your
  income today, so life insurance would protect no one."* The `avoid` list then starts with
  *"Buying life insurance just because someone is selling it."*
- If savings + existing cover already exceed the need → `needed=False` with "already meet
  your family's needs".
- If the need is above what insurers will sell → a warning to buy what's possible now and
  increase later.

**Health:**
```python
    cover = HEALTH_BASE_BY_TIER[tier] + HEALTH_STEP_PER_MEMBER * min(members - 1, 2)
```
Metro ₹10L + ₹5L per extra member (max two steps) gives ₹20L for the example family.

> **Primer — Floater, super top-up, deductible**
> A **family floater** is one sum insured shared by the whole family, cheaper than separate
> policies because everyone rarely claims in the same year.
> A **super top-up** pays only *after* your yearly medical bills exceed a **deductible**
> (e.g. ₹5L). Because most years never reach the deductible, a ₹15L super top-up costs a
> fraction of a ₹15L base policy. **₹5L base + ₹15L super top-up (deductible ₹5L)**
> gives ₹20L of protection for much less than a single ₹20L policy.
> **Parents go on a separate policy**: their age raises the floater premium for everyone,
> and one large claim could exhaust the family's shared cover.

Employer health cover is reported but **not subtracted**: it ends when you change jobs,
often when you need it most.

**Priorities and headline.** The first version produced *"Your first priority: health
cover: add ₹20 lakh (A ₹5 lakh base policy plus ... .)."*, which is correct but unreadable.
Priorities are now short action phrases that also work inside a sentence (*"Add ₹20 lakh
of health cover"*), and the detail lives in the health section. A single person was
offered a "family floater". Fixed to "individual policy". **Reading your output as the
user would** found three quality bugs that no test had asked about.

---

## Part B — Calling another service

### `clients/catalogue.py`

```python
    async def _best(self, products: list[dict], body_for: Any) -> list[ProductSuggestion]:
        eligible = [(p, body) for p in products if (body := body_for(p)) is not None]
        results = await asyncio.gather(
            *(self._quote(p, body) for p, body in eligible), return_exceptions=True
        )
```
> **Primer — Async fan-out with `asyncio.gather`**
> `await self._quote(a)` then `await self._quote(b)` runs one after the other: 8 quotes ×
> 50 ms = 400 ms. `asyncio.gather(q1, q2, ...)` starts them **all at once** and waits for all,
> about 50 ms in total. That is the *fan-out* pattern.
> By default, if one task raises, `gather` raises immediately. `return_exceptions=True`
> instead puts the exception **in the results list**, so one bad product doesn't cancel
> the other seven.

Then the results are **classified**:
```python
            if isinstance(result, ProductSuggestion):
                quotes.append(result)
            elif isinstance(result, httpx.HTTPStatusError) and result.response.status_code < 500:
                continue  # this product doesn't fit this person: normal, skip it
            elif isinstance(result, BaseException):
                logger.warning("quote failed", ...)
```
A **4xx** (e.g. 422 "age not eligible") is a normal business answer, so it is skipped silently.
A **5xx** or network error is a real problem, so it is logged, but the remaining quotes still count.

`body_for(product)` returns `None` when the product can't fit (cover outside its
min/max), and **no request is sent**. The cheapest call is the one you don't make (tested:
`assert not small.called`).

**Why call catalogue directly and not through the gateway?** The gateway is the *public*
door: user rate limits, JWT checks, CORS. Internal traffic would eat users' rate-limit
allowance and depend on public routing. Services call each other on the internal network
with the internal key (CLAUDE.md §4, rule 2).

### `services/advice.py`: graceful degradation

```python
    try:
        life, health = await asyncio.wait_for(
            asyncio.gather(
                client.suggest_term(profile, plan.life),
                client.suggest_health(profile, plan.health),
            ),
            timeout=timeout_seconds,  # one budget for ALL calls, not per call
        )
    except (httpx.HTTPError, TimeoutError, KeyError, ValueError) as exc:
        breaker.record_failure()
        ...
        suggestions = Suggestions(available=False, note=UNAVAILABLE_NOTE)
```
> **Primer — Graceful degradation**
> When a non-essential dependency fails, keep delivering the essential part. The plan
> (needs no other service) is essential. Product suggestions are an enhancement. So the user
> always gets the plan, with *"Product suggestions are temporarily unavailable"*, never an
> error page because a *different* service had a bad minute. Netflix's classic example:
> if recommendations fail, show a generic list instead of nothing.

> **Primer — Time budgets**
> Per-call timeouts add up: 10 sequential calls × 3 s = 30 s of waiting. A **budget** caps
> the *whole* operation: `asyncio.wait_for(..., timeout=4)` cancels everything still running
> after 4 s. Users experience the budget, not the individual timeouts.
> Since Python 3.11, `asyncio.wait_for` raises the built-in `TimeoutError`.

The exceptions caught are deliberate: `httpx.HTTPError` (network or HTTP status),
`TimeoutError` (budget), `KeyError`/`ValueError` (catalogue answered with an unexpected
shape). Anything else is a bug in *our* code and should surface as a 500.

### The circuit breaker (`insurewise_common/circuit_breaker.py`)

**Measured live with catalogue-service stopped**, before the breaker existed: every plan
request took **~3.6 s** before degrading. On Windows a refused localhost connection
takes about a second per attempt, and the client retries connection failures.
Degradation that costs every user 3.6 s is still a bad experience.

> **Primer — Circuit breaker**
> Named after the electrical breaker: after repeated faults it **opens** and cuts the
> circuit.
> **Closed** (normal): calls go through, consecutive failures are counted.
> **Open**: after N failures, calls are refused **instantly** for a cool-down period.
> **Half-open**: after the cool-down, **one** trial call is allowed. Success closes the
> breaker, and failure re-opens it for another full cool-down.
> Benefits: users get fast answers, and the struggling service isn't hammered with requests
> while it tries to recover.

```python
    def allow(self) -> bool:
        state = self.state
        if state is BreakerState.CLOSED:
            return True
        if state is BreakerState.HALF_OPEN and not self._trial_in_flight:
            self._trial_in_flight = True  # exactly one trial call
            return True
        return False
```
- `state` is **computed** from the time the breaker opened and the injectable `clock`.
  There is no background timer. Tests move a fake clock instead of sleeping (as with the
  token bucket in Chapter 02).
- `_trial_in_flight` ensures that only one request probes a recovering service.
- It is not thread-safe, which is fine on one asyncio event loop: code between `await`s never
  interleaves. It is created **once per process** in the lifespan, because a breaker per
  request would never learn anything.

**Measured live after:** requests 1–2 took ~3.6 s (the breaker counting failures), and
requests 3–4 took **6–7 ms**, each with a complete plan and the honest note.

### Readiness must not include other services

```python
    # Readiness checks only OUR database. catalogue-service being down must not take the
    # advisor out of service: plans work without it (graceful degradation).
```
If `/ready` checked catalogue-service, a catalogue outage would make the orchestrator pull
**every advisor replica** out of the load balancer, turning a partial outage (no
suggestions) into a full one (no advisor). Check your *own* dependencies only.

### `api/v1/advisor.py`: async endpoint, sync database

```python
async def create_plan(...):
    plan = service.create_plan(profile)
    if suggestions:
        plan = await service.with_suggestions(plan, profile, catalogue, ..., breaker)
    if user is None:
        return plan
    saved = await run_in_threadpool(service.save, db, user.id, profile, plan)
```
> **Primer — Mixing async and blocking code**
> Inside `async def`, a blocking call (our synchronous SQLAlchemy) **freezes the whole
> event loop**: no other request progresses until it returns. `run_in_threadpool(fn, ...)`
> runs it in a worker thread and `await`s the result, so the loop stays free. The rule from
> Chapter 02 still holds. Here the endpoint *must* be async (it awaits HTTP), so the blocking
> part is moved to a thread explicitly.

The planning maths itself takes microseconds, so it runs directly on the loop. Moving
tiny CPU work to a thread costs more than it saves.

`?suggestions=false` lets clients skip the enrichment (e.g. for a fast preview).

### Tests (62, 98% coverage of domain/services/clients)

| File | Highlights |
|------|-----------|
| `unit/test_planner.py` | annuity factor vs a textbook value; real return 1.42%; ceiling rounding; Indian amount text; **the worked example line by line**; no dependants → no cover; support-years cases; savings remove need; minimum cover; spouse income; insurer limits by age; maturity cap; health by city/family; super top-up; keep-and-top-up; individual vs floater; employer not counted; separate parents' policy; motor rules; emergency fund; priorities and headline; invalid profiles incl. cross-field and `extra="forbid"` |
| `unit/test_catalogue_client.py` | cheapest eligible quotes; out-of-range products never requested; 422 skipped; a 500 doesn't sink the others; exact quote bodies; catalogue down → plan intact; **breaker: 5 requests, only 2 calls**; slow catalogue hits the overall budget |
| `integration/test_advisor_api.py` | guest 200 with suggestions; `suggestions=false`; failing catalogue still returns the plan; logged-in 201, list, get, privacy (404 for others), delete; history needs login; 422 doesn't echo values; assumptions cacheable; internal key; seed idempotent |

**Dependency overrides in tests.** `app.dependency_overrides[catalogue_client] =
FakeCatalogue` replaces the real HTTP client with an in-memory fake for API tests. The client
itself is tested separately against `respx`. Each layer is tested at its own boundary.

**Two test bugs worth remembering:**
1. `profile(**SINGLE, liquid_savings_paise=...)` raised *"multiple values for keyword
   argument"* because `SINGLE` already contained that key. Merging dicts (`SINGLE | {...}`)
   lets the later value win.
2. A fake health product had a ₹25 lakh *minimum* cover, so the client correctly skipped
   it for a ₹20 lakh plan without sending a request, and the test's `quote.calls.last` found
   nothing. The **code was right and the fixture was wrong**. When a test fails, first ask which
   one is mistaken.

---

## Part C — The live contract check

Unit tests fake catalogue-service, so they can't prove the two services agree on JSON
field names. If catalogue renamed `total_premium_paise`, every advisor unit test would
still pass. The smoke test's check *"live product suggestions priced by
catalogue-service"* is the real **contract test**:

> **Primer — Contract testing**
> When service A consumes service B's API, the *contract* is the shape A relies on.
> Fakes in A's tests encode A's *belief* about that contract. **Consumer-driven contract
> tests** (e.g. the Pact tool) record those beliefs and run them against the real B in B's
> pipeline, so B can't break A unnoticed. Our live smoke test is a simpler version of the same idea.

Live result for the example family (from the real catalogue):
```text
term:   Dhruv Life Smart Term     Dhruv Life Insurance        ₹17,892/year
term:   Abhay Life Smart Term     Abhay Life Insurance        ₹18,140/year
health: Suraksha Family Shield    Suraksha General Insurance  ₹23,276/year
```

The smoke test grew from 45 to **55** checks: the hand-checked ₹1.7 crore and ₹20 lakh
figures, live suggestions, "no life cover needed" for a single 24-year-old, a 422 for
an invalid questionnaire, published assumptions, and save, list and delete for the demo user.

**A Windows PowerShell 5.1 quirk.** `Invoke-RestMethod` showed `₹1.7 crore` as
`â¹1.7 crore`. JSON is UTF-8 by definition (RFC 8259), and our `Content-Type:
application/json` is correct, but PS 5.1 falls back to Latin-1 when no `charset` is
declared. Browsers and PowerShell 7 decode it correctly. Our scripts compare numbers, not
₹ strings, so we documented it rather than changing every service's content type.

---

## Commands used in this phase

```powershell
cd services\coverage-advisor-service
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "create saved plans"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\python.exe -m pytest -q --cov=app
cd ..\..
.\scripts\run-all.ps1
.\scripts\smoke-test.ps1
# graceful degradation experiment: stop only catalogue-service, then call the advisor
$conn = Get-NetTCPConnection -LocalPort 8002 -State Listen
taskkill /PID $conn.OwningProcess /T /F
.\scripts\stop-all.ps1
```

## Try it yourself

1. Open <http://127.0.0.1:8005/docs>, **Authorize** with the internal key, and run
   `POST /api/v1/advisor/plans` with the built-in example. Then change `children_ages` to
   `[]` and `has_spouse` to `false`, and watch life cover become "not needed".
2. Set `spouse_annual_income_paise` to 15 lakh (1500000_00) and see how much the life cover drops.
3. Stop catalogue-service and send the same request five times quickly. Watch the
   response time fall once the breaker opens, and recover 30 s after you restart catalogue.

## Check yourself

1. Why is the real return about 1.42% and not 7.5 − 6 = 1.5%?
2. Why does the family need about 25 years of expenses, not 31, for 31 years of support?
3. Why does the advisor say a single person with no dependants needs no life cover?
4. What does `-(-a // b)` compute, and why round cover up?
5. What is false precision, and how did we avoid it?
6. Why is employer health cover not subtracted from the recommendation?
7. What does `return_exceptions=True` change in `asyncio.gather`?
8. Why is a 422 from catalogue skipped silently while a 500 is logged?
9. Why use one `wait_for` budget instead of relying on per-call timeouts?
10. Describe the three circuit-breaker states and what moves between them.
11. Why must the advisor's `/ready` not check catalogue-service?
12. Why does the async endpoint use `run_in_threadpool` to save the plan?

<details><summary>Answers</summary>

1. Growth and inflation compound multiplicatively: (1.075 / 1.06) − 1 ≈ 1.415%.
2. The unspent payout keeps earning a real return. The annuity factor for 31 years at 1.415% is about 24.95.
3. Life cover replaces income for people who depend on it. With no dependants it protects no one.
4. Ceiling division (round up to a multiple of b). Rounding down would leave the family short.
5. Showing a long-range estimate to the paisa implies accuracy it doesn't have. We round to ₹1,000.
6. It ends when you leave the job, which is often when you need it most.
7. Exceptions become values in the results list instead of cancelling everything.
8. A 4xx is a normal "this product doesn't fit" answer. A 5xx means something is broken.
9. Per-call timeouts add up across many calls. A budget caps the total wait the user feels.
10. Closed (calls pass; failures counted) → open after N failures (calls refused instantly) →
    half-open after the cool-down (one trial). Success closes it, and failure re-opens it.
11. A catalogue outage would remove every advisor replica from service, though plans still work.
12. The database driver blocks. Calling it directly would freeze the event loop for all requests.
</details>

## Glossary additions
Inflation · Real return · Fisher equation · Present value · Annuity factor · Needs-based
method · Human Life Value · Income multiple · Family floater · Super top-up · Deductible ·
Cross-field validation · `Annotated` type alias · False precision · Ceiling division ·
Fan-out · `asyncio.gather` · `return_exceptions` · Time budget · Graceful degradation ·
Circuit breaker (closed/open/half-open) · Contract testing · `run_in_threadpool` ·
Dependency override
