# Claims: AI-assisted assessment with a human decision

A customer claims on a health or motor policy they bought on InsureWise. They tell the story,
fill in the details insurers really ask for, and upload their proofs as PDFs. **claims-service**
checks the claim against the policy, and **gpt-4.1** (Azure AI Foundry) reads every document and
proposes **approve or reject** with a **confidence**, its **reasons**, **points of doubt** and
**risks**, each backed by a quote from a document, the policy wording or the form. A **claims
officer** reviews it all on one dashboard and clicks **APPROVE** or **REJECT**. The AI never
decides on its own.

![Claims architecture](images/architecture.png)

*Source: `images/architecture.html`. Re-render (PowerShell, from the repo root):*

```powershell
& "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe" --headless --disable-gpu --hide-scrollbars --force-device-scale-factor=1.5 --window-size=1600,760 --screenshot="$PWD\docs\claims\images\architecture.png" "$PWD\docs\claims\images\architecture.html"
```

---

## 1. What the customer does

| Step | Screen | What happens |
|------|--------|--------------|
| 1 | **My claims → Make a claim** (`/claims/new`) | Choose one of your issued policies. The claim types offered depend on the policy: *Hospitalisation (reimbursement)* for health, *Accident damage* and *Theft* for car and bike. |
| 2 | Same page, "What happened" | Date of the incident, amount claimed, the story in your own words (at least 50 characters), then the fields for that claim type (see section 3). **Save and add documents** creates a *draft*. |
| 3 | **Claim page** (`/claims/:id`) | A checklist shows the required documents. Attach each proof as a PDF with its type, one by one; open or remove them while it is a draft. |
| 4 | Same page, "Submit" | Tick the declaration ("true and complete") and **Submit claim**. You get a *claim received* e-mail; the status becomes *Submitted: being checked*, then *With a claims officer*. |
| 5 | Same page | When the officer decides: *Approved* (with the amount and note) or *Rejected* (with the reason and how to appeal), plus an e-mail. |

The customer never sees the AI's recommendation. It is a working paper for the officer.

| New claim form | Claim with documents |
|---|---|
| ![New claim form](images/01-new-claim-form.jpg) | ![Customer claim page](images/02-customer-claim.jpg) |

## 2. What the claims officer does

**Admin → Claims** (`/admin/claims`) is the queue: how many claims wait, what the AI recommends,
the average confidence, and how often officers agreed with or overrode the AI. Each row shows
the AI verdict and confidence and the number of failed system checks.

![Validator queue](images/03-validator-queue.jpg)

**The validator dashboard** (`/admin/claims/:id`) puts everything on one page:

* **AI recommendation**: ✓ APPROVE / ✗ REJECT, a confidence meter (the number is always written
  too), the summary, "x of y quotes found in their sources", the suggested payout, and a yellow
  box listing every adjustment the system made to the AI's answer.
* **Why approve / reject**, **Points of doubt** and **Risks** (with High / Medium / Low): each
  point lists its evidence. Green = the quote was found in the cited source; yellow = *not
  found in source: check manually*. Document quotes have an **Open document** button.
* **System checks**: the deterministic rules with Pass / Check / Fail.
* **What the customer told us**, the **documents** (D1, D2… as the AI saw them), the **policy**
  and the **history**.
* **Your decision** (stays visible while scrolling): the amount (pre-filled with the AI's
  suggested payout), a note to the customer (required), **APPROVE** / **REJECT**, each with an
  "are you sure?" step. The decision is final and e-mailed. **Run the AI assessment again**
  re-runs the model (for example after an outage).

| Top of the dashboard | Evidence with verified / unverified quotes |
|---|---|
| ![Validator dashboard](images/04-validator-dashboard-top.jpg) | ![Evidence](images/05-validator-evidence.jpg) |

| Officer's decision recorded | What the customer sees |
|---|---|
| ![Decision recorded](images/06-decision-recorded.jpg) | ![Customer decision](images/07-customer-decision.jpg) |

## 3. The claim form (what real insurers ask)

The form is not hard-coded in React: `GET /api/v1/claims/requirements` returns the claim types,
their fields and documents from `services/claims-service/app/domain/catalog.py`, and the server
validates submissions against the same specs.

