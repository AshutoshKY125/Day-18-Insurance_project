# Phase 04 — The policy analyzer: finding hidden clauses without AI

**You will learn:** treating uploads as untrusted input; reading text from PDFs and its
limits; Unicode look-alike characters; segmenting documents into sentences; extracting
numbers from legal language with regular expressions; building a rule engine where rules
are data; scoring and confidence; generating test documents with a known truth (answer
keys); **precision, recall and overfitting**; multipart file uploads; CPU-bound work in a
web server; backpressure with semaphores; privacy by design (never storing documents,
fingerprints, unguessable IDs, IDOR); per-route timeouts and method-specific rate limits;
being a well-behaved HTTP client (`Retry-After`).

**Prerequisites:** [Chapter 03](03-catalogue-and-vehicle-status.md). Reused primers:
regular expressions, Protocol, rate limiting, 503 vs 504, optional authentication.

**Files covered:**
- `services/policy-analyzer-service/app/engine/` (`text.py`, `values.py`, `rules.py`, `extractor.py`)
- `app/samples/` (`wording.py`, `build.py`, `evaluate.py`)
- `app/services/analysis.py`, `app/api/v1/analyzer.py`, `app/api/deps.py`, `app/models.py`,
  `app/schemas.py`, `app/seed.py`, all tests
- Gateway: `routing.py` (method-aware buckets), `config.py` (per-upstream timeout), `main.py`
- `scripts/smoke-test.ps1` (multipart uploads, `Retry-After`)
- `docs/adr/0010-synchronous-analysis-with-backpressure.md`

---

## The big picture

```mermaid
flowchart LR
    U[PDF upload] --> G{gateway<br/>optional auth<br/>upload bucket 10/min<br/>30 s timeout}
    G --> A[analyzer: read ≤ 10 MB<br/>concurrency gate]
    subgraph engine [app/engine - pure Python]
        T1[read_pdf_pages<br/>magic bytes, page/text caps,<br/>encrypted, no-text] --> T2[normalise + segment<br/>sentences with page & section]
        T2 --> D[detect_policy_type]
        D --> R[RuleBasedExtractor<br/>28 rules as data]
        R --> F[findings + evidence<br/>+ not-found list]
    end
    A --> T1
    F --> REP[report JSON]
    REP -->|guest| OUT[200 report]
    REP -->|logged in| DB[(analyses: findings only,<br/>never the PDF)] --> OUT2[201 report + id]
```

Feature A of the project: *"users upload their health or motor insurance PDF, and the
critical hidden clauses are extracted into a simple, scannable dashboard"*. We chose
(ADR 0004) **no AI API**: an offline, explainable rule engine. This chapter shows how to
build one **and how to measure honestly how good it is**.

> **Primer — Rule engine vs machine learning vs LLM**
> A **rule engine** applies hand-written patterns. It is fast, free, deterministic and
> explainable (every finding points to a sentence), but brittle with wording it wasn't
> written for. **Classic ML** (e.g. a classifier trained on labelled sentences) generalises
> better, but needs labelled data. An **LLM** handles wording variety best, but costs
> money per call, can invent ("hallucinate") clauses, and sends private documents to a
> third party. Many real products combine them: rules for precision and auditability,
> models for recall. The `ClauseExtractor` Protocol in `extractor.py` keeps that option open.

---

## Part A — Test documents with a known truth (`app/samples/`)

**The problem:** we have no real policy PDFs, and even with some, we wouldn't know the
"right answers" without reading each one by hand. **The solution:** *generate* realistic
documents where we planted the clauses ourselves, so we know exactly what an ideal
analyzer should find. This file of right answers is an **answer key** (also called
*ground truth* or *gold labels*).

### `wording.py`

