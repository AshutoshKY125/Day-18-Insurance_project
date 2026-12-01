# Phase 03 — Catalogue service and vehicle-status service (Flask)

**You will learn:** domain modelling with enums and typed value objects; storing varied
attributes (columns vs JSON vs EAV); denormalisation; insurance pricing models with exact
money maths; structural typing with `Protocol`; discriminated unions; eager loading and the
N+1 problem; stable pagination; LIKE-wildcard escaping; HTTP caching; Flask app factories,
blueprints, `scoped_session` and request hooks; dates vs timestamps and "today in India";
input normalisation with regular expressions; masking personal data; anti-scraping rate
limits; shared seed fixtures; statistical tests for generated data.

**Prerequisites:** [Chapter 02](02-auth-and-gateway.md). Primers used again: ORM, session,
migration, Pydantic contract, token bucket, error envelope, defence in depth.

**Files covered:**
- Library: `insurewise_common/clock.py` (`db.py` now re-exports `utcnow` from it)
- `data/fixtures/insurers.json`
- `services/catalogue-service/**`
- `services/vehicle-status-service/**`
- Gateway: `app/routing.py`, `app/config.py`, `app/main.py` (new routes and bucket)
- `scripts/smoke-test.ps1` (Phase 3 checks), `scripts/run-all.ps1` (docs hint)
- `docs/adr/0009-product-features-as-validated-json.md`

---

## The big picture

```mermaid
flowchart LR
    B[Browser] -->|GET /api/v1/catalogue/...  public, cacheable| G[api-gateway]
    B -->|POST /api/v1/catalogue/products/x/quote| G
    B -->|GET /api/v1/vehicles/MH12AB1234/insurance-status<br/>public, 30 req/min| G
    G -->|default bucket| C[catalogue-service :8002<br/>FastAPI]
    G -->|lookup bucket| V[vehicle-status-service :8004<br/>Flask]
    C --- CDB[(insurers, products)]
    V --- VDB[(vehicles, vehicle_policies)]
    F[data/fixtures/insurers.json] -. seed .-> C
    F -. seed .-> V
```

Both services are **public** (no account needed). That is a product decision: comparing
insurance or checking a vehicle should never require sign-up. It is also why both are
**read-mostly** and why the vehicle lookup gets a stricter rate limit.

---

## Part A — Shared pieces

### `insurewise_common/clock.py`

```python
IST = timezone(timedelta(hours=5, minutes=30), name="IST")

def today_ist() -> date:
    return now_ist().date()
```
> **Primer — Instants vs calendar dates**
> An *instant* is a point on the global timeline (`2026-12-01T20:00Z`). It is the same
> moment everywhere, so we store it in UTC. A *calendar date* (`2026-12-02`) depends on
> **where** you stand: at 20:00 UTC on 1 December it is already 01:30 on **2 December** in
> India. Insurance validity is defined in calendar days ("valid until 13 Dec"), so "is it
> valid today?" must use the **Indian** date. Using the UTC date would treat a policy that
> expired at midnight IST as valid for 5½ more hours.

- India has one fixed offset and no daylight saving, so a fixed `timezone(...)` is exact.
  (`ZoneInfo("Asia/Kolkata")` also works, but needs the `tzdata` package on Windows.)
- `utcnow` moved here from `db.py`, because a clock should not need SQLAlchemy. `db.py`
  re-exports it, so old imports keep working. **Re-exporting** is how libraries move code
  without breaking callers.
- `test_today_ist_is_ahead_of_utc_just_after_midnight` fakes the clock with
  `monkeypatch` to prove the boundary case.

### `data/fixtures/insurers.json`

Catalogue and vehicle-status both need insurer names, and **neither may read the other's
database** (ADR 0003). The options were to call the other service's API during seeding
(which couples the seeds and needs it running) or to share a **hand-written fixture file**
in the repository. The fixture wins: it is versioned, reviewable and dependency-free.
All twelve insurers are **fictional**. Attaching invented claim ratios to real company
names would be misleading.

---

## Part B — catalogue-service (FastAPI)

### Folder map (new parts)

