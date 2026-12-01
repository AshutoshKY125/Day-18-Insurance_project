# vehicle-status-service (Flask, port 8004)

Lets car and bike owners **check a vehicle's insurance status without logging in**, by
registration number. Answers in plain language with legal and no-claim-bonus advice.
Personal data is masked (owner `R*** S***`, policy `SGI****4512`).

> Synthetic demo data. Not connected to VAHAN or the Insurance Information Bureau.

## Endpoint

| Method | Path | Auth | Success | Errors |
|--------|------|------|---------|--------|
| GET | `/api/v1/vehicles/{registration_number}/insurance-status` | `X-Internal-Key` (gateway) | 200 status | 422 `INVALID_REGISTRATION_NUMBER` (with examples), 404 `VEHICLE_NOT_FOUND`, 401 |
| GET | `/health`, `/ready` | none | 200 / 503 | — |

Flask generates no `/docs` page, so this table is the documentation.
The gateway puts this route in the **`lookup` rate-limit bucket** (30/min per IP) to slow
down scraping.

Accepted formats (normalised, case-insensitive, spaces/dashes/dots ignored):
`MH12AB1234`, `mh 12 ab 1234`, `DL3CAB0001`, `KA01M1234`, Bharat series `22BH1234AA`.

### Statuses

| `status` | Meaning |
|----------|---------|
| `active` | A policy covers today (with `renewed: true` if the next one is already bought) |
| `expiring_soon` | Covers today but ends within `EXPIRING_SOON_DAYS` (30) and is not yet renewed |
| `expired` | The latest policy ended before today (advice: fine, NCB 90-day window, inspection) |
| `not_insured` | No policy on record |

"Today" is the **Indian calendar date** (`insurewise_common.clock.today_ist`).

## Demo registration numbers

| Number | Status on the day you seed |
|--------|----------------------------|
| `MH12AB1234` | active (200 days left) |
| `KA05MJ2024` | expiring soon (12 days) |
| `DL3CAB0001` | expired 45 days ago |
| `GJ01RT7777` | expired 400 days ago |
| `TN09XY9999` | not insured |
| `UP32GH4321` | active, third-party only |
| `22BH1234AA` | active, renewal already bought |

Statuses drift as days pass. Run `python -m app.seed --reset` to refresh them.
500 vehicles in total, about 60% active, 15% expiring, 15% expired and 10% uninsured.

## Run and test (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.seed --reset
.\.venv\Scripts\python.exe -m flask --app app.main run --port 8004 --debug
.\.venv\Scripts\python.exe -m pytest -q --cov=app
```
