---
name: phase-review
description: Run the definition-of-done checklist at the end of an InsureWise build phase, then summarise for the owner and stop for their review. Use when a phase from CLAUDE.md section 10 is believed complete.
---

# Phase review (definition of done)

Run every check. Report the real results, failures included. Never claim a check passed
without running it.

## Checklist
1. **Lint/format.** In every service touched in this phase:
   `.\.venv\Scripts\python.exe -m ruff check .` and `.\.venv\Scripts\python.exe -m ruff format --check .`
   For the frontend: `npm run lint`.
2. **Tests.** `.\.venv\Scripts\python.exe -m pytest -q --cov=app` per service, or `.\scripts\test-all.ps1`.
   Record the pass/fail counts and the coverage of `app/services`.
3. **Runs.** Start each touched service from PowerShell; `/health` and `/ready` return 200.
   If the gateway exists, call at least one route through it.
4. **Seeds.** `python -m app.seed --reset` works twice in a row without duplicating rows.
5. **Conventions.** Spot-check against CLAUDE.md: error envelope, `/api/v1` prefix, money in paise,
   no secrets committed, `.env.example` up to date, port matches the registry.
6. **Docs.** The service README is written; the phase's chapter in `docs/study/` covers every
   new file (`write-study-chapter`); CLAUDE.md is updated if any decision changed.
7. **Git hygiene.** `git status` shows no `.env`, `*.db`, `.venv`, `node_modules` or generated PDFs.

## Report to the owner
- What was built (files/services), in 3–6 bullets.
- The check results (lint, tests with counts, coverage, health checks).
- Anything skipped or not verified, stated plainly.
- What the next phase will do.
- Ask the owner to review, and wait. Do not start the next phase until they say so.