```
app/
├── domain/
│   ├── enums.py        categories, plan types, add-ons... + plain-language labels
│   └── features.py     typed features per category + comparison rows + highlights
├── services/
│   ├── pricing.py      premium calculation (pure functions)
│   └── catalogue.py    use cases: list, detail, compare, quote, insurers, categories
└── repositories/catalogue.py   filtered/sorted/paginated queries
```
New here: a **`domain/` package**, the business *vocabulary* and *rules*, free of
database and HTTP code. `services/` orchestrates domain rules with data access.

### `app/domain/enums.py`

> **Primer — Ubiquitous language (Domain-Driven Design)**
> Code should use the same words as the business. "Family floater", "IDV", "no-claim
> bonus" and "third-party" become `PlanType.FAMILY_FLOATER`, `idv_paise`, `ncb_percent` and
> `PlanType.THIRD_PARTY`. When the code and the experts speak the same language,
> misunderstandings show up as obviously wrong code.

```python
class Category(StrEnum):
    HEALTH = "health"
    ...
    @property
    def is_motor(self) -> bool:
        return self in (Category.MOTOR_CAR, Category.MOTOR_BIKE)
```
Enums turn "magic strings" into named, checkable values. Pydantic rejects
`category=pets` with a 422 automatically, and FastAPI lists the allowed values in `/docs`.

Each enum has a **label dictionary** (`PLAN_TYPE_LABELS`, `ROOM_RENT_LABELS`...) with
plain-language text. This is where the "no sales jargon" requirement is implemented:
`one_percent_of_si` becomes "Capped at 1% of cover per day".

### `app/domain/features.py`: the storage decision (ADR 0009)

The module docstring compares four ways to store category-specific attributes. The
chosen one is a **JSON column validated by a Pydantic model per category**:

```python
class _Features(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

class HealthFeatures(_Features):
    room_rent: RoomRent
    copay_percent: int = Field(ge=0, le=50)
    ped_waiting_months: int = Field(ge=0, le=48)
    ...
```
- `extra="forbid"`: a misspelt key (`copay_precent`) is an **error**. The default
  `"ignore"` would silently drop it, and the product would show "0% co-pay", which is a
  dangerous lie in insurance.
- `frozen=True`: feature objects are immutable values.
- Validated on **write** (seed calls `parse_features`) and on **read**
  (`ProductView.of(...)`). Bad data cannot enter, and it cannot sneak out if someone
  edits the database by hand.

```python
@dataclass(frozen=True, slots=True)
class FeatureRow:
    key: str
    label: str
    help: str
    get: Callable[[Any], Any]
    show: Callable[[Any], str]
    better: Better = None
```
One declaration per feature drives **three** screens: product detail (`feature_list`),
comparison table (`rows`) and the category glossary (`/categories`). `get` extracts the raw
value, `show` formats it for people, and `better` says which direction is good
(`"lower"` for co-pay, `"higher"` for claim settlement ratio), so the UI can highlight the
winner. Functions stored in a data structure like this are sometimes called a
*table-driven* design: adding a row adds a feature everywhere.

The help texts are the heart of the "no jargon" goal, for example:
> *"Room-rent caps are a hidden trap: a costlier room shrinks the whole bill payout in
> proportion, not just the room charge."*

`highlights()` produces 3–4 card bullets from the features, choosing what people most
often miss (room cap, co-pay, waiting period, "does NOT repair your own vehicle" for
third-party).

### `app/models.py`

```python
    base_rate: Mapped[int]
    min_cover_paise: Mapped[int] = mapped_column(BigInteger)
    ...
    features: Mapped[dict[str, Any]] = mapped_column(JSON)
    indicative_premium_paise: Mapped[int] = mapped_column(BigInteger, index=True)
    rating_x10: Mapped[int] = mapped_column(SmallInteger)
```
- **`BigInteger` for paise.** ₹10 crore = 10,000,000,000 paise, while a 32-bit `INTEGER`
  tops out at 2,147,483,647 (about ₹2.1 crore in paise). SQLite would not complain (its
  integers are 64-bit), but PostgreSQL would overflow in Phase 8. **Choose column sizes
  for the strictest database you target.**
- `rating_x10` (42 = 4.2★) and `claim_settlement_ratio_bps` (9712 = 97.12%) are
  **scaled integers**, the same idea as paise: exact comparisons, no float surprises.
