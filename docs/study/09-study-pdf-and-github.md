# Phase 09 — The study PDF, API contracts, CI and getting ready for GitHub

**You will learn:** how to turn Markdown into a print-quality PDF with a real browser engine;
the Chrome DevTools Protocol; print CSS (page breaks, orphans and widows); PDF bookmarks and a
two-pass table of contents; debugging by bisection; OpenAPI as a committed contract; continuous
integration with GitHub Actions (triggers, permissions, caching, concurrency); writing scripts
that run in both Windows PowerShell 5.1 and PowerShell 7; how to prove a repository works from
a fresh clone; what to check before making code public; how to publish it.

**Prerequisites:** [Chapter 01](01-foundations.md) (the scripts and `_common.ps1`),
[Chapter 07](07-frontend.md) (headless browsers, accessibility), [Chapter 08](08-docker.md)
(compose, `.env`, healthchecks).

**Files covered:** `scripts/build_study_pdf.py`, `scripts/build-study-pdf.ps1`,
`scripts/study_pdf/` (`requirements.txt`, `package.json`, `style.css`),
`scripts/export_openapi.py`, `scripts/export-openapi.ps1`, `docs/api/*`,
`scripts/check-docker.ps1`, `scripts/_common.ps1` (`Invoke-BasePython`, `Update-RootEnv`),
`scripts/setup.ps1`, `.github/workflows/ci.yml`, `README.md`, `docs/images/*`,
`docs/adr/0015-study-pdf-and-ci.md`.

---

## The big picture

```mermaid
flowchart LR
    MD[Markdown chapters,<br/>ADRs, READMEs] --> PY[build_study_pdf.py]
    SRC[git ls-files:<br/>499 source files] --> PY
    PY -->|HTML + CSS| EDGE[headless Edge<br/>+ mermaid.js]
    EDGE -->|pass 1| DRAFT[draft.pdf]
    DRAFT -->|bookmarks via pypdf| PY
    EDGE -->|pass 2| PDF[InsureWise-Study-Guide.pdf]
```

---

## Part A — The study PDF

### Why a browser prints it

The chapters contain tables, highlighted code, blockquote primers and Mermaid diagrams.
Mermaid is a JavaScript library, so *something has to run JavaScript* to turn its text into
pictures. A browser engine also has the best CSS support of any HTML-to-PDF tool, and Edge is
already on every Windows machine. ADR 0015 compares WeasyPrint, Pandoc+LaTeX, xhtml2pdf and
mermaid-cli.

> **Primer — Headless browsers and the Chrome DevTools Protocol (CDP)**
> A **headless** browser is a normal browser running without a window. Chromium-based browsers
> (Chrome, Edge) can be remote-controlled over the **DevTools Protocol**: start the browser with
> `--remote-debugging-port`, open a WebSocket to it, and send JSON commands such as
> `{"id": 1, "method": "Page.navigate", "params": {"url": "..."}}`. Each answer carries the same
> `id`. The protocol also sends *events* (things that happened), which we mostly ignore. It's
> what Playwright and Puppeteer use under the hood; here we speak it directly in about 120
> lines, so nothing is hidden.

### `scripts/build_study_pdf.py`

**1. Collecting.** Four parts: the study chapters (`docs/study/*.md`, in file-name order),
architecture and decisions (`docs/architecture.md`, every ADR, CLAUDE.md, SKILLS.md, the
skills), every README (in the **service registry order read from `_common.ps1`**, which stays
the single list of services), and the source code. Source files come from
`git ls-files --cached --others --exclude-standard`, so **git decides** what belongs to the
project: anything in `.gitignore` (venvs, databases, `.env`) can never end up in the PDF.

**2. Markdown to HTML, with four adjustments:**
```python
    text = re.sub(r"^```mermaid[ \t]*\n(.*?)^```[ \t]*$", stash, text, flags=re.M | re.S)
    body = markdown.markdown(text, extensions=MD_EXTENSIONS, extension_configs=MD_CONFIG)
```
- **Mermaid blocks are stashed** behind placeholders (`MERMAIDBLOCK0`) before conversion and
  put back afterwards as `<pre class="mermaid">`, with their text HTML-escaped. Markdown never
  sees them, so it can't treat a `-->` arrow or a `<br/>` as formatting.
- `<details>` (the hidden quiz answers) is **expanded**: on paper nobody can click to open it.
- **Headings are demoted** one level (`h1`→`h2`...), because the four *parts* are the `h1`s. The
  PDF's bookmark tree then reads Part, then document, then section.
