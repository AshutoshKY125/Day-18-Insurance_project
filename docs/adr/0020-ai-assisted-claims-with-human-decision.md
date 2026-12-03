# 0020 — Claims: AI-assisted assessment, human decision

- **Status:** Accepted (implemented)
- **Date:** 2026-12-03

## Context
Customers need to claim on the health and motor policies they bought. The owner wants the
proofs uploaded as PDFs, the details real insurers ask for, a decision proposed by the Azure AI
Foundry gpt-4.1 deployment (prediction, confidence, reasoning with document citations, doubts
and risks), and a simple dashboard where a human validator approves or rejects.

Claims touch money and people's health data, so the design must stop a confident but wrong
model from deciding, make every AI statement checkable, and keep working when the model or
storage is down.

## Decision
1. **A new service, `claims-service`** (FastAPI, port 8010, own database `claims`). It owns
   the claim lifecycle; it reads policy facts from order-service through a new internal
   endpoint (`GET /api/v1/internal/policies/{order_id}`) and the policy wording from
   catalogue-service's brochure. It never reads their databases.
2. **The form is data** (`domain/catalog.py`): claim types, fields and required documents are
   served at `GET /claims/requirements`; the React form is drawn from it and the server
   validates against it.
3. **Documents one by one** (`POST /claims/{id}/documents`) to a draft, so each upload stays
   under the gateway's 12 MB body limit and a failed upload does not lose the others. Text is
   extracted with pypdf and stored per page; the file goes to blob storage (ADR 0019,
   container `claim-documents`).
4. **Deterministic rules first** (`domain/rules.py`): dates, amounts, cover, paperwork and
   waiting periods are computed in code and given to the model as facts.
5. **One model call, strict JSON schema, temperature 0.** The model must cite every reason,
   doubt and risk with a verbatim quote from a labelled source (document page, policy wording
   line, form field, rule).
6. **Verify, then adjust** in code: each quote is searched for in its source; confidence is
   scaled by the verified share and capped when approval contradicts a failed rule; every
   adjustment is recorded in `notes` and shown to the officer.
7. **The human decides.** The claim always ends in `awaiting_review`; only `POST
   /claims/admin/claims/{id}/decision` (admin role, gateway + service check) approves or
   rejects. The decision needs a note, is final (state machine + optimistic locking) and is
   e-mailed. History records whether the officer followed the AI.
8. **The AI is an internal working paper**: customers see status and the officer's note only.
9. **Degrade, never block**: no model configured or a failed call → a rules-only assessment
   and `ai_status` = `not_configured` / `failed`; the officer can re-run the AI. Assessments
   run as background tasks; claims left in `submitted` by a restart are re-run at start-up.

## Alternatives considered
- **Let the AI auto-approve high-confidence claims:** faster, but an unverifiable model decision
  on money and health data; regulators expect a human in the loop. Rejected for now; the
  agree/override statistics are the evidence needed before ever considering it.
- **Several model calls (one per document, then a judge):** better for very long files, but
  several times the cost and latency for typical 3-6 page claims. One call with a capped
  evidence pack is enough here.
- **Rules only:** cheap and predictable, but cannot read the story against the documents
  (H4: "accident" vs "known diabetic for 6 years"; M2: RC of another vehicle).
- **Free-text model output parsed with regexes:** fragile; strict JSON schema removes parsing
  guesswork.
- **Claims inside order-service:** it already owns policies, but claims are a separate business
  process with different load (CPU, model calls) and access rules; a separate service keeps
  order-service focused on money flow.

## Consequences
- New service, new database and role (`CLAIMS_DB_PASSWORD`), new gateway routes
  (`/api/v1/claims` user, `/api/v1/claims/admin` admin), three new e-mail templates.
- New runtime dependency in claims-service: `openai` (already used by policy-search-service);
  `reportlab` is a dev dependency for the fake documents.
- Each submitted claim costs one gpt-4.1 call (roughly 5-15k input tokens for the sample
  claims).
- Scanned PDFs are refused (no OCR yet); background tasks are in-process (a queue is the
  production upgrade).