- `JSON` is portable: native `json` on PostgreSQL, text on SQLite.

> **Primer — Denormalisation**
> *Normalised* data stores each fact once. *Denormalised* data stores a derived copy
> (here `indicative_premium_paise`, computable from `base_rate` and `features`) to make
> reads fast: "sort 60 products by price" becomes an indexed `ORDER BY` instead of running
> the pricing engine 60 times per request. The cost is keeping the copy up to date, so it
> must be recomputed whenever its inputs change. Here only the seed writes products.
> A future admin API must do the same.

`base_rate` deliberately has a **category-dependent unit** (paise per lakh for
health/term, basis points of IDV for motor), documented in the comment. It keeps one
table, at the price of needing the comment. That is a pragmatic trade-off, written down.

### `app/services/pricing.py`

> **Primer — Insurance rating**
> A **premium** is roughly *expected claims + expenses + profit*. Insurers estimate
> expected claims with **rating factors**: things that change the risk (age, cover
> amount, family size, vehicle value and age, smoking). A *base rate* for a reference
> customer is multiplied by a factor for each way the real customer differs. Our models
> are simplified but have the right **shape**.

Key ideas, one by one:

**1. Pure functions + `Protocol`.**
```python
class PricedProduct(Protocol):
    category: str
    plan_type: str
    base_rate: int
    ...
```
> **Primer — Structural typing (`typing.Protocol`)**
> A Protocol says "anything with these attributes will do", which is duck typing that
> type checkers understand. The ORM `Product` satisfies it, and so does the test's tiny
> `FakeProduct` dataclass. Pricing therefore needs **no database** to test, which is
> why `test_pricing.py` can check 50+ cases in milliseconds.

**2. Lines, not just a total.**
```python
@dataclass(frozen=True, slots=True)
class PriceBreakdown:
    base_lines: list[PriceLine]
    addon_lines: list[PriceLine] = field(default_factory=list)
    gst_rate_bps: int = 0

    @property
    def gst_paise(self) -> int:
        return apply_rate_bps(self.base_premium_paise + self.addons_paise, self.gst_rate_bps)
```
Every line is rounded once to whole paise, and totals are **sums of the rounded lines**,
so the invoice always adds up exactly. (`field(default_factory=list)` is needed because
a mutable default `= []` would be **shared** between all instances, a classic Python bug.)

**3. Health: diminishing cost per lakh.**
```python
def health_cover_units(sum_insured_paise: int) -> Decimal:
    lakhs = Decimal(sum_insured_paise) / PAISE_PER_LAKH
    first = min(lakhs, Decimal(5))
    second = min(max(lakhs - 5, Decimal(0)), Decimal(5))
    rest = max(lakhs - 10, Decimal(0))
    return first + second * Decimal("0.45") + rest * Decimal("0.12")
```
Most hospital bills are small, so the first lakhs carry most of the risk. That is why
₹1 crore of cover costs far less than 20 × ₹5 lakh. Age uses **bands** (an age of 46 costs
2× an age of 30). Family floaters add 55% per extra adult and 25% per child.

**4. Motor: regulated + risk-based parts.**
```python
CAR_TP_SLABS: tuple[tuple[int, int], ...] = ((1000, 209_400), (1500, 341_600), (10_000, 789_700))
```
**Third-party** premiums are set by the regulator in engine-size slabs, so every insurer
charges the same and only **own damage** competes on price:
`OD = IDV × rate × vehicle-age factor`, minus the **no-claim bonus** (20–50% for
claim-free years), plus add-ons priced as a % of net OD (zero depreciation 20%) or flat
(roadside assistance ₹199). Business rules become explicit errors:
- third-party plans can't have add-ons (`ADDONS_NOT_ALLOWED`);
- zero depreciation only applies up to 5 years of vehicle age (`ADDON_NOT_ELIGIBLE`);
- NCB must be a standard slab (`INVALID_NCB`).

> **Primer — IDV (Insured Declared Value)**
> Roughly the vehicle's current market value: the maximum the insurer pays if it is
> stolen or written off. Higher IDV means a higher own-damage premium and a bigger payout.