- **Ids are prefixed per document.** Every chapter has a "Check yourself" heading, and ids must
  be unique in one HTML page. **Links are rewritten**: `[Chapter 02](02-auth-and-gateway.md)`
  becomes a jump inside the PDF, and a link to `scripts/setup.ps1` jumps to its source listing.

**3. Source listings.** Pygments highlights each file with inline line numbers. Lexers are
picked from the file name, with overrides for names Pygments doesn't know (`Dockerfile`,
`.env.example`, nginx `*.template`).

**4. Printing (the CDP client).**
```python
        result = self.call(
            "Page.printToPDF",
            printBackground=True,
            displayHeaderFooter=True,
            headerTemplate="<span></span>",
            footerTemplate=FOOTER,
            generateDocumentOutline=True,  # PDF bookmarks from the headings
            generateTaggedPDF=True,  # structure for screen readers
            transferMode="ReturnAsStream",  # hundreds of pages: read in chunks
            **PAPER,
            **MARGINS,
        )
```
- `footerTemplate` gets special classes `pageNumber` and `totalPages`, which the browser fills
  in on every page ("InsureWise Study Guide … 412 / 600").
- `generateTaggedPDF` adds a structure tree (headings, lists, tables), so screen readers can
  navigate the PDF. That's accessibility again, as in Chapter 07.
- `ReturnAsStream`: a 46 MB PDF in one WebSocket message would be unwieldy. The browser hands
  back a stream handle, and we read it with `IO.read` in 4 MB chunks.
- The page is loaded with `Page.navigate`, then we **poll** `document.readyState` instead of
  waiting for the load *event*: an event can fire before we start listening (a race, Chapter 06).
- `window.mermaidDone` is a promise the page creates. `Runtime.evaluate(..., awaitPromise=True)`
  waits until every diagram is drawn, and diagrams that fail are listed in `window.mermaidErrors`.
- `suppress_origin=True` on the WebSocket: the browser rejects DevTools connections that
  present a web page's Origin, a protection against websites driving your browser.

**5. Two passes for the contents page.**

> **Primer — PDF bookmarks (the outline)**
> A PDF can carry an **outline**: the clickable tree in a viewer's sidebar, where each entry
> points at a page. Chromium builds it from the HTML headings when asked
> (`generateDocumentOutline`). pypdf can read it back, giving every heading's page number.

A browser can't write "page 85" into a contents page, because it doesn't know where things will
land until it has laid out the whole book. So pass 1 prints with "…" placeholders and reads the
bookmarks to learn each section's page. Pass 2 prints again with the real numbers. The numbers
sit in a **fixed-width** column, so they can't change any line wrapping or move content. The build
then *verifies* that: it re-reads the final PDF and fails if any page number shifted.

**6. Strict by design.** The build exits with an error if a diagram fails, a contents entry has
no bookmark, numbers shift, or any bookmark has doubled text. A PDF that "looks fine" but has a broken diagram on page 300
wouldn't be noticed for months.

### `scripts/study_pdf/style.css`: print CSS

> **Primer — CSS for paper**
> `break-before: page` starts an element on a new page (each part, document and source group).
> `break-after: avoid` keeps a heading with the paragraph after it. `break-inside: avoid` keeps
> a table row or a primer box whole. `orphans` and `widows` forbid single stranded lines at the
> bottom or top of a page. Paper size and margins are passed to `printToPDF`.

### What the strict build caught

1. **Two Mermaid diagrams were broken, on GitHub too.** A `;` inside a sequence-diagram message
   (`plan (+ suggestions or a note); 201 + saved`) ends the statement in Mermaid's grammar, so
   the rest of the line became a syntax error. It was in chapter 05 and the architecture
   document (three lines). GitHub renders Mermaid with the same library, so these diagrams had
   been broken on GitHub from the start.
2. **A table rendered as text.** In chapter 07 the token-storage table followed the "Primer"
   line with no blank line in between, so Markdown treated it as part of the paragraph. GitHub
   needs the blank line too. A scan of every Markdown file found no other case.
