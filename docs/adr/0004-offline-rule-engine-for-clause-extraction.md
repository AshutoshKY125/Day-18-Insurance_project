# 0004 — Offline rule engine for clause extraction

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
The policy analyzer must find the critical "hidden" clauses in health and motor policy
PDFs: waiting periods, co-payment, room-rent caps, sub-limits, exclusions, deductibles,
depreciation and claim deadlines. Options were a hosted LLM (Claude/OpenAI), a local ML
model, or a rule engine. The owner chose no API key and no cost.

## Decision
A deterministic **rule engine**:
1. Extract text with `pypdf`, normalise whitespace and split into sections and sentences.
2. Each rule is data: id, category, severity, trigger keywords/regex, value extractors
   (durations, percentages, rupee amounts) and a plain-language explanation template.
3. Matching sentences are scored (keyword hits + whether a value was found + the section
   they appear in). The best match per rule becomes a finding with the quoted source text.
4. The engine sits behind an `Extractor` interface, so an LLM-based extractor could be
   added later without changing the API.

## Consequences
- Free, fast, offline, reproducible, and every finding points to its source sentence
  (explainable).
- Lower recall on unusual wording than an LLM. Measured against the `*.expected.json`
  files that come with the sample PDFs.
- Rules need maintenance as wording varies. Keeping rules as data makes them easy to extend.
