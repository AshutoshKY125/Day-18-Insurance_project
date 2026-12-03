# kyc-service (FastAPI, port 8011)

e-KYC onboarding: personal details, an ID photo and a live selfie with a random gesture,
checked by gpt-4.1 Vision (Azure AI Foundry) and decided by deterministic rules, with a manual
review queue and an append-only audit log. Feature overview with diagram and screenshots:
`docs/kyc/README.md`. Decision: ADR 0021.

## Endpoints (under `/api/v1`, all need `X-Internal-Key` from the gateway)

| Method | Path | Auth | Purpose | Errors |
|--------|------|------|---------|--------|
| GET | `/kyc/requirements` | user | ID types and limits | — |
| GET | `/kyc/me` | user | Latest application | 404 `KYC_NOT_STARTED` |
| POST | `/kyc/applications` | user | Details + consent → draft | 409 `KYC_EXISTS`; 422 `INVALID_ID_NUMBER` + field errors |
| GET / DELETE | `/kyc/applications/{id}` | owner | Read · delete draft (+ images) | 404 `KYC_NOT_FOUND`; 409 `KYC_SUBMITTED`; 503 `STORAGE_UNAVAILABLE` |
| POST | `/kyc/applications/{id}/id-document` | owner | Image `file` + `side` (front/back) | 413; 422 `UNSUPPORTED_IMAGE`, `BAD_IMAGE`, `IMAGE_TOO_SMALL`; 409; 503 |
| POST | `/kyc/applications/{id}/challenge` | owner | New random gesture (5 min) | 409 |
| POST | `/kyc/applications/{id}/selfie` | owner | Image `file` + `challenge_code` | 422 `CHALLENGE_INVALID`, `CHALLENGE_EXPIRED` + image errors |
| POST | `/kyc/applications/{id}/submit` | owner | → **202**, verification in the background | 422 `KYC_INCOMPLETE`; 409 `INVALID_KYC_STATE` |
| GET | `/kyc/admin/stats` | admin | Manual reviews, automatic outcomes, average risk | 403 `ADMIN_ONLY` |
| GET | `/kyc/admin/applications` | admin | Queue (`?status=&q=&page=`) | 403 |
| GET | `/kyc/admin/applications/{id}` | admin | Checks, model output, audit log | 404 |
| GET | `/kyc/admin/applications/{id}/images/{kind}` | admin | `id_front`, `id_back`, `selfie` (JPEG, no-store) | 404 `IMAGE_NOT_FOUND`; 503 |
| GET | `/kyc/admin/applications/{id}/contact` | admin | Reveal mobile and address (`X-Access-Reason`; audited as `pii_revealed`) | 400, 404 |
| POST | `/kyc/admin/applications/{id}/review` | admin | `{decision: verify|reject, note ≥ 10}` | 409 `INVALID_KYC_STATE`, `CONCURRENT_UPDATE` |
| POST | `/kyc/admin/applications/{id}/reverify` | admin | Run the model again → 202 | 409 |

Statuses: `draft → submitted → verified | manual_review | rejected`; `manual_review →
verified | rejected | submitted (reverify)`.

## Data

| Table | Holds |
|-------|-------|
| `kyc_applications` | details, ID type, **masked** ID number + HMAC, consent time, challenge, status, `version`, `ai_status`, `result` (model output + checks + image mode), risk score, customer reasons, decided by / at, review note |
| `kyc_files` | kind, blob name, size, dimensions, SHA-256, quality metrics |
| `kyc_audit_events` | append-only: actor, action, detail, time |

Images: blob container `kyc-documents` (or the KYC-only storage account), `kyc/<id>/<kind>.jpg`.

## Code map

| Path | What |
|------|------|
| `app/domain/catalog.py` | ID types and number formats, masking, gestures, statuses and transitions |
| `app/domain/decision.py` | Cross-validation checks and the verified / review / rejected decision |
| `app/services/images.py` | Pillow: validate, re-encode (drops EXIF), resize, quality metrics |
| `app/services/applications.py` | Wizard use cases, challenge, audit helper |
| `app/services/verification.py` | Prompt, JSON schema, SAS/inline images, model call, decision |
| `app/services/admin.py` · `runner.py` | Review queue and decision · background run + recovery |
| `app/adapters/foundry.py` | gpt-4.1 vision via the OpenAI-compatible Foundry API |
| `app/samples/` | Drawn ID cards and selfies, six scenarios, `python -m app.samples.submit` |

## Run and test (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8011 --reload
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

Tests use in-memory SQLite and blob storage and a fake vision model; nothing external is called.

Guardrails (ADR 0022): contact data masked in admin views; officers cannot decide their own case (403 `SELF_DECISION_FORBIDDEN`); text sent to the model is screened, redacted and fenced (`insurewise_common.ai_guardrails`).