3. **Every document bookmark had its title twice** ("Phase 07 — The React frontendPhase 07 — The
   React frontend"). We debugged it by **bisection**:

> **Primer — Debugging by bisection**
> When you don't know which of many differences causes a bug, build the smallest case that
> shows it, then remove half of the differences and test again, repeatedly. Each test halves
> the suspects. Here: tiny pages without our CSS never doubled; with the full stylesheet they
> did; then one property at a time.

   It took **three rounds**, and two of them were wrong:
   - Round 1 blamed `break-before` on `<section>`. The probe agreed, but the real build still
     doubled after the break moved to the heading.
   - Round 2, one property at a time, found "forced break + `margin-top: 0`". A 6 pt margin
     fixed every document title, and the contents check passed.
   - The final report then showed 30-odd *section* headings inside chapters still doubled. The
     contents check had only looked at document titles. Reading the HTML around three of them
     showed the pattern: each heading is followed by a primer box (`break-inside: avoid`) that
     didn't fit, so the box moved to the next page and **dragged its heading along**
     (`break-after: avoid`). A probe of exactly that reproduced it.

   **The real cause:** a heading that begins a page with *no top spacing that survives the
   break* gets its text twice. Margins are dropped at page breaks, padding is not, so
   `padding-top: 1px` on every heading cures all cases. The build now checks **every** bookmark
   (989), not just the contents entries. Two lessons: test a fix in the real build, not only in
   the case you suspected, and make your check cover the whole problem, not the slice where
   you first saw it.
4. **We couldn't look at the PDF directly** (the PDF reader tool here needs poppler, which isn't
   installed). Instead the same CDP client took **screenshots of the HTML in print mode** at A4
   width (cover, contents, a chapter, a diagram, a table, a listing), and those were checked by eye.

**Result:** about 600 pages (Part I, the study guide: about 120; Part II, architecture and
decisions: about 40; Part III, READMEs: about 25; Part IV, 503 source files: about 415), 16
diagrams drawn, 65 contents entries with correct page numbers, 989 clean bookmarks, about 46 MB,
in about 85 seconds. (Approximate on purpose: a book that states its own exact page count is
wrong as soon as that sentence makes it longer.)

---

## Part B — API contracts in the repository

> **Primer — OpenAPI**
> A standard, machine-readable description of an HTTP API: every path, method, parameter,
> request body, response and error, as JSON or YAML. FastAPI **generates it from the code**
> (routes plus Pydantic schemas). Tools turn it into documentation (Swagger UI, our `/docs`
> pages), client code, or tests.

`scripts/export_openapi.py` runs inside **each service's own venv** (it imports that service's
`app`). It sets throwaway secrets (settings refuse to load without them) and an in-memory
database URL, so it touches nothing real. Committing the specs (`docs/api/*.json`) means an API
change shows up **in the pull-request diff**: a renamed field is visible to reviewers, not
discovered by a broken frontend. Flask services don't generate OpenAPI, so `docs/api/README.md`
documents their few endpoints by hand.

---

## Part C — Continuous integration

> **Primer — Continuous integration (CI) and GitHub Actions**
> **CI** runs the checks automatically on every change, on a clean machine, so "works on my
> laptop" becomes "works". GitHub Actions reads workflow files from `.github/workflows/`. A
> workflow has **triggers** (`on:`), **jobs** (each on a fresh virtual machine, a "runner"),
> and **steps** (commands, or reusable *actions* such as `actions/checkout`).

### `.github/workflows/ci.yml`, line by line

- `on: push: branches: [main]` and `pull_request`: check every change that lands on main, and every
  proposed change before it is merged.
- `permissions: contents: read`: the workflow's token can only *read* the repository. If a
  compromised dependency ran in CI, it couldn't push code (least privilege, as in Chapter 08).
- `concurrency: cancel-in-progress`: pushing again cancels the run for the outdated commit.
- **Job `checks` runs on `windows-latest` with `shell: powershell`** (Windows PowerShell 5.1),
  using **exactly the commands in the README**: `setup.ps1 -SkipSeed`, then `test-all.ps1`, then a
  production `npm run build`. The most valuable thing CI can prove here is that the documented
  setup works on a machine that has never seen the project.
- `actions/setup-python` with `cache: pip`: downloaded packages are cached between runs, keyed
  by the requirements files. The `id: python` lets a later step read its output `python-path`.