**5. Term: exponential age curve.** `1.075 ** (age - 30)` means about +7.5% per year of age.
Mortality risk grows roughly exponentially with age. Tobacco users pay +60%.

**6. Tax as data, and a real-world correction.**
```python
GST_RATE_BPS: dict[Category, int] = {
    Category.HEALTH: 0,
    Category.TERM_LIFE: 0,
    Category.MOTOR_CAR: 1800,
    Category.MOTOR_BIKE: 1800,
}
```
CLAUDE.md originally said "GST 18% on premiums". That was outdated: from **22 September
2025** the GST Council exempted **individual** health and life insurance premiums, while
motor stays at 18%. We fixed CLAUDE.md, SKILLS.md and the architecture doc. The lesson:
**tax and regulatory values change, so keep them as data in exactly one place**, and
re-check domain assumptions instead of trusting an old spec.

**7. The worked example as a test.** `test_motor_comprehensive_full_breakdown` recomputes a
car quote by hand in comments: TP ₹3,416, PA ₹375, OD ₹12,600, NCB −₹2,520, zero-dep
₹2,016, GST ₹2,859.66, total ₹18,746.66. If anyone changes a formula, this test names the
exact line that moved.

### `app/schemas.py`: discriminated union

```python
class HealthQuoteRequest(BaseModel):
    category: Literal["health"]
    ...
class MotorQuoteRequest(BaseModel):
    category: Literal["motor_car", "motor_bike"]
    ...
QuoteRequest = Annotated[
    HealthQuoteRequest | MotorQuoteRequest | TermQuoteRequest, Field(discriminator="category")
]
```
> **Primer — Discriminated (tagged) union**
> One endpoint accepts three different body shapes. A **discriminator** field
> (`category`) tells Pydantic which shape to validate against, instead of trying each in
> turn and returning confusing combined errors. `/docs` shows all three schemas with the tag.
> It is the JSON equivalent of `match category: case "health": ...`.

The service still checks that the body's category matches the **product's** category
(`CATEGORY_MISMATCH`). The schema can only check shape. Cross-checking against stored data
is business logic.

### `app/repositories/catalogue.py`

**Eager loading and N+1.**
```python
    stmt = (
        select(Product)
        .join(Product.insurer)
        .options(contains_eager(Product.insurer))
        .where(Product.is_active.is_(True))
    )
```
> **Primer — The N+1 query problem**
> Load 20 products (1 query), then touch `product.insurer.name` for each: with lazy
> loading that is 20 more queries, 21 in total. It is invisible in code and painful in
> production. Fixes: **`contains_eager`** (fill the relationship from a JOIN you already
> wrote, which we need anyway to filter and sort by insurer fields), **`joinedload`** (let
> SQLAlchemy add the JOIN), or **`selectinload`** (one extra `WHERE id IN (...)` query,
> used in vehicle-status for the one-to-many policies).

**Stable pagination.**
```python
    ProductSort.RATING: (Product.rating_x10.desc(), Product.id.asc()),
```
SQL returns rows with **equal sort keys in no guaranteed order**, and the order may differ
between the query for page 1 and the one for page 2, so a product can appear twice and
another never. A unique **tie-breaker** (`id`) fixes it.
`test_pagination_never_repeats_or_skips` walks 4 pages of 17 sorted by rating (many ties)
and checks that all 60 slugs appear exactly once.

**Counting.**
```python
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
```
Counting the *same* filtered query as a subquery guarantees `total` matches the items.
`order_by(None)` drops sorting, which is pointless for a count.

**LIKE escaping.**
```python
def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
```
In SQL `LIKE`, `%` means "anything" and `_` means "any one character". The search text is
still a *bound parameter* (no SQL injection), but unescaped wildcards change its meaning,
so a search for `%%` would match every product. The tests prove `%%` and `__` now match nothing.

**GROUP BY in one query.** `list_insurers` counts products per insurer with an `OUTER JOIN`
+ `GROUP BY`. `outerjoin` keeps insurers that have 0 active products (an inner join would
drop them).

### `app/services/catalogue.py`

- `ProductView` bundles product + insurer + **parsed** features, so the rest of the code
  never touches raw JSON.