| Claim type | Fields | Required documents | Optional documents |
|------------|--------|--------------------|--------------------|
| **Hospitalisation (reimbursement)** (health) | patient name and relationship, hospital and city, network hospital?, admission and discharge dates, diagnosis, cause (illness / accident / maternity), treatment (medical / surgery / day care), pre-existing condition?, doctor, claimed from another insurer? | discharge summary, final hospital bill, payment receipts | investigation reports, prescription, pharmacy bills, ID proof, other |
| **Accident damage** (car, bike) | place, time, vehicle number, driver, valid licence?, third party involved?, police informed?, FIR number, garage and city, damage | repair estimate / invoice, driving licence, registration certificate | damage photos (PDF), FIR, surveyor report, ID proof, other |
| **Theft** (car, bike) | place, vehicle number, last seen, FIR number and date, all keys available? | FIR, registration certificate | police final report, driving licence, ID proof, other |

Common to all: policy, incident date (not in the future), claimed amount (rupees → paise with
string maths), the story (50 to 4000 characters) and the declaration.

## 4. How the assessment works

The assessment runs **after** the submit response (a FastAPI background task) because a model
call takes 10 to 60 seconds. One claim = one model call.

1. **Rule checks** (`app/domain/rules.py`, plain Python): policy active; incident inside the
   cover period; claim type allowed for the policy; amount within sum insured / IDV; required
   documents present; documents reused from another claim (SHA-256); health: 30-day initial
   waiting period (accidents exempt), pre-existing condition declared, 24-hour stay (day care
   exempt), submitted within 30 days of discharge, incident = admission date, individual policy
   covers only the policyholder, other insurance; motor: own-damage cover (not third-party-only),
   vehicle number matches the policy, licence valid, reported within 7 days, police informed
   when a third party is involved; theft: FIR within 24 hours, all keys available.
2. **Evidence pack** (`app/services/assessment.py::build_evidence`): one text message with the
   claim form, the policy facts (from order-service), the **policy wording** (numbered brochure
   lines from catalogue-service), the rule results, and every document's text page by page,
   labelled `D1`, `D2`… (capped at 12,000 characters per document and 60,000 in total).
3. **gpt-4.1** answers in a **strict JSON schema** (`response_format: json_schema`,
   temperature 0): recommendation, confidence 0-100, summary, reasons, doubts and risks
   (with severity), missing information and a suggested payout. The system prompt tells it
   to use only the given evidence, treat rule results as facts, look for date / amount / name /
   cause inconsistencies, exclusions, waiting periods, non-disclosure, late intimation and staged
   claims, and to cite every point with an exact quote.
4. **Verification** (`verify_citation`): every quote is searched for in its source after
   normalising case, spaces and quote marks. A right quote with a wrong page or line is
   corrected; a quote that is nowhere in the source stays visible but is marked unverified.
   Short values ("no") count only as an exact match of the whole form value.
5. **Guardrails** (`finalise`): confidence × (0.6 + 0.4 × share of verified quotes); no
   citations → capped at 40%; approving although a rule **failed** → capped at 40% and a
   high-severity doubt "Recommendation conflicts with failed policy checks" is added; the payout
   is capped at the claimed amount and the cover limit. Every change is written to `notes`.
6. **Fallback**: model not configured or the call fails → a **rules-only** assessment
   (recommends reject if any rule failed, confidence 35%) so the officer is never blocked;
   `ai_status` says `not_configured` or `failed`, and the officer can run the AI again.

```mermaid
stateDiagram-v2
    [*] --> draft: POST /claims
    draft --> submitted: POST /claims/{id}/submit
    submitted --> awaiting_review: assessment stored (AI or rules-only)
    awaiting_review --> submitted: POST .../reassess
    awaiting_review --> approved: POST .../decision approve
    awaiting_review --> rejected: POST .../decision reject
```

## 5. API (through the gateway, `/api/v1`)

