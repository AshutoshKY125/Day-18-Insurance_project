# coverage-advisor-service (FastAPI, port 8005)

A guided planner that answers **"how much insurance do I actually need?"** for young
professionals, in plain language and without sales jargon. It is honest when the answer
is "you don't need this yet". Every assumption is published.

## What it recommends

| Area | Method |
|------|--------|
| **Term life** | Needs-based: present value of the family's continuing living costs for the years they depend on you (+ loans + goals − savings − existing cover), rounded up to ₹10 lakh (minimum ₹25 lakh). Cross-checked against 10–15× income and insurer limits (25×/20×/15×/10× income by age). **No dependants → no life cover.** |
| **Health** | City-tier base (metro ₹10L, tier-2 ₹7L, tier-3 ₹5L) + ₹5L per extra family member (max 2 steps). Employer cover is not counted. Suggests base + super top-up above ₹15L. Separate senior policy for dependent parents. |
| **Motor** | Third-party always (law). Comprehensive for cars. Zero-dep up to 5 years. Comprehensive for bikes ≤ 3 years. |
| **Emergency fund** | 6 months of expenses in easy-access savings. |
| **Avoid** | Endowment/ULIP/money-back, return-of-premium term, relying on employer cover, hiding smoking or illness. |

Worked example (29, metro, ₹18L income, ₹60k/month, non-earning spouse, child aged 2,
₹40L home loan, ₹3L saved): **₹1.7 crore term cover for 31 years**, ₹20 lakh family
health cover (₹5L base + ₹15L super top-up). See `tests/unit/test_planner.py` for the
calculation line by line.

## Endpoints (under `/api/v1/advisor`, all need `X-Internal-Key` from the gateway)

| Method | Path | Auth | Purpose | Success |
|--------|------|------|---------|---------|
| POST | `/plans?suggestions=true` | optional | Questionnaire → plan (+ priced products) | 200 guest / **201** saved |
| GET | `/plans` | required | My saved plans | 200 |
| GET | `/plans/{id}` | owner | One saved plan | 200 / 404 `PLAN_NOT_FOUND` |
| DELETE | `/plans/{id}` | owner | Delete | 204 |
| GET | `/assumptions` | public | Every number the maths uses, with explanations | 200 (cacheable) |

## Talking to catalogue-service (first service-to-service call)

- Direct HTTP to `CATALOGUE_SERVICE_URL` with `X-Internal-Key`, not through the gateway.
- Lists up to 8 candidate products and **quotes them concurrently** (`asyncio.gather`), then keeps the 3 cheapest.
- A product that rejects the person (422) is skipped. One failing quote doesn't affect the others.
- **Graceful degradation:** if catalogue-service is down or slower than `SUGGESTIONS_TIMEOUT_SECONDS` (4 s total), the plan is returned without suggestions and with a note.
- **Circuit breaker:** after 2 failures in a row, calls are skipped for 30 s, then one trial call is made. Measured live: requests with catalogue down dropped from ~3.6 s to ~6 ms once the breaker opened.
- `/ready` checks only this service's database, so catalogue being down doesn't take the advisor out of service.

## Run and test (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8005 --reload
.\.venv\Scripts\python.exe -m pytest -q --cov=app
```