- `compare()` validates **2–4 unique** slugs (`dict.fromkeys` removes duplicates while
  keeping order), reports *which* slugs are missing, refuses mixed categories, keeps the
  user's chosen order, and prepends a "Price for a typical customer" row.
- `_best_indexes` returns **nothing** when all values tie or any is missing. Highlighting
  every column as "best" would be noise.
- `quote()` returns `valid_until` = now + 24 h. Order-service (Phase 6) will **re-quote on
  the server** at purchase time instead of trusting a price sent by the browser, because
  anyone can edit a request in their browser's dev tools.

### `app/api/v1/catalogue.py`: HTTP caching

```python
def _cacheable(response: Response, settings: Settings) -> None:
    response.headers["Cache-Control"] = f"public, max-age={settings.cache_max_age_seconds}"
```
> **Primer — HTTP caching**
> `Cache-Control: max-age=300` lets the browser reuse a response for 5 minutes without
> asking again. `public` also allows **shared** caches (CDNs, corporate proxies), which is
> safe only for data that is the same for everyone and not personal. `no-store` forbids
> any storing (our gateway default, Phase 2). Catalogue reads are identical for all users
> and change rarely, the ideal case for caching.

The gateway's security middleware only sets `no-store` **if the upstream didn't choose**,
so the catalogue's decision passes through. Phase 2's design choice pays off here and is
tested on both sides. Quotes (`POST`, personal) are never cached.

Query parameters use `Annotated[..., Query(...)]` with limits (`q` 2–60 chars, `page_size`
≤ 100, enums for `category`/`plan_type`/`sort`), so invalid input is a 422 before any SQL runs.

### `app/seed.py`

- Insurers come from the fixture. Products come from **templates** per category with
  seeded variation (`rng.randint(140_000, 190_000)` base rates, random but realistic feature
  choices). Licensing rules are respected: term plans only from **life** insurers, motor only
  from **general** insurers (tested).
- `indicative_premium()` is computed for every product with the real pricing engine.
- The first seed showed car comprehensive at about ₹27k for a ₹6 lakh car, which is too
  high. The own-damage rate was lowered to 1.5–2.3% of IDV, giving ₹18–21k. Looking at
  generated data with a quick script (min/median/max per plan) is cheap and catches
  unrealistic models early.

### Tests (74, 98% coverage)

| File | Highlights |
|------|-----------|
| `unit/test_pricing.py` | hand-calculated health, motor and term prices; every age band boundary; TP slabs; every validation error code; add-on de-duplication; reference profiles |
| `unit/test_domain_and_seed.py` | `extra="forbid"`; plain-language highlights; best-value logic incl. ties and missing data; seed determinism, counts per category, licensing rules, idempotency |
| `integration/test_catalogue_api.py` | default price sort; combined filters; claim-ratio sort; **pagination stability**; search by product or insurer; **wildcard escaping**; inactive products hidden; 422 for bad params; cache headers; compare happy path + 5 error cases; quotes for all 3 categories with totals that add up; internal key |

---

## Part C — vehicle-status-service (our first Flask service)

### FastAPI vs Flask, side by side in this project

| Concern | FastAPI services | vehicle-status (Flask) |
|---------|------------------|------------------------|
| App creation | `create_app()` + module-level `app = create_app()` for uvicorn | `create_app()` only. `flask --app app.main run` finds the factory by name |
| Route grouping | `APIRouter(prefix=...)` | `Blueprint(..., url_prefix=...)` |
| Guard on all routes | `APIRouter(dependencies=[Depends(guard)])` | `@bp.before_request` |
| DB session per request | `Depends(get_db)` (yield dependency) | `scoped_session` + `teardown_appcontext` → `remove()` |
| Request validation | automatic from type hints | explicit: domain `parse()` raises `ValidationFailedError` |
| Response shape | `response_model=` | `Model.model_dump(mode="json")` returned as dict |
| Docs | automatic `/docs` | README table |
| Test client | `TestClient(app, headers=...)` | `app.test_client()` + `environ_base` |

### `app/database.py`: `scoped_session`

