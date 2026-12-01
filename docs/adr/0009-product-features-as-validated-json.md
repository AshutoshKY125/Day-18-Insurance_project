# 0009 — Product features as a JSON column validated per category

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
Health, motor and term-life products have almost no features in common (waiting periods
vs add-ons vs maturity age). The catalogue must store them, show them in plain language,
compare them, and price with them.

## Decision
- One `products` table. Fields every product has (category, plan type, cover range, entry
  ages, base rate, indicative premium, rating) are **real columns**, so they can be
  filtered, sorted and indexed in SQL.
- Category-specific fields live in a **`features` JSON column**, validated by a strict
  Pydantic model per category (`extra="forbid"`) both when written (seed/admin) and when read.
- Presentation (label, help text, formatter, "better" direction) is declared once per
  feature in `FEATURE_ROWS`, which drives the detail page, the comparison table and the
  category glossary.
- `indicative_premium_paise` is **denormalised** (computed from the pricing model for a
  reference customer and stored), so that "sort by price" is a plain indexed SQL ORDER BY.

Rejected: one wide table (mostly NULL columns), a table per category (joins and migrations
for every new feature), entity-attribute-value (untyped, hard to query).

## Consequences
- Adding a feature means a model field plus a `FeatureRow`. No migration is needed.
- No portable SQL filtering inside the JSON. If a feature becomes a filter, promote it to a column.
- The indicative premium must be recomputed whenever pricing inputs change (seed/admin path).
