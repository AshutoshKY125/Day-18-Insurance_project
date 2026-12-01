# 0015 — Study PDF printed by a headless browser; CI that runs the owner's own commands

- **Status:** Accepted
- **Date:** 2026-12-02

## Context
Phase 9 delivers the study guide as one PDF (all chapters, architecture documents, READMEs
and the full source code), and makes the repository ready for GitHub, including continuous
integration. The chapters contain Mermaid diagrams, tables, admonition-style blockquotes and
many code blocks; the source listing is about 31,000 lines.

## Decision
**Study PDF.** `scripts/build_study_pdf.py` converts Markdown with Python-Markdown (Pygments
highlighting), loads the HTML in **headless Edge or Chrome** through the Chrome DevTools
Protocol, lets **mermaid.js** draw the diagrams, and prints with `Page.printToPDF` (page-number
footers, bookmarks generated from headings, tagged PDF for screen readers). A second pass writes
the real page numbers (read from the first PDF's bookmarks with pypdf) into the contents. The
build fails if a diagram fails to render, a contents entry has no bookmark, page numbers
move between passes, or any bookmark's text is doubled. Tools live in `scripts/study_pdf/` with their own venv and `package.json`,
so they never touch service dependencies. The PDF is git-ignored (generated output); it is
published as a GitHub Release asset.

**CI.** GitHub Actions runs the **same scripts the owner runs**: `setup.ps1` and `test-all.ps1`
on `windows-latest` under Windows PowerShell 5.1, plus a Linux job that builds the Docker
stack, waits for every healthcheck (`docker compose up --wait`) and runs `check-docker.ps1`
under PowerShell 7. `setup.ps1` accepts `INSUREWISE_PYTHON` so CI can pick the exact
interpreter. The workflow has read-only permissions and cancels superseded runs.

## Alternatives considered
- **WeasyPrint** (HTML→PDF in Python): excellent CSS paged-media support, but needs the GTK
  runtime on Windows and cannot execute JavaScript, so Mermaid would need a separate renderer.
- **Pandoc + LaTeX**: beautiful typesetting, but two large installs (and a TeX distribution),
  and Mermaid again needs a separate tool.
- **xhtml2pdf / reportlab only**: pure Python, but weak CSS support (no flexbox, poor tables).
- **mermaid-cli** to pre-render diagrams to SVG: downloads its own Chromium (~150 MB) when the
  machine already has Edge.
- **CI on Linux only with bash steps**: faster runners, but it would test commands nobody on
  this project types, and CLAUDE.md asks for PowerShell. The Windows job proves the documented
  setup works on a clean machine.

## Consequences
- Building the PDF needs Edge or Chrome (present on every Windows 10/11 machine) and Node.
- A full build takes about 1.5 minutes and produces a ~600-page, ~46 MB PDF.
- The Windows CI job is slower (installing ten venvs) but tests the real setup path; pip and
  npm caches keep repeat runs shorter.
- Chromium quirks become our problem: one was found (a heading that starts a page with no top
  spacing surviving the break gets its bookmark text doubled; fixed with `padding-top: 1px`),
  documented in the stylesheet and guarded by a check on every bookmark.