```python
db_session = scoped_session(SessionLocal)

def init_session_cleanup(app: Flask) -> None:
    @app.teardown_appcontext
    def remove_session(_exc: BaseException | None) -> None:
        db_session.remove()
```
> **Primer — `scoped_session`**
> A registry that returns **the same Session for the same thread** (thread-local
> storage). Flask handles each request on one thread, so `db_session()` anywhere during a
> request gives that request's session, with no parameter passing needed. `remove()` at the
> end of the request closes it and rolls back anything uncommitted, so the next request
> on that thread starts clean. Forgetting `remove()` leaks connections and leaves stale
> data visible between requests. **Flask-SQLAlchemy** automates exactly this pattern. We
> wrote it by hand to see the mechanism.

### `app/models.py`

- `start_date`/`end_date` are **`Date`**, not timestamps: validity is in whole calendar days.
- `insurer_name` is a **copied string**, not a foreign key to catalogue's `insurers` table,
  which lives in another database and belongs to another service. Copying reference data
  you need is the normal microservices answer to "no cross-service joins".
- `relationship(..., order_by="VehiclePolicy.end_date")` returns policies already sorted.

### `app/domain/registration.py`

```python
_STANDARD = re.compile(r"^([A-Z]{2})(\d{1,2})([A-Z]{0,3})(\d{4})$")
_BHARAT = re.compile(r"^(\d{2})BH(\d{4})([A-Z]{1,2})$")
_SEPARATORS = re.compile(r"[\s\-.]+")
```
> **Primer — Regular expressions, read aloud**
> `^` start, `$` end, `[A-Z]{2}` exactly two capital letters, `\d{1,2}` one or two digits,
> `[A-Z]{0,3}` zero to three letters, `( )` a **capture group** we can read back with
> `match.groups()`. `fullmatch` requires the whole string to match.
> `MH12AB1234` gives the groups `MH`, `12`, `AB`, `1234`.

**Normalise, then validate, then store normalised.** People type `mh 12 ab 1234`,
`MH-12-AB-1234` or `mh.12.ab.1234`. `normalise()` strips separators and upper-cases, so
all of these find the same vehicle. Validation then adds checks a regex can't express:
the state code must exist (`XX` is rejected), the serial can't be `0000`, and the RTO can't be
`00`. The error includes **examples**, so the UI can show the user what a valid number looks like.
`MAX_INPUT_LENGTH = 20` stops someone sending a megabyte "number".
The **Bharat (BH) series** (`22BH1234AA`) is for people who move between states often.
Telangana appears as both `TS` (older) and `TG` (current).

### `app/domain/status.py`

The rules are pure functions over dates, so `test_status_rules.py` tests them with
hand-built policies and a fixed `TODAY`. No database, no clock.

```python
    current = [p for p in policies if p.start_date <= today <= p.end_date]
```
`<=` on **both** ends: the start day and the **last day** count as covered.
(`test_last_day_of_cover_still_counts_as_insured`; an off-by-one here would wrongly tell
someone they are uninsured.)

The decision tree:
1. A policy covers today → **active**, or **expiring_soon** if ≤ 30 days remain and no
   renewal is already in place (`renewed` = a later policy starting by the day after expiry).
2. Otherwise, a past policy → **expired**, with days since expiry, the legal fine
   (Motor Vehicles Act §146/§196: ₹2,000 first offence, ₹4,000 repeat), the **90-day NCB
   window**, and the inspection note.
3. Otherwise → **not_insured**, with the legal warning.

Policy-type advice is added even when active: third-party "does not repair your own
vehicle", own-damage-only "make sure a separate third-party policy is active". These are
exactly the hidden facts people miss, in line with the project's purpose.

### `app/services/lookup.py`: privacy by design

```python
def mask_name(full_name: str) -> str:
    return " ".join(f"{part[0]}***" for part in full_name.split() if part) or "***"
```
A public endpoint that takes only a number plate must not reveal **who owns the car**.
Showing `R*** S***` lets an owner recognise their own vehicle without exposing anyone
else. Fixed-length stars hide name lengths too. Policy numbers are shortened to
`SGI****4512`, and logs record `MH12****34`, never the full plate.
`test_owner_name_is_never_exposed` reads the real owner name from the DB and checks it
appears nowhere in the response text.

