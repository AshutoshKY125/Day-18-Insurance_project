# claims-service (FastAPI, port 8010)

Health and motor claims: the customer's story and details, proof PDFs, an AI assessment
(Azure AI Foundry gpt-4.1) with verified citations, and the claims officer's final decision.
Feature overview with diagrams and screenshots: `docs/claims/README.md`. Decision: ADR 0020.

## Endpoints (under `/api/v1`, all need `X-Internal-Key` from the gateway)

| Method | Path | Auth | Purpose | Errors |
|--------|------|------|---------|--------|
| GET | `/claims/requirements` | user | Claim types, fields, required/optional documents | — |
| POST | `/claims` | user | Create a draft on one of my issued policies | 404 `POLICY_NOT_FOUND`; 422 `INVALID_CLAIM_DETAILS`, `POLICY_NOT_ACTIVE`, `CLAIM_TYPE_NOT_ALLOWED`, `INCIDENT_IN_FUTURE`, `UNKNOWN_CLAIM_TYPE`; 503 `ORDERS_UNAVAILABLE` |
| GET | `/claims` · `/claims/{id}` | owner | My claims (paginated) · one claim | 404 `CLAIM_NOT_FOUND` |
| DELETE | `/claims/{id}` | owner | Delete a draft and its files | 409 `CLAIM_SUBMITTED` |
| POST | `/claims/{id}/documents` | owner | Multipart `file` (PDF ≤ 10 MB) + `doc_type` | 413; 422 `NOT_A_PDF`, `PDF_ENCRYPTED`, `PDF_NO_TEXT`, `PDF_UNREADABLE`, `PDF_TOO_MANY_PAGES`, `UNKNOWN_DOCUMENT_TYPE`, `TOO_MANY_DOCUMENTS`; 409 `CLAIM_SUBMITTED`; 503 `STORAGE_UNAVAILABLE` |
| GET / DELETE | `/claims/{id}/documents/{doc}` | owner | Download / remove (draft) | 404 `DOCUMENT_NOT_FOUND`; 503 |
| POST | `/claims/{id}/submit` | owner | `{"declaration": true}` → **202**; assessment runs in the background | 422 `DOCUMENTS_MISSING`; 409 `INVALID_CLAIM_STATE` |
| GET | `/claims/admin/stats` | admin | Queue, AI split, agreed/overrode, approved total | 403 `ADMIN_ONLY` |
| GET | `/claims/admin/claims` | admin | Submitted claims (`?status=&recommendation=&q=&page=`) | 403 |
| GET | `/claims/admin/claims/{id}` | admin | Dashboard: assessment, rule checks, policy, documents | 404 |
| GET | `/claims/admin/claims/{id}/documents/{doc}` | admin | Open a proof | 404; 503 |
| GET | `/claims/admin/claims/{id}/contact` | admin | Reveal claimant contact (`X-Access-Reason` ≥ 10 chars; 400 `ACCESS_REASON_REQUIRED`) | 400, 404 |
| POST | `/claims/admin/claims/{id}/decision` | admin | `{decision: approve|reject, note (≥10), approved_amount_paise?}` | 409 `INVALID_CLAIM_STATE`, `CONCURRENT_UPDATE`; 422 `AMOUNT_TOO_HIGH` |
| POST | `/claims/admin/claims/{id}/reassess` | admin | Run the AI again → 202 | 409 |

## Data

| Table | Holds |
|-------|-------|
| `claims` | owner, policy snapshot (JSON, as checked), type, incident date, amount (paise), story, details (JSON), status, `version` (optimistic lock), `rule_checks`, `assessment` (JSON), `recommendation`, `confidence`, `ai_status`, decision note / amount / officer / time |
| `claim_documents` | type, file name, size, SHA-256 (duplicate detection), page count, blob name, extracted text per page |
| `claim_events` | status history with notes |

Files: blob storage container `claim-documents`, names `claims/<claim id>/<document id>.pdf`.

## Code map

| Path | What |
|------|------|
| `app/domain/catalog.py` | Claim types, fields, document types (the form spec) |
| `app/domain/rules.py` | Deterministic checks (pass / warn / fail) |
| `app/domain/state.py` | Claim state machine |
| `app/services/claims.py` | Customer use cases (create, documents, submit, reads) |
| `app/services/assessment.py` | Evidence pack, prompt, JSON schema, citation verification, guardrails, rules-only fallback |
| `app/services/runner.py` | Background assessment + start-up recovery |
| `app/services/admin.py` | Queue, stats, decision, reassess |
| `app/adapters/foundry.py` | gpt-4.1 via the OpenAI-compatible Foundry API (strict JSON schema) |
| `app/clients/services.py` | order-service (policy facts) and catalogue-service (policy wording) |
| `app/samples/` | Fake proof PDFs and seven scenarios; `python -m app.samples.submit` |

## Run and test (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8010 --reload
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m app.samples.submit --only H1   # needs the whole system running
```

Tests use an in-memory database, an in-memory blob store, fake order/catalogue clients and a
fake model, so nothing external is called.

Guardrails (ADR 0022): contact data masked in admin views; officers cannot decide their own case (403 `SELF_DECISION_FORBIDDEN`); text sent to the model is screened, redacted and fenced (`insurewise_common.ai_guardrails`).