- **Job `docker` runs on `ubuntu-latest`**: create `.env`, build, then
  `docker compose up --wait --wait-timeout 300`, which blocks until **every healthcheck passes**
  (it turns Chapter 08's healthchecks into a gate). Then `check-docker.ps1` runs under PowerShell 7,
  and the stack is torn down in an `if: always()` step. Container logs are printed only `if: failure()`.
- The outbox folder is created with open permissions first. On Linux, a bind-mounted folder
  that doesn't exist is created by Docker as **root**, and the notification container's user
  (uid 10001) couldn't write emails into it. On Windows, Docker Desktop's file sharing hides that.

### Two script changes for CI

- **`Invoke-BasePython`** (`_common.ps1`): venvs used to be created with `py -3`, which picks the
  newest Python the Windows launcher knows. A CI runner has *several* Pythons, so the launcher's
  choice is unpredictable there. With `INSUREWISE_PYTHON` set (CI passes the exact interpreter
  from `setup-python`) that one is used. Without it, nothing changes for you.
- **`Update-RootEnv`**: the `.env` create-or-merge logic from Chapter 08 moved out of `setup.ps1`
  into a function, so the Docker job can create `.env` without a full setup.

### `scripts/check-docker.ps1`: one script, two PowerShells

It must run in Windows PowerShell 5.1 (your machine) **and** PowerShell 7 on Linux (CI). The two
differ in small ways, and the first run found one:
```powershell
    $categories = Invoke-RestMethod "$gateway/api/v1/catalogue/categories" -TimeoutSec 10
    if ($categories.Count -ne 4) { throw "got $($categories.Count)" }
```
The first version wrapped the call in `@( ... )`. In **5.1**, `Invoke-RestMethod` writes a JSON
array to the pipeline as **one** object, so `@(...)` produced a one-element array: "got 1". In
**7**, the array is enumerated. Assigning to a variable first gives the same array in both.

### How much of CI was verified, honestly

| Verified | How |
|---|---|
| `check-docker.ps1` in Windows PowerShell 5.1 | run against the live Docker stack: 15/15 |
| `check-docker.ps1` and `Update-RootEnv` in **PowerShell 7.4 on Linux** | run inside Microsoft's PowerShell container against the same stack: 15/15, `.env` with 14 keys, idempotent |
| `docker compose up --wait` | used for every start in this phase |
| The workflow file is valid YAML with the intended structure | parsed with PyYAML |
| `setup.ps1` with `INSUREWISE_PYTHON` from a clean copy | the fresh-clone test below |
| **Not verified** | the workflow has **never run on GitHub**. Linting it with `actionlint` (from its container) was blocked by this machine's permission rules. The first push will tell; check the Actions tab. |

---

## Part D — Ready for GitHub

### The fresh-clone test

A repository can pass every test on its author's machine and still fail for everyone else,
because of something that exists only locally: an ignored file the code needs, a venv, an old
`.env`, a database. The only real proof is a clean copy. We copied **exactly what git would
commit** (`git ls-files --cached --others --exclude-standard`, piped through `tar`) into an
empty folder (563 files, no `.env`, no venvs, no `node_modules`, no databases), then ran the
README's commands there.

**A finding before it even started:** the copy's folder in the temporary directory was 119
characters long, and the deepest file a venv creates
(`...\pypdf\_text_extraction\_layout_mode\__pycache__\_text_state_manager.cpython-314.pyc`)
adds 141 more: exactly **260**, Windows' classic `MAX_PATH` limit (long paths were disabled on
this machine). pip would have failed with a confusing "file not found". The test used
`subst R: <folder>` to give the copy a short drive letter. The README now warns: **clone into
a short path** (under about 110 characters), or enable long paths in Windows.

**Results from the clean copy:**

| Step | Result |
|---|---|
| `setup.ps1` (10 venvs, `.env` with random secrets, migrations, seeds, `npm install`) | succeeded in 523 s, using `INSUREWISE_PYTHON` (the CI path) |
| `test-all.ps1`: ruff, ruff format, pytest for 10 Python components; ESLint and Prettier | all passed |
| Vitest | failed at first: all 22 files said `Cannot find module 'R:/frontend/src/test/setup.js'`. Vite had resolved the `subst` drive to its real `C:\...` path and then compared the two spellings. Run in the same copy through its real path: **22 files, 114 tests passed**. An artefact of the test harness, not of the project. |
| `run-all.ps1` + `smoke-test.ps1` from the copy | 9 services healthy, **70/70 checks** |

A failure in your test harness can look exactly like a failure in the project. Before
"fixing" anything, the cause was proved by re-running the same tests without the harness's quirk.

### Before publishing: what was checked

- **Secrets:** no `.env` among the files to commit, no private keys or token-shaped strings
  (scanned), and every secret in `.env.example` is a `change-me` placeholder.
- **Private information:** no personal names, e-mail addresses or absolute paths from this
  machine. A mention of another project's name in chapter 08 was generalised. The demo users'
  invented addresses use real public domains (`gmail.com`): harmless because nothing is ever
  sent, but reserved domains (`example.com`, RFC 2606) are the cleaner convention.
- **Generated and large files:** the PDF, databases, venvs, `node_modules` and the outbox are
  all ignored. The largest committed file is a screenshot (106 KB).
- **Claims in the README were checked against reality.** "~1,000 tests" was a guess; counting
  gave **719** (605 pytest + 114 Vitest), and the README now says so.
- **Screenshots** (`docs/images/`) were captured from the running Docker frontend with the CDP
  client, so the README shows the real app.