The response carries `checked_on` (the Indian date used) and a **disclaimer** that the
data is synthetic. Telling users what data a judgement is based on is part of honest UX.

### `app/api/v1/vehicles.py`

```python
@bp.before_request
def require_internal_key() -> None:
    verify_internal_key(request.headers.get(INTERNAL_KEY_HEADER), get_settings()...)

@bp.get("/<string:registration_number>/insurance-status")
def insurance_status(registration_number: str):
    result = lookup.check_status(db_session(), registration_number, today_ist(), ...)
    return result.model_dump(mode="json")
```
- `<string:registration_number>` is a Flask **URL converter**: it captures one path segment.
- `model_dump(mode="json")` converts dates and enums to JSON-friendly strings. Flask turns
  the returned dict into a JSON response.
- `app.json.sort_keys = False` (in `main.py`) keeps the field order of the schema.
  Flask's default alphabetical order would put `advice` first.

**Why GET with the number in the URL?** It is a safe, idempotent read, so GET is correct
and cacheable. The trade-off is that URLs end up in access logs, which is why we mask
plates in our own logs.

### `app/seed.py`

- **Relative dates.** Policies are generated relative to `today_ist()` so the status mix
  is right on the day you seed. The README warns that it **drifts** (an "expiring" car
  eventually expires) and says how to refresh it with `--reset`.
- **Documented demo vehicles** (`DEMO_VEHICLES`) with guaranteed scenarios: active,
  expiring in 12 days, expired 45/400 days ago, never insured, third-party only, already
  renewed. Docs, smoke tests and you can rely on them.
- Realistic details: series letters skip **I** and **O** (they look like 1 and 0), Delhi
  RTOs are single digits, electric two-wheeler makes are always `electric`, and cars are
  more often comprehensive while bikes are more often third-party.
- Policy histories never start **before the vehicle was registered** (tested).

### Tests (53, 98% coverage)

A notable kind of test is in `test_seed_and_masking.py`:
```python
def test_status_mix_matches_the_documented_distribution():
    statuses = Counter(evaluate(...).status for v in seed_module.build_vehicles(TODAY))
    ...
    assert 0.53 <= share["active"] <= 0.67
```
> **Primer — Testing generated data statistically**
> When code produces random-looking data, you can't assert exact values for everything,
> but you can assert **properties**: counts within tolerance bands, every value valid,
> invariants (no policy before registration). Because the generator is seeded, the
> test is still deterministic. The bands only protect against legitimate future changes.

Other highlights: 8 valid and 10 invalid plate formats (including
`MH12AB1234; DROP TABLE vehicles`), every status boundary (30 vs 31 days, last day of
cover, renewal), the five demo vehicles through the real API, 404/422/405/401 envelopes,
and the owner-name leak check.

---

## Part D — Gateway and smoke test

```python
    RouteRule("/api/v1/catalogue", "catalogue", AuthMode.PUBLIC),
    RouteRule("/api/v1/vehicles", "vehicles", AuthMode.PUBLIC, rate_limit="lookup"),
```
Two rows, two URLs and one new bucket. That is the whole cost of exposing two services,
which shows the value of the table-driven gateway from Phase 2.

> **Primer — Anti-scraping rate limits**
> A public lookup by number plate is attractive to anyone wanting to harvest data in
> bulk (*scraping*). A separate, tighter bucket (30/min per IP versus 120 for browsing)
> keeps normal use smooth while making bulk harvesting very slow. Real systems add
> CAPTCHAs, bot detection and per-account quotas on top.

The smoke test grew from 16 to **35** live checks, including statuses of four demo
vehicles, quotes with and without GST, a refused health-vs-term comparison, and both new
services rejecting calls that bypass the gateway.

Live output captured during the phase:

```text
Third-party liability (fixed by IRDAI)            3,416.00
Owner-driver accident cover                         375.00
Own damage                                       13,041.00
No-claim bonus (20%)                             -2,608.20
Add-on: zero depreciation                         2,086.56
GST (18%)                                         2,935.86
TOTAL: 19,246.22
```
and for `KA05MJ2024`: *"Insured, but the policy expires in 12 day(s), on 13 Dec 2026."*
with owner `U*** D***` and policy `SGI****0002`.

