# 0018 — Policy brochures generated from the catalogue's structured data

- **Status:** Accepted (implemented)
- **Date:** 2026-12-02

## Context
Smart search needs rich brochure text (waiting periods, co-pay, room rent, sub-limits,
maternity, OPD, add-ons, exclusions, claims) to retrieve from and quote as evidence. The
project has no real data (CLAUDE.md §2: everything synthetic). The catalogue already stores
typed features per product (ADR 0009), which drive the comparison table and highlights.

## Decision
1. **catalogue-service owns brochures** (it owns product facts), in
   `app/domain/brochure.py`. The stored feature models are NOT changed (no migration, the
   seed fingerprint stays). Richer details (OPD, day-care count, AYUSH, check-ups, ambulance,
   cataract limit, maternity waiting and limit, modern treatments, ICU limit; extra motor
   add-ons such as key replacement, tyre protection, return to invoice, NCB protector; max
   NCB) are **derived deterministically** from the product slug (`random.Random` seeded with
   `sha256(slug)`) and returned as part of the brochure's `facts`.
2. Each brochure is **generated from those facts**, insurer details and fixed templates, so
   the same data always produces the same text.
3. Every generated sentence records the **feature keys it states**. Search uses this to show
   the exact brochure line behind each "why it matches" reason.
4. A **consistency test** (`tests/integration/test_brochures.py`) re-reads every brochure
   and checks stated values against the facts.
5. Served by `GET /api/v1/catalogue/products/{slug}/brochure` (public) and
   `GET /api/v1/internal/catalogue/brochures` (with content hashes, for indexing). Lines are
   numbered continuously from 1 so answers can cite "line 17".

## Alternatives considered
- **Hand-written brochures:** most realistic prose, but 60 documents to maintain, and they
  would eventually contradict the structured data, making search explanations wrong.
- **Model-generated brochures:** fluent, but non-deterministic, may invent facts, and
  needs the model at seed time.
- **Brochures owned by the search service:** would split product facts across two services,
  violating single ownership.

## Consequences
- Brochure text and structured facts can't disagree, which makes evaluation exact (an oracle
  can compute correct search results and Q&A answers).
- Templated prose is less varied than real brochures. Mitigated by multiple phrasings per
  fact and insurer-specific sections.
- Changing a feature model updates brochures on the next seed; the search index re-indexes
  changed products by content hash.
