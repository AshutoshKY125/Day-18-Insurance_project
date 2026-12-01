---
name: write-study-chapter
description: Write or update a chapter in docs/study/ that teaches the owner every file, block and concept from a phase (the what, the why, the alternatives and the primers). Use at the end of every phase, and whenever a file is added or significantly changed.
---

# Write a study chapter

The owner is learning this project line by line. The chapters in `docs/study/` are compiled
into the final PDF (`scripts/build_study_pdf.py`). Rules are in `CLAUDE.md` §11.

## Chapter file
`docs/study/NN-<slug>.md`, where NN is the phase number (two digits). Start with:

```markdown
# Phase NN — <Title>

**You will learn:** bullet list of concepts
**Prerequisites:** links to earlier chapters/primers
**Files covered:** list of paths
```

## For every file
Use this exact structure:

```markdown
## `path/to/file.py`

**Purpose.** One paragraph: what problem this file solves and who calls it.

**Walk-through.**
(Quote the code in small blocks of 3–15 lines. After each block, explain it line by line
where a line is not obvious: what it does, why it is needed, what would break without it.)

**Why this way.** The design reason, and the alternatives that were rejected and why.

**Try it.** A PowerShell command or test the reader can run to see the file in action.
```

## Concept primers
The first time a concept appears (JWT, ORM, middleware, CORS, dependency injection, idempotency,
HMAC…), add a boxed primer:

```markdown
> **Primer — <Concept>**
> Plain-language definition, a real-world analogy, a tiny example, and where it is used in this project.
```

Before writing one, search earlier chapters. If a primer already exists, link to it instead
of repeating it.

## Close every chapter with
- **Diagram:** a Mermaid or ASCII diagram of the request flow for the phase.
- **Commands used:** every PowerShell command run in the phase, in order.
- **Check yourself:** 5–10 questions (answers in a collapsible `<details>` block).
- **Glossary additions:** new terms → also append to `docs/study/99-glossary.md`.

## Quality bar
- Explain **why**, not only what. "We set `pool_pre_ping=True` because Postgres closes idle
  connections, and without it the first request after idling fails" is the expected depth.
- No hand-waving ("this is standard"). If something is a convention, say whose convention and why it exists.
- Code quoted in a chapter must match the real file. Re-read the file before quoting it.
