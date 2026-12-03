# Phase 16 — Claims: an AI assessor and a human decision

**You will learn:** how an insurance claim works in India; designing a form as data; a draft →
submit workflow with one-by-one uploads; deterministic rules versus model judgement; structured
outputs (JSON schema) from an LLM; grounding and **citation verification**; confidence
guardrails; human-in-the-loop design; background tasks and their recovery; building realistic
fake documents for testing an AI feature; a validator dashboard that makes evidence easy to check.

**Prerequisites:** [Chapter 06](06-orders-payments-notifications.md) (state machine, optimistic
locking, notifications), [Chapter 07](07-frontend.md) (API client, pages), [Chapter 15](15-blob-storage.md)
(blob storage), the smart-search design (`docs/smart-search/architecture.md`: Foundry adapter,
evidence lines).

**Files covered:** everything in `services/claims-service/`, `services/order-service/app/api/v1/internal.py`
(+ `policy_snapshot` in `app/services/orders.py`, `PolicySnapshot` schema), the gateway's two
claims routes, notification templates `claim_received|approved|rejected`, frontend
`api/claims.js`, `api/admin.js` (claims part), `components/ClaimDetailField.jsx`,
`ConfidenceMeter.jsx`, `CitationList.jsx`, `AssessmentPoints.jsx`, pages `ClaimsPage`,
`NewClaimPage`, `ClaimPage`, `AdminClaimsPage`, `AdminClaimPage`, `scripts/seed-claims.ps1`,
compose/Postgres wiring, `docs/claims/README.md`, ADR 0020.

---

## Primer: how a claim works

A **claim** is the policyholder asking the insurer to pay for a covered loss.

* **Health, reimbursement:** you pay the hospital, then send the **discharge summary**
  (diagnosis, dates, treatment), the **final itemised bill** and **payment receipts**, usually
  within **30 days of discharge**. (*Cashless* is the other route: the network hospital asks
  the insurer directly; we do not model it.)
* **Waiting periods:** most policies exclude illness in the first **30 days** (accidents are
  covered from day one), specific diseases for 1-2 years, and **pre-existing diseases (PED)**
  for up to 3-4 years. Hiding a PED (**non-disclosure**) is a classic reason for rejection.
* **Non-payable items:** admission kits, attendant food and the like are deducted.
* **Motor own damage:** repair estimate, **driving licence** (the driver must be licensed) and
  **registration certificate (RC)**, intimation within days. **Theft:** an **FIR** promptly and
  all keys handed over; leaving the key in the vehicle is negligence.
* A **third-party-only** motor policy never pays for your own vehicle.

These rules are what `domain/rules.py` checks and what the model is told to look for.

## The big picture

![Claims architecture](../claims/images/architecture.png)

```mermaid
sequenceDiagram
    participant C as Customer (React)
    participant G as Gateway
    participant S as claims-service
    participant O as order-service
    participant B as Blob storage
    participant M as gpt-4.1 (Foundry)
    participant A as Officer (React)
    C->>G: POST /claims (form)
    G->>S: + X-User-Id, X-Internal-Key
    S->>O: GET /internal/policies/{order}
    C->>S: POST /claims/{id}/documents (x n)
    S->>B: put claims/{claim}/{doc}.pdf
    C->>S: POST /claims/{id}/submit (202)
    Note over S: background task
    S->>S: rule checks + evidence pack
    S->>M: one call, strict JSON schema
    M-->>S: recommendation + cited points
    S->>S: verify quotes, adjust confidence
    A->>S: GET /claims/admin/claims/{id}
    A->>S: POST .../decision (approve | reject)
    S-->>C: e-mail via notification-service
```

## The form is data (`domain/catalog.py`)

`CLAIM_TYPES` maps each `ClaimType` to a `ClaimTypeSpec`: label, which policy categories it
applies to, a tuple of `FieldSpec` (key, label, kind `text|textarea|date|select`, required,
options, max length) and the required/optional document keys. `GET /claims/requirements` turns
these into JSON; `NewClaimPage` draws inputs with `ClaimDetailField`; `services/claims.py
::_validate_details` checks the same specs on the server (unknown keys dropped, required ones
present, options valid, dates not in the future, discharge not before admission).

**Why:** one source of truth. Adding a field is a one-line change in Python and the form, the
validation and the AI's evidence pack (which uses the labels) all follow. **Alternative:** a
React form per claim type, which is more flexible but always drifts from the server's rules.

## Intake: draft, documents one by one, submit