| Method | Path | Who | Purpose |
|--------|------|-----|---------|
| GET | `/claims/requirements` | user | Claim types, fields, documents |
| POST | `/claims` | user | Create a draft (policy checked with order-service) |
| GET | `/claims` · `/claims/{id}` | owner | My claims · one claim (no AI details) |
| DELETE | `/claims/{id}` | owner | Delete a draft and its files |
| POST | `/claims/{id}/documents` | owner | Upload one PDF (`file`, `doc_type`) |
| GET / DELETE | `/claims/{id}/documents/{doc}` | owner | Download / remove (draft only) |
| POST | `/claims/{id}/submit` | owner | `{"declaration": true}` → 202, assessment starts |
| GET | `/claims/admin/stats` | admin | Queue and decision numbers |
| GET | `/claims/admin/claims` | admin | Queue (`?status=&recommendation=&q=&page=`) |
| GET | `/claims/admin/claims/{id}` | admin | Dashboard data (assessment, checks, policy) |
| GET | `/claims/admin/claims/{id}/documents/{doc}` | admin | Open a proof |
| POST | `/claims/admin/claims/{id}/decision` | admin | `{decision, note, approved_amount_paise?}` (final) |
| POST | `/claims/admin/claims/{id}/reassess` | admin | Run the AI again |

Service internals, error codes and tables: `services/claims-service/README.md`. Decision
record: `docs/adr/0020-ai-assisted-claims-with-human-decision.md`.

## 6. Fake data and how to try it

Seven scenarios (`services/claims-service/app/samples/scenarios.py`) are built around **real**
issued demo policies, so the names, dates and vehicle numbers in the PDFs match the policy, and
each doubtful claim is wrong in exactly one planted way. The PDFs (discharge summaries, itemised
bills, receipts, X-ray report, repair estimates, licence, RC, FIR, photo log) are rendered with
reportlab and marked as samples.

```powershell
.\scripts\run-all.ps1
.\scripts\seed-claims.ps1                  # creates and submits all seven through the gateway
.\scripts\seed-claims.ps1 -FilesOnly       # only writes the PDFs to data\sample-claims\<key>\
```

Each `data\sample-claims\<key>\` folder holds the PDFs and a `claim.json` with the form answers,
so you can make the same claim by hand in the browser. `manifest.json` lists the claims created
(and which demo customer owns each one).

**Results of the live run (gpt-4.1, 3 Dec 2026):**

| Key | Scenario | Planted problem | Expected | AI said | Quotes verified |
|-----|----------|-----------------|----------|---------|-----------------|
| H1 | Wrist fracture after a scooter skid | none | approve | **approve 98%**, payout ₹74,250 (deducted ₹1,200 non-medical) | 14/14 |
| H2 | Dengue | illness in the first 30 days | reject | **reject 98%** (waiting period) | 4/4 |
| H3 | Ankle fracture | claimed ₹96,000, bills ₹24,300 | reduce or reject | **reject 98%** (amount unsupported) | 7/7 |
| H4 | "Slipped in the bathroom" | discharge summary: diabetic foot ulcer, diabetic for 6 years | reject | **reject 98%** (non-disclosure, PED) | 8/8 after re-run* |
| M1 | Car rear-ended at a signal | none | approve | **approve 85%**, payout ₹28,495 (₹1,000 deductible) | 6/9 |
| M2 | Divider hit | RC and estimate are for another car | reject | **reject 91%** (vehicle mismatch) | 8/9 |
| M3 | Car stolen | key left in the ignition (FIR) | reject | **reject 95%** (negligence) | 4/4 |

\* The first run showed 5/7: a correct one-word quote ("no") was not accepted by the verifier.
That was fixed (whole-value match for short quotes) and **Run the AI assessment again** gave 8/8.

7 of 7 recommendations matched the expected outcome. The officer then rejected H4 and approved
H1 (₹74,250) on the dashboard; both customers received the decision e-mail.

## 7. Configuration

| Setting (repo-root `.env`) | Used for |
|----------------------------|----------|
| `AZURE_FOUNDRY_ENDPOINT`, `AZURE_FOUNDRY_API_KEY`, `AZURE_FOUNDRY_MODEL` | The assessor model (same as smart search). Empty = rules-only assessments. |
| `AZURE_STORAGE_CONNECTION_STRING` | Proof documents (`claim-documents` container). Required to upload. |
| `CLAIMS_DB_PASSWORD` | Docker only (Postgres role `claims`). |

## 8. Limits and next steps

* Text PDFs only: scanned images need OCR (Azure AI Document Intelligence would fit here).
* One model call per claim; very long documents are truncated (noted in the evidence pack).
* Background tasks run in the web process: a job queue (Redis Streams) is the production step.
* Approval does not move money (no payout integration); cashless (hospital-initiated) claims and
  term-life death claims are not modelled.
* The model's recommendation is advice. The confidence is the model's estimate adjusted by the
  checks, not a calibrated probability. Officers' agree/override numbers are the way to measure it.
