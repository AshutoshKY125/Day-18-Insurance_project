# policy-analyzer-service (FastAPI, port 8003)

Upload a **health or motor policy PDF** and get the clauses that matter at claim time:
waiting periods, co-payment, room-rent caps, proportionate deduction, sub-limits,
deductibles, depreciation, claim deadlines, exclusions and renewal limits. Each one is
explained in plain language, rated `high | medium | low | good`, and quoted from the
document with its page number.

The engine is an **offline rule engine** (no AI API, no cost, deterministic; ADR 0004).
It sits behind a `ClauseExtractor` interface so another extractor could replace it.

## Endpoints (under `/api/v1/analyzer`, all need `X-Internal-Key` from the gateway)

| Method | Path | Auth | Purpose | Success | Errors |
|--------|------|------|---------|---------|--------|
| POST | `/analyses` | optional | multipart `file` (PDF ≤ 10 MB) + optional `policy_type` (`auto`/`health`/`motor`) + optional `keep_original=true` (logged in: also store the PDF) | 200 report (guest) / **201** saved (logged in) | 413 `PAYLOAD_TOO_LARGE`; 422 `NOT_A_PDF`, `PDF_ENCRYPTED`, `PDF_NO_TEXT`, `PDF_UNREADABLE`, `PDF_TOO_MANY_PAGES`, `PDF_TOO_LARGE`, `UNSUPPORTED_DOCUMENT`; 503 `ANALYZER_BUSY` |
| GET | `/analyses` | required | My saved reports (paginated) | 200 | 401 |
| GET | `/analyses/{id}` | required (owner) | One saved report | 200 | 404 `ANALYSIS_NOT_FOUND` |
| GET | `/analyses/{id}/original` | required (owner) | Download the kept PDF | 200 `application/pdf` | 404 `ORIGINAL_NOT_KEPT`; 503 `STORAGE_UNAVAILABLE` |
| DELETE | `/analyses/{id}` | required (owner) | Delete a report **and its kept PDF** | 204 | 404; 503 `STORAGE_UNAVAILABLE` (report kept, retry) |
| GET | `/rules` | public | The 28 clauses the analyser looks for | 200 (cacheable) | — |

Report shape: `summary` (headline, counts per severity, top concerns), `findings[]`
(title, severity, value, explanation, advice, confidence, evidence with page + quote),
`not_found[]` (key clauses this type of policy should state but we couldn't find),
`disclaimer`, `ruleset_version`, `processing_ms`, `original_kept`.

## Safety and privacy

- The uploaded PDF is stored **only** when a logged-in user ticks *keep a copy* (`keep_original=true`),
  in blob storage (container `policy-uploads`, file `analyses/<report id>.pdf`), never in the database.
  Guests' PDFs are never stored. Deleting the report deletes the PDF first (ADR 0019).
- Storage is optional: `AZURE_STORAGE_CONNECTION_STRING` = `UseDevelopmentStorage=true` (Azurite,
  default), an Azure storage account's connection string, or empty (off). If storage is off or
  down, the report is still saved with `original_kept: false`.
- Otherwise saved reports keep only findings, short quotes and a SHA-256 fingerprint.
- Magic-byte check (`%PDF-`), 10 MB cap (read limit + 1 bytes), page cap (60), text cap,
  password-protected and scanned (no text) PDFs are rejected with clear messages.
- At most `MAX_CONCURRENT_ANALYSES` (4) run at once. Extra requests wait up to 5 s, then get 503 + `Retry-After`.
- Reports use random UUIDs in URLs, and only the owner can read or delete them (others get 404).

## Accuracy

`python -m app.samples.evaluate` scores the engine against the answer keys of the 10 sample
policies. Current result: **precision 1.000, recall 1.000, value accuracy 1.000 (85 clauses)**.
This is optimistic, because samples and rules were written together. A separate set of 15
different phrasings first scored **7/15**. After the rule improvements it is 15/15 and is kept
as a regression test (`tests/unit/test_phrasings.py`).

## Sample PDFs

```powershell
.\.venv\Scripts\python.exe -m app.samples.build      # -> data/sample-policies/*.pdf + *.expected.json
.\.venv\Scripts\python.exe -m app.samples.evaluate   # precision / recall table
.\.venv\Scripts\python.exe -m app.seed               # builds samples + 2 saved reports for demo user 1
```

All 10 samples are fictional wordings. `health_06_minimal` and `motor_04_minimal` are
deliberately sparse, to show the "not found, ask your insurer" list.

## Run and test (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8003 --reload
.\.venv\Scripts\python.exe -m pytest -q --cov=app
```