* `create` checks the policy through order-service's new **internal** endpoint (never its
  database, CLAUDE.md rule 5): the owner must match (otherwise 404, never revealing someone
  else's policy), status `issued`, and the claim type must fit the category. The returned facts
  are **snapshotted** in `claims.policy`: the claim is judged against the policy as it was.
* `add_document` reads the PDF with pypdf (magic bytes, password, page cap, "no text" → 422),
  stores the **text of each page** in the database and the **file** in blob storage under
  `claims/<claim>/<doc>.pdf` (names from our UUIDs, never the user's file name).
* `submit` needs every required document (else 422 `DOCUMENTS_MISSING`) and the declaration
  (`Literal[True]` in `ClaimSubmit`: Pydantic refuses anything else). It moves the claim with
  the state machine, e-mails *claim received* and schedules the assessment.

**Why one-by-one uploads?** The gateway caps a request at 12 MB; five scans in one multipart
request would exceed it, and one bad file would fail them all. A draft also lets the customer
come back later.

## Rules first (`domain/rules.py`)

`run_checks` returns `RuleCheck(id, label, status, detail)` items: `pass`, `warn` (worth a
look) or `fail` (a policy rule is broken). They are computed **before** the model and given to
it as facts. Dates, sums and "is this vehicle the insured one" are things code does perfectly
and language models do unreliably. A `fail` does not reject anything by itself; it is evidence
for the officer and for the guardrail below.

## The AI assessment (`services/assessment.py`)

### Primer: structured outputs

`response_format={"type": "json_schema", "json_schema": {"strict": true, "schema": ...}}` makes
the model's answer **conform to a JSON schema**: every field present, enums respected,
`additionalProperties: false`. In strict mode optional values are written as
`"type": ["string", "null"]` and listed as required. The result parses with `json.loads` and
validates with Pydantic, so no regex guessing. `temperature=0` makes the same claim produce
(almost) the same answer.

### The evidence pack

`build_evidence` writes one plain-text message with headed sections: `# CLAIM FORM`,
`# POLICY`, `# POLICY WORDING` (`[13] Waiting periods: Pre-existing diseases ... after 4
years`), `# SYSTEM RULE CHECKS`, `# PROOF DOCUMENTS` with `## D1: Discharge summary - file ...`
and `### D1 page 1`. Labels are short and stable so the model can cite them; per-document and
total caps keep a claim inside the token budget.

### Primer: grounding and citation verification

A model can produce a fluent sentence that no document supports (a "hallucination"). The
defence here is to demand **citations** (source + exact quote) and to **check them in code**:

* `_norm` lower-cases, collapses whitespace, removes straight and curly quote marks and maps
  the rupee sign to "rs.", so harmless formatting differences do not fail a match.
* `_found` accepts a quote that appears inside the source, or (for short values such as "no")
  only one that equals the **whole** value: a two-letter quote must not be "found" inside any
  long text by chance. (This rule came from the live test: the first version refused a correct
  "no" quoted from the form.)
* `verify_citation` checks the cited place first; if the quote is elsewhere in the same source
  it **corrects** the page/line; if nowhere, it marks `verified: false`.

### Guardrails (`finalise`)

1. Confidence × (0.6 + 0.4 × verified share): unsupported claims cost confidence.
2. No citations at all → cap 40%.
3. "Approve" while a rule **failed** → cap 40% and add a high-severity doubt naming the failed
   checks.
4. Payout ≤ claimed amount and ≤ cover limit.
5. Every adjustment → `notes`, displayed in the yellow box on the dashboard.

The model still makes its recommendation; the code makes sure the officer can see how much of
it is checked fact.

### Fallback

`rules_only` builds an assessment from the checks alone (reject if any failed, confidence 35,
no document reading). It is stored when the model is not configured (`ai_status =
not_configured`) or any exception happens in the call (`failed`, with the error text), so a
claim never gets stuck. The officer's **Run the AI assessment again** uses the `reassess`
transition.

## Background work (`services/runner.py`)

### Primer: FastAPI background tasks

`BackgroundTasks.add_task(fn, arg)` runs `fn` **after** the response is sent, in the same
process (sync functions run in a thread pool). The customer gets 202 instantly; the runner opens
its **own** database session (the request's session is closed by then). **Trade-off:** if the
process dies mid-task the work is lost, so `recover_stuck` re-runs claims that stayed
`submitted` for more than 10 minutes at start-up. A message queue (Redis Streams, Celery) is the
production answer (CLAUDE.md §4 rule 7).

## The officer's side (`services/admin.py` + pages)

* `list_claims` excludes drafts (they are the customer's business) and filters by status,
  AI recommendation and text. `stats` counts how often decisions **agreed** with the AI: the
  number you would watch before ever trusting it more.
* `decide` uses the state machine (`awaiting_review` only, so a second decision is 409) and the
  `version` column (two officers clicking at once → one gets 409 `CONCURRENT_UPDATE`). It
  records the note, the amount (default = claimed, never above), the officer and whether the
  decision followed the AI, then e-mails the customer.
* `AdminClaimPage` is laid out for checking, not admiring: verdict and confidence first, the
  system's adjustments in a warning box, every point with its quotes coloured by verification,
  **Open document** next to document quotes, the rule table, and a sticky decision panel. Colour
  is never the only signal (✓/⚠ and words); the confidence bar is a `role="meter"` with
  `aria-valuetext`.
* Customers' `ClaimOut` has no assessment fields at all, rather than hiding them in the UI: data
  you never send cannot leak.

## Fake data for an AI feature (`app/samples/`)

Testing a model needs inputs whose **right answer is known**. Each scenario (`scenarios.py`) is
built around a real issued demo policy (`submit.py` reads the policy's facts), so names, dates
and vehicle numbers line up, and each doubtful case hides exactly one planted problem (illness
inside the waiting period, inflated amount, hidden diabetes, another car's RC, key in the
ignition). `documents.py` renders text PDFs with reportlab, each marked as a sample. The live run
gave 7/7 recommendations matching `expected`; that table is in `docs/claims/README.md`.

## Alternatives that were considered

| Option | Why not (for now) |
|--------|-------------------|
| AI auto-approves confident claims | unverifiable decisions on money and health data; needs months of agree/override evidence first |
| Several model calls per claim | better for very long files; several times the cost and latency for 3-6 page claims |
| Rules only | cannot compare the story with the documents (H4, M2) |
| Free-text model output | fragile parsing; strict JSON schema removes it |
| Claims inside order-service | different load and access rules; keeps the money flow lean |

## Run and check it yourself

```powershell
.\scripts\run-all.ps1
.\scripts\seed-claims.ps1
cd services\claims-service; .\.venv\Scripts\python.exe -m pytest -q; cd ..\..
cd frontend; npx vitest run src/pages/AdminClaimPage.test.jsx; cd ..
.\scripts\smoke-test.ps1
```

Then follow `docs/getting-started.md` section 6.15.