---

## Commands used in this phase

```powershell
# catalogue-service
cd services\catalogue-service
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "create insurers and products"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic downgrade base
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\python.exe -m app.seed --reset
.\.venv\Scripts\python.exe -m pytest -q --cov=app --cov-report=term-missing

# vehicle-status-service (same steps), then run it the Flask way:
cd ..\vehicle-status-service
.\.venv\Scripts\python.exe -m flask --app app.main run --port 8004 --debug

# everything
cd ..\..
.\scripts\run-all.ps1
.\scripts\smoke-test.ps1
.\scripts\stop-all.ps1
```

## Try it yourself

```powershell
.\scripts\run-all.ps1
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/vehicles/DL3CAB0001/insurance-status" | Select-Object status, message, advice
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/catalogue/products?category=term_life&sort=claim_ratio" | Select-Object -ExpandProperty items | Select-Object name, indicative_premium_display
(Invoke-RestMethod "http://127.0.0.1:8000/api/v1/catalogue/compare?slugs=suraksha-arogya-secure,jeevani-arogya-secure").rows | Format-Table label, values, best
```

## Check yourself

1. Why does "is this policy valid today?" use the Indian date rather than the UTC date?
2. Name two reasons the product features are JSON validated by Pydantic rather than columns.
3. Why is `indicative_premium_paise` stored when it can be computed?
4. What goes wrong with `ORDER BY rating LIMIT 20 OFFSET 20` and how do we fix it?
5. A user searches the catalogue for `%`. What would happen without `_escape_like`?
6. Why is `min_cover_paise` a `BigInteger` even though SQLite doesn't need it?
7. What does `Field(discriminator="category")` give us over a plain union?
8. Why does order-service re-quote at purchase time instead of using the browser's price?
9. In Flask, what replaces FastAPI's `Depends(get_db)`, and what happens if you forget `remove()`?
10. Why does the vehicle lookup mask the owner's name, and why fixed-length stars?
11. How can a test of random-looking seed data still be deterministic and meaningful?
12. Why is GST now 0 for health and term quotes?

<details><summary>Answers</summary>

1. Validity is defined in Indian calendar days. Between 00:00 and 05:30 IST the UTC date is
   still yesterday, which would extend an expired policy's validity.
2. Any two of: categories have different features; no migration per new feature; strict
   validation (`extra="forbid"`); one table instead of many; better than untyped EAV.
3. So lists can sort and filter by price with an indexed SQL `ORDER BY` instead of
   running the pricing engine per product per request (denormalisation).
4. Rows with equal ratings have no guaranteed order, so pages can repeat or skip items.
   Add a unique tie-breaker (`id`).
5. `%` would be a wildcard and match every product.
6. PostgreSQL's 32-bit INTEGER overflows above about ₹2.1 crore in paise. We design for the
   strictest target database.
7. Pydantic validates against exactly one model chosen by the tag, gives clear errors and
   documents each variant in OpenAPI.
8. Request bodies can be edited by the client, so prices must be computed by the server.
9. `scoped_session` plus `teardown_appcontext` calling `db_session.remove()`. Without it,
   connections leak and a thread's next request may see stale state.
10. The endpoint is public and keyed only by a visible number plate. Masking lets owners
    recognise their vehicle without exposing identities. Fixed-length stars also hide name lengths.
11. The generator is seeded (same data every run), and the test asserts properties
    (ranges, invariants) rather than exact values.
12. From 22 Sep 2025 the GST Council exempted individual health and life insurance
    premiums. Motor remains at 18%.
</details>

## Glossary additions
Ubiquitous language · Domain package · Scaled integer · Denormalisation · Rating factor ·
Base rate · IDV · No-claim bonus (NCB) · Third-party vs own damage · Zero depreciation ·
Structural typing / Protocol · Discriminated union · N+1 queries · Eager loading
(contains_eager / joinedload / selectinload) · Tie-breaker · LIKE wildcard escaping ·
Cache-Control (public, max-age, no-store) · Blueprint · scoped_session · URL converter ·
Instant vs calendar date · IST · Normalisation · Capture group · BH series · PII masking ·
Scraping · Reference data copy · Statistical property test · Table-driven design
