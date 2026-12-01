# catalogue-service (FastAPI, port 8002)

Owns **insurers, insurance products, comparisons and price quotes**. Everything is public
(no login). GET responses are cacheable (`Cache-Control: public, max-age=300`).

> All insurer and product names are **fictional**. Prices come from simplified,
> illustrative rating models (`app/services/pricing.py`), not real filed rates.

## Endpoints (all under `/api/v1/catalogue`, all need `X-Internal-Key` from the gateway)

| Method | Path | Purpose | Errors |
|--------|------|---------|--------|
| GET | `/categories` | The 4 insurance types, explained, with plan types and feature help texts | — |
| GET | `/insurers` · `/insurers/{slug}` | Insurers with claim settlement ratio, networks, product count | 404 `INSURER_NOT_FOUND` |
| GET | `/products` | Browse: `category`, `insurer`, `plan_type`, `q`, `max_premium_paise`, `min_rating`, `sort` (`premium_asc`, `premium_desc`, `rating`, `claim_ratio`, `name`), `page`, `page_size` | 422 |
| GET | `/products/{slug}` | Full detail: features in plain language + `quote_hints` for building a form | 404 `PRODUCT_NOT_FOUND` |
| GET | `/compare?slugs=a,b,c` | 2–4 products of the same category side by side; `best` marks winning values | 422 `COMPARE_COUNT`, `MIXED_CATEGORIES`; 404 |
| POST | `/products/{slug}/quote` | Price for a specific person/vehicle (body chosen by `category`) | 422 `CATEGORY_MISMATCH`, `AGE_NOT_ELIGIBLE`, `COVER_OUT_OF_RANGE`, `COVER_STEP`, `TOO_MANY_MEMBERS`, `IDV_REQUIRED`, `INVALID_NCB`, `ADDON_NOT_AVAILABLE`, `ADDON_NOT_ELIGIBLE`, `ADDONS_NOT_ALLOWED`, `TERM_OUT_OF_RANGE`, `TERM_EXCEEDS_MATURITY_AGE` |

Quote bodies (see `/docs` for full schemas):

```json
{"category": "health", "eldest_member_age": 34, "adults": 2, "children": 1, "sum_insured_paise": 1000000000}
{"category": "motor_car", "idv_paise": 60000000, "vehicle_age_years": 3, "engine_cc": 1197, "ncb_percent": 20, "addons": ["zero_depreciation"]}
{"category": "term_life", "age": 30, "cover_paise": 1000000000, "term_years": 30, "smoker": false}
```

## Pricing model (summary)

| Category | Formula | GST |
|----------|---------|-----|
| Health | `base_rate x cover units (first 5L x1, next 5L x0.45, rest x0.12) x age band x members (1 + 0.55 per extra adult + 0.25 per child)` | 0% (individual health exempt since 22 Sep 2025) |
| Motor | Third-party slab by engine cc (IRDAI tariff) + owner PA Rs 375 + own damage `IDV x rate x vehicle-age factor` − NCB + add-ons | 18% |
| Term life | `base_rate x cover lakhs x 1.075^(age−30) x term factor` (+60% for tobacco users) | 0% (individual life exempt) |

## Data

`insurers` (12, loaded from `data/fixtures/insurers.json`) and `products` (60).
`products.features` is JSON validated by a Pydantic model per category
(`app/domain/features.py`). `indicative_premium_paise` is stored for SQL sorting.

## Run and test (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.seed --reset
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8002 --reload
.\.venv\Scripts\python.exe -m pytest -q --cov=app
```