### Publishing (you do this)

```powershell
git status                                   # review what will be committed
git add .
git commit -m "feat: InsureWise microservices platform with study guide"
```

Create an **empty** repository on github.com (no README, no licence, so there's nothing to
merge), then:

```powershell
git remote add origin https://github.com/<your-user>/insurewise.git
git branch -M main
git push -u origin main
```

Then:
- Open the **Actions** tab and watch the first CI run.
- Build the PDF (`.\scripts\build-study-pdf.ps1`) and attach it to a **Release** (Releases →
  Draft a new release → attach `docs\InsureWise-Study-Guide.pdf`). Generated files belong in
  Releases, not in git history: every committed version of a 46 MB file stays in the repository forever.
- Optionally add the CI badge to the README:
  `![CI](https://github.com/<your-user>/insurewise/actions/workflows/ci.yml/badge.svg)`.

> **Primer — Licences**
> Without a licence file, code on GitHub is "all rights reserved": others may read it but not
> legally reuse it. **MIT** allows almost anything with attribution. **Apache-2.0** is similar
> but adds an explicit patent grant. **GPL** requires derived work to stay open. Choosing one is
> the owner's decision; GitHub's "Add file → Create new file → LICENSE" offers templates.

---

## Commands used in this phase

```powershell
.\scripts\build-study-pdf.ps1 -NoSource       # quick preview (chapters only)
.\scripts\build-study-pdf.ps1                 # the full book
.\scripts\export-openapi.ps1
docker compose up --build --detach --wait --wait-timeout 300
.\scripts\check-docker.ps1
docker run --rm -v "${tmp}:/repo" -w /repo mcr.microsoft.com/powershell:latest pwsh -NoProfile -File ./ci-env-test.ps1
subst R: <scratchpad folder>                  # short path for the fresh-clone copy
$env:INSUREWISE_PYTHON = 'C:\Program Files\Python314\python.exe'
.\scripts\setup.ps1
.\scripts\test-all.ps1
.\scripts\run-all.ps1
.\scripts\smoke-test.ps1
.\scripts\stop-all.ps1
subst R: /d
```

## Check yourself

1. Why does the PDF builder use a browser instead of a pure-Python PDF library?
2. Why are Mermaid blocks replaced with placeholders before the Markdown conversion?
3. How does the builder put correct page numbers into the contents, and how does it know they're right?
4. What did bisection reveal about the doubled bookmarks, and what was wrong with the first fix?
5. Why commit generated OpenAPI documents to the repository?
6. Why does CI run on Windows with Windows PowerShell 5.1, and what does the Linux job add?
7. What do `permissions: contents: read` and `concurrency` protect against?
8. Why did `@(Invoke-RestMethod ...)` give a different count in PowerShell 5.1 and 7?
9. What can a fresh-clone test catch that `test-all.ps1` on your own machine cannot?
10. Why should the study PDF go into a GitHub Release rather than into git?

<details><summary>Answers</summary>

1. Mermaid diagrams need JavaScript, and browser engines have the best CSS print support. Edge is
   already installed.
2. So Markdown never interprets diagram syntax (`-->`, `<br/>`) as formatting. They're put back as
   escaped text for mermaid.js.
3. Pass 1 prints with placeholders, and pypdf reads the bookmarks' pages. Pass 2 prints with those
   numbers in a fixed-width column. The final PDF's bookmarks are re-read and compared, and any
   shift fails the build.
4. A heading that starts a page by a forced break and has `margin-top: 0` gets its text twice. The
   first fix (moving the break off `<section>`) only worked in the probe. It wasn't tested in the
   real build until afterwards.
5. API changes become visible in diffs and reviews, and the API can be read without running anything.
6. To prove the documented PowerShell setup works on a clean Windows machine. The Linux job builds
   the containers, waits for healthchecks and checks the running system.
7. A compromised step can't write to the repository, and outdated runs don't waste time or report
   stale results.
8. 5.1 emits the JSON array as one pipeline object (so `@()` wraps it into one element), while 7
   enumerates it.
9. Dependencies on things that exist only locally: ignored files, venvs, an old `.env`, databases,
   path-length limits.
10. Generated binaries bloat git history forever. Releases are made for versioned downloads.
</details>

## Glossary additions
Headless browser · Chrome DevTools Protocol · Print CSS · Orphans / widows · PDF outline
(bookmarks) · Tagged PDF · Two-pass layout · Bisection · OpenAPI · Continuous integration ·
GitHub Actions (workflow, job, step, runner) · Least-privilege token · Concurrency group ·
Fresh-clone test · MAX_PATH · `subst` · Software licence · GitHub Release
