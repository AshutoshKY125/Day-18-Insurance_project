---
name: seed-dummy-data
description: Write or update a service's seed.py that fills its own database with realistic, reproducible synthetic Indian-market insurance data, or generate the sample policy PDFs. Use whenever dummy data is needed.
---

# Seed dummy data

The owner has no real data, so every service ships with a seed script. Rules are in
`CLAUDE.md` §9.

## Rules
- A seed script writes **only to its own service's database**. When it needs IDs that belong to
  another service (e.g. `product_id` in order-service), use the same deterministic generation
  (same seed, same ordering) or a shared fixture file in `data/fixtures/*.json`. Never read
  another service's DB.
- Reproducible: a private `random.Random(42)` and `fake.seed_instance(42)`, Faker locale
  `en_IN`. The ORDER of random calls defines the dataset, so append new random fields at
  the end, and keep a "fingerprint" test that pins a few generated values.
- Shared inputs (like the fictional insurers) live in `data/fixtures/*.json`. Hand-written
  fixtures are better than random ones when several services must agree.
- Put the generator in a pure `build_*()` function (no DB) so it can be tested, and keep
  `seed()` thin. Give documented demo records (e.g. `DEMO_VEHICLES`) fixed values.
- Date-dependent data is generated relative to `today_ist()`, and the README says that it
  drifts and how to refresh it (`--reset`).
- Use **fictional** company names. Never attribute made-up figures to real organisations.
- Idempotent: running it twice must not duplicate rows. Either truncate the service's own
  tables first (with a `--reset` flag) or upsert on a natural key.
- Realistic distributions, not uniform noise. For example, vehicle policies are ~60 % active,
  ~15 % expiring within 30 days, ~15 % expired, ~10 % uninsured. Premiums scale with sum
  insured, age and vehicle IDV.
- Valid formats: registration numbers `^[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}$` using real state codes
  (MH, KA, DL, TN, UP…); Indian mobile numbers starting 6–9; PIN codes with 6 digits.
- Money in integer paise.
- Demo users all have password `Password@123`. Print the demo logins at the end of the seed run.
- Run with: `.\.venv\Scripts\python.exe -m app.seed [--reset]` from the service folder.
- `scripts/seed-all.ps1` calls every service's seed in dependency order:
  auth → catalogue → vehicle-status → order/payment → notification.

## Sample policy PDFs (policy analyzer)
`services/policy-analyzer-service/app/samples/` (`build.py` + `wording.py`) builds health
and motor policy wordings with `reportlab` (`invariant=True`, so the bytes are identical on
every build). Add a clause by adding phrasings to `wording.py` and a `Clause(...)` to a
`SampleSpec`, then run `python -m app.samples.evaluate`.
Each PDF must:
- look like a real wording: cover page, definitions, coverage, exclusions, claims procedure, schedule;
- hide important clauses in long paragraphs (30-day initial waiting period, 2–4 year PED waiting,
  20 % co-pay for age 60+, room rent capped at 1 % of sum insured, cataract sub-limit,
  50 % depreciation on plastic parts, ₹1,000 compulsory deductible, claim intimation within 24/48 hours, etc.);
- vary between files so that some clauses are missing and the analyzer output differs;
- have a matching `*.expected.json` listing the clauses that are really present. Tests use these
  files to measure the analyzer's precision and recall.
