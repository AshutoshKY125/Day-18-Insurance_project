# Phase 00 — Introduction: how this project and this guide work

**You will learn:** what InsureWise is, how the study guide is organised, what
`CLAUDE.md` and `SKILLS.md` are for, and what an AI "skill" file is.
**Prerequisites:** none.
**Files covered:** `CLAUDE.md`, `SKILLS.md`, `.claude/skills/*/SKILL.md`

---

## 1. What we are building

InsureWise is a consumer insurance website for India with four headline features:

1. **Policy Analyzer.** Upload your health or motor policy PDF and get the clauses that
   usually hurt at claim time (waiting periods, co-pay, room-rent caps, depreciation…) on
   one simple screen.
2. **Vehicle Insurance Status.** Type a registration number such as `MH12AB1234` and see
   whether the vehicle is insured, by whom, and until when. No login needed.
3. **Coverage Advisor.** Answer a few plain questions (age, income, loans, dependants) and
   get a recommended amount of term-life and health cover, with the reasoning shown.
4. **Compare & Buy.** Browse policies, compare them side by side, and buy one.

Behind the website there are **nine backend services** (small independent programs), each
with its own database. Chapter 01 explains why we split the system this way.

## 2. How to read this guide

- Chapters follow the build phases (`01-…` is Phase 1, `02-…` is Phase 2, and so on).
  Read them in order: later chapters assume the primers from earlier ones.
- Every file gets the same treatment: **Purpose → Walk-through → Why this way → Try it**.
- Boxes marked **Primer** teach a concept the first time it appears. Later chapters link
  back instead of repeating it.
- Each chapter ends with a diagram, the exact commands used, self-check questions and new
  glossary terms. The complete glossary is in `99-glossary.md`.
- Every command is **PowerShell**, because that is what you use on Windows.

> **Primer — Microservices (first look)**
> A *monolith* is one program that does everything: one codebase, one process, one
> database. *Microservices* split the system into several small programs that talk over
> the network (usually HTTP). Each one owns one business capability and its own data.
> **Analogy:** a monolith is one big restaurant kitchen where everyone shares the same
> fridge. Microservices are a food court, where each stall has its own kitchen, fridge
> and staff and they serve you through a counter (an API).
> **Benefits:** stalls can be scaled, deployed and fixed independently, and one stall
> catching fire does not close the food court.
> **Costs:** customers walk between counters (network latency), orders spanning several
> stalls are harder to coordinate, and you need a map (docs, logging, request IDs).

## 3. `CLAUDE.md`

**Purpose.** `CLAUDE.md` is the **engineering rulebook** for this repository. Claude Code
(the AI assistant) reads a file with this exact name automatically at the start of every
session, so the rules apply to every change without being repeated. Human contributors
read it for the same reason. Similar files exist under other names: `CONTRIBUTING.md`,
"engineering handbook", "coding standards".

**Walk-through of its sections.**

| Section | What it fixes in place | Why that matters |
|---------|------------------------|------------------|
| §1 What we are building | Features → owning service | Everyone agrees which service a feature belongs to before code exists. |
| §2 Decisions already made | AI engine, databases, PDF guide, pace, market, data, git | Stops the same debate restarting every session. |
| §3 Tech stack | Exact libraries and *why* each was picked | Prevents five different HTTP libraries creeping in. |
| §4 Architecture + service registry | Names, ports, frameworks, DBs | Ports never clash; scripts and docs agree. |
| §5–§6 Layouts | Folder structure of the repo and of *every* service | If you understand one service, you can navigate all nine. |
| §7 Coding standards | Python, API, security, frontend, tests, git rules | "Market standard" written down so it can be checked. |
| §8 Running locally | The PowerShell commands | One documented way to run things. |
| §9 Dummy data | Volumes, distributions, demo password | Realistic, reproducible data. |
| §10 Phases | The build order and the "definition of done" | Small, reviewable steps. |
| §11 Study rules | How this guide is written | Explanations go here, code comments stay normal. |
| §12 Must-nots | Hard limits | The cheapest place to prevent mistakes. |

**Why this way.** Writing rules *before* code is how real teams avoid style wars and
architectural drift. The rules are also testable: `phase-review` checks the code against them.

## 4. `SKILLS.md`

**Purpose.** It has two parts:

1. **Knowledge map.** Every concept you need, tagged 🟢/🟡/🔴 by difficulty, with the phase
   where it appears. Treat it as your learning checklist and tick topics off as you
   finish each chapter.
2. **Workflow skills index.** A list of the repeatable procedures (below).

## 5. `.claude/skills/<name>/SKILL.md`

> **Primer — Agent skills**
> A *skill* is a Markdown file with a short header (YAML "front matter") that teaches an AI
> assistant a repeatable procedure. Claude Code reads every skill's `name` and
> `description`. When a task matches the description, or you type `/<name>`, it loads the
> full instructions and follows them. To a human it reads like an ordinary checklist or SOP
> (standard operating procedure).

Structure of every skill file:

```markdown
---
name: new-microservice
description: Scaffold a new InsureWise backend microservice ... Use whenever a new service under services/ is created.
---

# New microservice
...steps...
```

- The block between the `---` lines is **YAML front matter**: metadata, not content.
- `name` becomes the slash command (`/new-microservice`).
- `description` is what the assistant matches against. That is why it says *when* to use
  the skill, not only *what* it does.

| Skill | Purpose |
|-------|---------|
| `new-microservice` | 11 steps that make every service identical: config, DB, health, Alembic, tests, Dockerfile, README, script registration |
| `add-endpoint` | Contract-first route development: schema → model/migration → logic → router → gateway → tests → frontend client → docs |
| `seed-dummy-data` | Rules for realistic, reproducible, idempotent fake data and the sample policy PDFs |
| `write-study-chapter` | The exact template this guide follows |
| `phase-review` | Definition-of-done checklist run before every review stop |

**Why this way.** Procedures written as data stay consistent: service nine is built the
same way as service one, even weeks later and across many AI sessions.

---

## Check yourself

1. Which file does Claude Code read automatically at the start of every session?
2. Why does a skill's `description` say *when* to use it?
3. Name two costs of microservices compared with a monolith.
4. Where would you look to find which port the payment service uses?

<details><summary>Answers</summary>

1. `CLAUDE.md`.
2. The assistant decides whether to load a skill by matching the current task against its
   description.
3. Any two of: network latency, partial failures, harder coordination of multi-service
   operations, more things to run and monitor.
4. The service registry in CLAUDE.md §4 (and `scripts/_common.ps1`, which must match it).
</details>

## Glossary additions
Monolith · Microservice · CLAUDE.md · Skill (agent skill) · YAML front matter · SOP