- `ADVERSE[rule_id]`: one or more phrasings per clause, in Indian policy-wording style
  ("The Insured Person shall bear {pct}% of each and every admissible claim amount as
  co-payment..."). Several phrasings per clause test variety rather than one memorised sentence.
- `FAVOURABLE`: customer-friendly versions ("There is no co-payment applicable...").
- `DISTRACTORS`: a **trap** sentence ("informed at least 48 hours *before* admission") that
  mentions hours and informing but is *not* the claim deadline. A good engine must not take it.
- `BOILERPLATE`: realistic filler, deliberately free of trigger words, so that any extra
  finding is a genuine **false positive**.
- `CLAUSE_SECTION`: which section each clause lives in (waiting periods in §4, exclusions in §5...).

### `build.py`

```python
@dataclass(frozen=True)
class SampleSpec:
    name: str
    policy_type: str
    insurer: str
    product: str
    clauses: tuple[Clause, ...]
    distractor: bool = False
```
Ten samples are declared **as data**: a generous comprehensive plan, a budget plan full of
traps (20% co-pay, 1% room cap, cataract sub-limit), a senior plan (renewal stops at 80),
a family plan (maternity), a top-up (₹3 lakh deductible), a deliberately **sparse** policy,
and four motor policies.

```python
    rng = random.Random(spec.name)  # seeded by name: same PDF every time
    ...
        sentences = [*sections[number]]
        for _ in range(rng.randint(4, 7)):
            sentences.append(rng.choice(filler))
        rng.shuffle(sentences)
```
Each clause is **hidden in the middle of boilerplate**, the way real wordings bury
important conditions in long paragraphs.

```python
    doc = SimpleDocTemplate(buffer, pagesize=A4, ..., invariant=True)
```
> **Primer — reportlab and reproducible builds**
> reportlab builds PDFs from a "story" of *flowables* (`Paragraph`, `Spacer`, `Table`,
> `PageBreak`). Normally a PDF embeds its creation time and a random document ID, so two
> builds differ byte for byte. `invariant=True` removes both, so **the same input always
> gives identical bytes**. That gives every sample a stable SHA-256 fingerprint, which the
> seed relies on for idempotency ("already saved this exact file").

`_expected_entry` writes the answer key: for each planted clause its kind and number
(e.g. `{"kind": "months", "number": 48}`), whether the wording was favourable, and
which "expected" clauses were deliberately left out (for the "not found" list). Fonts:
the built-in Helvetica has no ₹ glyph, so samples use "Rs.", as many real wordings do, and
the engine normalises ₹ to "Rs." anyway.

---

## Part B — The engine (`app/engine/`)

### `text.py`, step 1: reading untrusted PDFs

> **Primer — Untrusted input and "magic bytes"**
> Anything a user uploads may be malformed or malicious. The **file name** and the
> browser's **Content-Type** are just labels the client chose, so `evil.exe` can be renamed
> `policy.pdf`. Real file formats start with a signature, the **magic bytes**: every
> PDF begins with `%PDF-`. Checking the bytes is a check of what the file *is*, not of
> what it *claims* to be.

Each limit in `read_pdf_pages` exists for a specific attack or failure:

| Check | Error code | Protects against |
|-------|-----------|------------------|
| `data.startswith(b"%PDF-")` | `NOT_A_PDF` | renamed non-PDF files |
| `reader.is_encrypted and not reader.decrypt("")` | `PDF_ENCRYPTED` | unreadable files (an *owner*-only password still opens) |
| `page_count > max_pages` | `PDF_TOO_MANY_PAGES` | 10,000-page files that take minutes |
| running `total > max_chars` | `PDF_TOO_LARGE` | **decompression bombs**: small files whose compressed streams expand to gigabytes |
| `except Exception` around parsing | `PDF_UNREADABLE` | the many exception types a parser raises on broken input |
| fewer than 200 characters of text | `PDF_NO_TEXT` | scanned images (they would need OCR) |

The broad `except Exception` is normally a smell. Here it is a deliberate boundary: any
failure while parsing **untrusted** input is the uploader's problem (422), never a server
crash (500). `ValidationFailedError` is re-raised first so our own messages survive.

> **Primer — How text gets into a PDF (and why extraction is hard)**
> A PDF page is drawing instructions: "put these glyphs at x,y". There is no concept of a
> paragraph or even a word, so extractors guess from positions. Columns, tables, headers
> and hyphenation all confuse them. A **scanned** PDF contains only a picture of text, and
> extracting from it needs **OCR** (optical character recognition, e.g. Tesseract), which
> we have not built.

### `text.py`, step 2: normalisation

```python
_REPLACEMENTS = {
    chr(0x00A0): " ",  # non-breaking space
    chr(0x2013): "-",  # en dash
    chr(0x201C): '"',  # left double quotation mark
    chr(0x20B9): "Rs. ",  # rupee sign
    ...
}
```
> **Primer — Unicode look-alikes**
> Different characters can look identical: a normal space vs a non-breaking space
> (U+00A0), `-` vs `–` (en dash, U+2013), `"` vs `“`. Documents produced by word processors
> use the fancy versions, and a regex written with `-` would silently miss `–`. Normalising
> everything to plain ASCII **before** matching keeps every rule simple.

**A real bug from this phase:** the table was first written with `"\u00a0"`-style escape
sequences, and the editing tool stored them as the *literal invisible characters*. The
code still worked, but nobody could see which character each line replaced. The linter
(ruff RUF001, "ambiguous character") caught it. Writing `chr(0x00A0)` with a comment is
unambiguous to every reader and every tool.

`_HYPHEN_BREAK` joins words broken across lines ("hospital-\nisation" → "hospitalisation").

### `text.py`, step 3: segmentation

```python
_SENTENCE_END = re.compile(r"(?<!\bRs\.)(?<!\bNo\.)(?<!i\.e\.)(?<=[.;:])\s+(?=[A-Z(\"])")
```
> **Primer — Lookarounds**
> `(?<=X)` "preceded by X", `(?<!X)` "NOT preceded by X", `(?=X)` "followed by X". They
> check context without consuming characters. Here a sentence ends after `.`, `;` or `:`
> followed by whitespace and a capital, **but not** right after "Rs.", "No." or "i.e.". Without
> those exceptions, "limited to Rs. Forty thousand" would be cut in two. Python requires
> lookbehinds to be fixed-width, which is why each abbreviation is its own lookbehind.

`segment()` walks lines, collects paragraphs, detects **headings** (`SECTION 4 - ...`,
`4.2 Waiting Periods`, all-caps lines) and tags every sentence with its **page** and
**section**. Two design points:
- the section is remembered **across pages**, because sections continue;
- heading lines are **kept as text** too, because a wrapped first line of a numbered clause
  ("4.1 Expenses related to the") looks exactly like a heading and would otherwise be cut off.

**Code-quality fix from this phase:** the first version used a `flush()` closure defined
*inside* the loop that read loop variables. Ruff's B023 warns that such closures capture
variables by reference, a classic source of bugs. It was rewritten as a plain function
`_split_paragraph(lines, page, section)` that receives everything explicitly.

### `values.py`: numbers in legal language

Policies write numbers in many ways: `36 months`, `thirty six (36) months`, `3 years`,
`Rs. 40,000`, `INR 2 lakh`, `20 per cent`, `within forty eight (48) hours`.

```python
NUMBER = rf"(?P<num>\d{{1,3}}(?:,\d{{2,3}})*(?:\.\d+)?|\d+|{_WORD_NUMBER})(?:\s*\((?P<paren>\d+)\))?"
```
- `(?P<num>...)` is a **named group**, readable as `m.group("num")`.
- `\d{1,3}(?:,\d{2,3})*` accepts both Indian (`3,00,000`) and western (`300,000`) grouping.
- `_WORD_NUMBER` builds an alternation from dictionaries (`thirty`, `thirty six`, `twenty-four`...).
- `(?:\s*\((?P<paren>\d+)\))?` optionally captures the bracketed digits. `parse_number`
  treats them as **authoritative**, since in legal drafting the digits settle any ambiguity in the words.
- Doubled braces `{{1,3}}` are how you write a literal `{` inside a Python f-string.

`find_duration(text, ValueKind.MONTHS)` converts **years to months** (3 years = 36 months),
because policies mix both for the same idea, but never days to months (30 days ≠ "1 month"
in insurance wording). `find_money` scales **lakh** (×1,00,000) and **crore** (×1,00,00,000).
`ExtractedValue.display` renders values for people: `₹40,000`, `36 months`, `1 month`
(singular!), `2 claims`.

### `rules.py`: rules as data

```python
Rule(
    id="copayment",
    title="Co-payment",
    policy_types=frozenset({HEALTH}),
    category=Category.COST_SHARING,
    severity=Severity.MEDIUM,
    triggers=_rx(r"co-?pay(?:ment)?"),
    value=ValueKind.PERCENT,
    requires_value=True,
    escalate=_at_least(20),
    explanation="You pay {value} of every claim yourself, every time.",
    advice="On a Rs 5 lakh hospital bill, even 20% co-pay means Rs 1 lakh from your pocket...",
    why_it_matters="A co-payment silently cuts every claim by a fixed share.",
    good=_rx(r"\bno co-?pay(?:ment)?\b", r"co-?pay(?:ment)? (?:is |shall be )?(?:not applicable|nil)"),
    good_title="No co-payment",
    ...
),
```
Each field has one job:

| Field | Purpose |
|-------|---------|
| `triggers` | patterns that make a sentence a *candidate* |
| `value` / `alt_value` | which number to extract (percent, or rupees if no percent) |
| `requires_value` | ignore candidates without the number. This is the biggest precision lever: "depreciation, wear and tear" mentions depreciation but is not the depreciation-*rate* clause |
| `good` | wording in the customer's favour gives a "good" finding instead of a warning |
| `severity` + `escalate` | 10% co-pay is medium and 20% is high; a 36-month PED wait is high |
| `value_suffix` | "1%" alone is meaningless, so explanations say "1% **of the sum insured**" while the API's `value` stays a clean "1%" |
| `section_hints` | small score bonus when found in the expected section |
| `expected` | every policy of this type should state it, so if absent we list it under "not found: ask your insurer" |

28 rules: 15 health, 11 motor, and 2 shared (claim deadlines). Adding a rule never touches
the engine. `test_every_rule_is_explainable` checks that every rule has title,
explanation, advice and a `{value}` placeholder when it extracts a value.

`_rx(*patterns)` compiles patterns once at import time with `re.IGNORECASE`. Compiling is
the expensive part of a regex, so doing it per sentence would be wasteful.

### `extractor.py`: scoring and choosing evidence

```python
        if any(p.search(text) for p in rule.good):
            return _Candidate(1.5 + section_bonus, sentence, None, favourable=True)
        match = next((m for p in rule.triggers if (m := p.search(text))), None)
        ...
        score = 1.0 + (0.6 if value is not None else 0.0) + section_bonus
```
- Every sentence is scored against every rule that applies to the policy type.
- `(m := p.search(text))` is the **walrus operator**: assign and test in one expression.
- Values are searched **after the trigger first** ("co-payment **of 20%**"), then anywhere in
  the sentence ("**20%** of each claim as co-payment").
- `max(candidates, key=score)` picks the best sentence. On ties Python's `max` returns the
  **first**, i.e. the earliest sentence, where documents usually state the main rule. Up to
  two runner-up sentences are kept as extra evidence.

**Confidence**, relative to what each rule *can* score:
```python
        possible = 1.0 + (0.6 if rule.value or rule.alt_value else 0.0) + hint
        ratio = best.score / possible
        return "high" if ratio >= 0.9 else "medium" if ratio >= 0.7 else "low"
```
The first version used raw thresholds, and the report showed an exact "proportionate
deduction" match as **low** confidence, because that rule has no number and could never earn
the value bonus. A score is only meaningful compared with its own maximum. Normalising it is
the fix (the same idea as percentages vs raw marks).

`detect_policy_type()` **counts** health and motor vocabulary instead of looking for a
single word: a motor policy may mention "hospital" once (personal accident cover). Below 5
hits in total, the document is `UNSUPPORTED_DOCUMENT` (a mango-pickle recipe is rejected,
and tested). `missing_expected()` lists expected rules with no finding.

---

## Part C — Measuring honestly

> **Primer — Precision and recall**
> Compare what the engine reported with the answer key:
> **True positive (TP)**: reported and really there. **False positive (FP)**: reported,
> not there (a false alarm). **False negative (FN)**: there, but missed.
> **Precision = TP / (TP + FP)**: "when it speaks, is it right?"
> **Recall = TP / (TP + FN)**: "does it find everything?"
> They trade off: reporting everything gives perfect recall and terrible precision.
> For an insurance warning tool, both matter: false alarms erode trust, and misses hide
> exactly the clauses users need to see. We also track **value accuracy**: of the clauses
> found, was the number right? (Finding "co-payment" but reading 2% instead of 20% is worse
> than useless.)

`app/samples/evaluate.py` renders every sample, runs the engine and compares with the
answer key (findings, values, favourable flags and the not-found list):

```text
sample                         type    prec recall   values  issues
health_03_senior               ok      1.00   0.89      8/8  MISS renewal_age_limit; not-found list differs
...
OVERALL precision 1.000  recall 0.988  value accuracy 1.000  (84 clauses)
```
The single miss: "**Renewal** of this Policy shall not be available once the eldest Insured
Person attains the **age** of 80 years". 82 characters lie between the two words, and the
rule allowed 80. The window was widened, and the next run gave 1.000 / 1.000 / 1.000.

### The most important lesson of this phase

**100% on our own samples is optimistic.** The samples and the rules were written by the
same author at the same time, so of course they agree. To get an honest number, we
tested **15 different phrasings** the rules had never seen ("Co-pay: 15% on all claims",
"PED waiting period: 2 years", "Room rent is capped at Rs. 5,000 per day", "Report the
accident to us within 48 hours"...).

**Result: 7 of 15 (47%).**

> **Primer — Overfitting and held-out data**
> A model (or rule set) **overfits** when it performs well on the data it was built from
> but poorly on new data, because it learned the specifics instead of the general pattern.
> The only honest test is **held-out data**: examples kept aside and never used while
> building. Once you improve the system *using* those examples, they are no longer held out:
> they become a **regression set** (protecting against getting worse), and you need fresh
> data for the next honest measurement.

The failures revealed **general** weaknesses, which were fixed generally:
- durations in **years** for month-based rules (convert years → months);
- room caps in **rupees** (`alt_value=RUPEES`) and room *types* (new `room_category_limit` rule);
- synonyms and other phrasings: `PED`, "waiting period of 30 days", "report ... within",
  "50% depreciation", "engine ... flood water ... not covered".

The last one shows how to be careful with a new pattern: an engine-protection **add-on**
that *covers* water damage must not be reported as an *exclusion*, so the pattern requires
exclusion words, and `test_engine_protection_addon_is_not_misread_as_exclusion` guards it.

After the fixes: **15/15**, and the sample score was still 100% with **no new false
positives** (precision did not drop). The 15 sentences now live in `test_phrasings.py`
as a **regression set**, and the file's docstring says honestly that they are no longer
held out. `test_accuracy_on_samples` fails the build if precision, recall or value
accuracy on the samples drop below 0.95.

**What a real evaluation would need:** a collection of genuine (public) policy wordings,
labelled by someone *other* than the rule author, split into a development set (to tune
rules) and a test set (touched only for final measurement).

---

## Part D — The service around the engine

### Uploads: `app/api/v1/analyzer.py`

> **Primer — multipart/form-data**
> JSON can't carry raw binary files efficiently. File uploads use **multipart/form-data**:
> the body is split into parts separated by a random **boundary** string declared in the
> header (`Content-Type: multipart/form-data; boundary=----abc123`). Each part has its own
> headers (field name, file name, content type) and content. FastAPI parses it with the
> `python-multipart` package. `UploadFile` gives you the file, and `Form()` the other fields.

```python
def create_analysis(
    response: Response,
    file: Annotated[UploadFile, File(description=...)],
    ...
    user: Annotated[CurrentUser | None, Depends(optional_user)],
    policy_type: Annotated[PolicyTypeHint, Form()] = PolicyTypeHint.AUTO,
) -> AnalysisReport:
    data = file.file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise PayloadTooLargeError(...)
```
- **Read limit + 1 bytes.** If the extra byte arrives, the file is too big. Memory use is
  bounded whatever the client sends. (The gateway's 12 MB body limit is the outer wall.)
- `def`, not `async def`: parsing is **CPU-bound**. FastAPI runs `def` endpoints in a
  thread pool, so the event loop stays responsive for other requests.
- The response status is decided at runtime: `response.status_code = 201` when the report
  was **created** in history, otherwise the default 200.

### Backpressure: `AnalysisGate`

```python
class AnalysisGate:
    def __init__(self, limit: int, wait_seconds: float) -> None:
        self._semaphore = threading.BoundedSemaphore(limit)
        ...
    @contextmanager
    def slot(self) -> Iterator[None]:
        if not self._semaphore.acquire(timeout=self._wait):
            raise DependencyUnavailableError(..., code="ANALYZER_BUSY", headers={"Retry-After": "5"})
        try:
            yield
        finally:
            self._semaphore.release()
```
> **Primer — Semaphores and backpressure**
> A **semaphore** is a counter of available permits: `acquire()` takes one (waiting if
> none are free) and `release()` returns one. `BoundedSemaphore` also errors if you release
> more than you acquired, which catches bugs. **Backpressure** means a busy system
> *pushes back* on new work ("503, retry in 5 s") instead of accepting everything and
> becoming slow for everyone. Here the first 4 analyses run at full speed, the next ones
> wait up to 5 s, and the rest are told to retry.
> `@contextmanager` turns the function into a `with gate.slot():` block, and `finally`
> guarantees the permit is returned even if the analysis raises.

`get_gate()` is wrapped in `lru_cache`, so all requests in the process share **one**
gate. A new gate per request would limit nothing. The test overrides the dependency with a
gate of size 1, holds the slot, and proves the next upload gets 503 + `Retry-After`.

**Why not a job queue?** ADR 0010: documents take seconds, so synchronous is simpler (no
broker, no worker, no polling). The pure `analyse()` function could be called by a queue
worker unchanged if that ever changes.

> **Primer — The GIL (Global Interpreter Lock)**
> In CPython only one thread executes Python bytecode at a time. Threads still help with
> waiting (I/O), but CPU-heavy work in threads doesn't run truly in parallel. That is why
> we limit concurrency per process, and why you scale CPU-bound services by running **more
> processes or containers**.

### Privacy by design: `models.py` and `services/analysis.py`

- **The PDF is never stored.** A policy document contains names, addresses and medical
  history. We keep only findings with short quotes, plus a **SHA-256 fingerprint**: a
  64-character hash that identifies the exact file (to spot duplicates) without
  containing it.
- **Guests' reports are not stored at all.** Only logged-in users get history.
- `public_id` is a random **UUID** used in URLs:

> **Primer — IDOR (Insecure Direct Object Reference)**
> If reports were `/analyses/7`, a user could try `/analyses/8` and read someone else's
> report, a top web vulnerability (OWASP "Broken Access Control"). Two defences, and we use
> both: **unguessable IDs** (random UUIDs: 122 random bits) and an **ownership check** on every
> access. Even someone who learns an ID gets `404`, not `403`, so the response doesn't
> confirm the report exists.

- `DELETE /analyses/{id}`: users can erase their data (the **right to erasure** in India's
  DPDP Act and the GDPR).
- `safe_file_name()` keeps only the base name and safe characters:
  `C:\Users\x\..\secret policy.pdf` → `secret policy.pdf`, `../../etc/passwd` → `passwd`.
  We never write files using a client-supplied name. The name is only displayed.
- Each saved report records its `ruleset_version`. Since we don't keep the PDF, we can't re-run
  newer rules on it, so we must at least know which rules produced it.

### `seed.py`

Builds all 10 sample PDFs into `data/sample-policies/` (for you to upload by hand) and saves
two reports for the demo user (id 1). It is idempotent by `(user_id, file_sha256)`, which
works only because `invariant=True` makes the PDF bytes identical on every build.

### A real report (from `health_02_budget.pdf`: 3 pages, analysed in 27 ms)

```text
headline: 4 clause(s) could cost you a lot at claim time. Read these first.
counts: high 4, medium 6, low 0, good 1
- [high] Co-payment = 20% (confidence high, p.1)
    You pay 20% of every claim yourself, every time.
- [high] Proportionate deduction (confidence high, p.1)
    If your room costs more than allowed, not just the room but doctor fees, tests and
    other charges are reduced in the same ratio.
- [high] Room rent limit = 1% (confidence high, p.1)
    The hospital room is covered only up to 1% of the sum insured per day...
- [high] Waiting period for existing illnesses = 48 months (confidence high, p.2)
not found: renewal_age_limit  ("ask your insurer")
```

### Tests (87, 99% coverage of engine and service)

| File | Highlights |
|------|-----------|
| `unit/test_values.py` | word numbers incl. "thirty six (36)"; years→months but never days→months; lakh/crore; Indian commas; display singular/plural |
| `unit/test_text.py` | non-PDF, corrupt, too many pages, text explosion, no text, **user-password vs owner-password** PDFs (built with pypdf's `PdfWriter.encrypt`); normalisation; sentence splitting that keeps "Rs. 40,000" whole; page and section tracking |
| `unit/test_engine.py` | **accuracy gate on all samples**; favourable beats adverse; severity escalation; `requires_value`; policy-type scoping; sorting; quote trimming; type detection incl. unsupported docs; value suffix; relative confidence; every rule explainable |
| `unit/test_phrasings.py` | the 15-sentence regression set + the add-on-is-not-an-exclusion guard |
| `integration/test_analyzer_api.py` | guest 200 vs logged-in 201; findings, evidence and sort order; not-found list; motor detection; type hint; NOT_A_PDF; 413; unsupported doc; missing file; **busy gate → 503**; file-name sanitising; history, privacy (other user → 404), delete; login required for history; rules endpoint cacheable; internal key; seed idempotency |

---

## Part E — Gateway changes and two design mistakes caught by the smoke test

```python
    RouteRule("/api/v1/analyzer/rules", "analyzer", AuthMode.PUBLIC),
    RouteRule(
        "/api/v1/analyzer", "analyzer", AuthMode.OPTIONAL,
        rate_limit="upload", rate_limit_methods=frozenset({"POST"}),
    ),
```
- **OPTIONAL auth** is used for real for the first time: no token means a guest (report only), a
  valid token adds `X-User-Id` (report saved), and a *bad* token is still a 401 (tested).
- **Per-upstream timeout.** `upstream_timeout("analyzer")` = 30 s, everyone else 10 s,
  and **connecting** always fails after 2 s. One slow service gets a bigger budget without
  making failures elsewhere slower to detect (tested by inspecting each client's `timeout`).

**Design mistake 1 (gateway).** The first version put the *whole* `/api/v1/analyzer` prefix in
the `upload` bucket (10/min). Running the smoke test twice exposed it: reading your
**history** or deleting a report used up the *upload* allowance. Rate limits should match
the **cost** of the operation, so `rate_limit_methods` now applies the bucket to POST only, and
`test_reading_history_does_not_use_the_upload_bucket` locks it in.

**Design mistake 2 (smoke test).** The smoke script makes ~9 login-type calls per run, so a
second run within a minute hit the 10/min **auth** limit and failed. The services were right;
the *client* was badly behaved. Both helpers now honour **`429` + `Retry-After`**: wait as
instructed, then retry (at most twice). Two back-to-back runs now both pass 45/45, the
second with 8 polite waits. Every real client of a rate-limited API (including our React
frontend in Phase 7) should behave this way.

**Multipart from Windows PowerShell 5.1.** `Invoke-WebRequest` in PS 5.1 has no `-Form`
parameter (PowerShell 7 does), so `Send-Pdf` uses .NET's `System.Net.Http.HttpClient` with
`MultipartFormDataContent`. The `, $bytes` in `New-Object ...ByteArrayContent(, $bytes)` stops
PowerShell from unrolling the byte array into thousands of separate arguments. A multipart body can be sent only once,
so it is rebuilt for each retry.

The smoke test grew from 34 to **45** live checks, including uploads as guest and as the
demo user, the hidden 20% co-payment flagged high, motor auto-detection, the not-found
list, a non-PDF rejected by its bytes, and history list, delete and login-required.

---

## Commands used in this phase

```powershell
cd services\policy-analyzer-service
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m app.samples.build
.\.venv\Scripts\python.exe -m app.samples.evaluate
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "create analyses"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic downgrade base
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\python.exe -m pytest -q --cov=app
cd ..\..
.\scripts\run-all.ps1
.\scripts\smoke-test.ps1
.\scripts\stop-all.ps1
```

## Try it yourself

1. `.\scripts\run-all.ps1`, then open <http://127.0.0.1:8003/docs>, click **Authorize**
   (paste `INTERNAL_API_KEY` from `.env`), open `POST /api/v1/analyzer/analyses`,
   "Try it out", and upload `data\sample-policies\health_03_senior.pdf`.
2. Read the answer key `health_03_senior.expected.json` next to it and compare.
3. Edit a phrasing in `app/samples/wording.py` (e.g. write "co-pay" as "copay share"), run
   `python -m app.samples.evaluate`, and watch recall drop. Then decide whether to change the rule.

## Check yourself

1. Why check the first bytes of an upload instead of its file name or Content-Type?
2. What is a decompression bomb, and which check stops it here?
3. Why does the engine normalise `–` and `“` before matching?
4. What do `requires_value=True` and `good=` each do for precision?
5. Define precision and recall. Which matters more for this product, and why both?
6. The engine scored 100% on the samples but 7/15 on new phrasings. Explain why.
7. Why are the 15 phrasings now called a *regression set* rather than a held-out set?
8. Why is the upload endpoint `def`, and why is there a semaphore as well?
9. What is IDOR, and what two defences does the analyzer use?
10. Why does the gateway apply the `upload` bucket to POST only?
11. What should a client do when it receives `429` with `Retry-After: 6`?
12. Why does each saved report store `ruleset_version`?

<details><summary>Answers</summary>

1. Name and Content-Type are chosen by the client and can lie. Magic bytes reflect the actual format.
2. A small file whose compressed content expands to enormous text. The running `max_chars`
   check stops extraction as soon as the limit is passed.
3. Look-alike characters would make simple patterns miss text. Normalising once keeps
   every rule simple.
4. `requires_value` drops sentences that mention the topic but lack the defining number.
   `good` turns favourable wording into a "good" finding instead of a false warning.
5. Precision = correct reports / all reports. Recall = correct reports / all real clauses.
   Both matter: false alarms destroy trust, and misses hide what users need to know.
6. Samples and rules were written together (overfitting). New wording exposed gaps.
7. They were used to improve the rules, so they no longer measure unseen data, only
   whether we got worse.
8. `def` runs CPU-bound parsing in the thread pool so the event loop stays free. The
   semaphore caps concurrent analyses (backpressure), because threads don't add CPU parallelism (GIL).
9. Insecure Direct Object Reference: accessing others' objects by guessing IDs. Defences:
   random UUIDs plus an ownership check (with 404 for others).
10. Uploads are expensive. Reading history or deleting is cheap and must not consume the upload allowance.
11. Wait 6 seconds, then retry (a limited number of times).
12. The PDF isn't kept, so old reports can't be re-run. The version says which rules produced them.
</details>

## Glossary additions
Answer key (ground truth) · Magic bytes · Decompression bomb · OCR · Unicode look-alike ·
Normalisation · Lookaround (lookbehind/lookahead) · Named group · Rule engine · Trigger ·
True/false positive/negative · Precision · Recall · Value accuracy · Overfitting · Held-out
data · Regression set · multipart/form-data · Boundary · CPU-bound vs I/O-bound · GIL ·
Semaphore · Backpressure · Fingerprint (hash) · IDOR · Right to erasure · Reproducible build ·
Per-upstream timeout · Method-specific rate limit · Retry-After
