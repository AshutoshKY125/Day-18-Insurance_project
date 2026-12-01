# 0001 — Record architecture decisions

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
This project is built in phases and studied by its owner. Six months from now, "why is
the payment service separate?" or "why paise instead of rupees?" must have a written
answer that does not depend on anyone's memory.

## Decision
Every significant, hard-to-reverse decision is recorded as an ADR in `docs/adr/`, using
the format Context → Decision → Consequences. ADRs are immutable once accepted. A new ADR
supersedes an old one.

## Consequences
- New contributors (and Claude) can learn the reasoning, not just the result.
- Small overhead per decision (about 15 minutes of writing).
- CLAUDE.md states the current rules. ADRs explain how we got there.
