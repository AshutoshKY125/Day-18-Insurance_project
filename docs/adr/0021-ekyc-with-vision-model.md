# 0021 — e-KYC: vision model reports, code decides, people review doubts

- **Status:** Accepted (implemented)
- **Date:** 2026-12-03

## Context
The owner wants an AI-powered e-KYC onboarding: a React wizard for personal details, an ID
upload and a live webcam selfie with a random liveness prompt; FastAPI stores the files in Azure
Blob Storage and gives temporary links to gpt-4.1 Vision, which extracts the ID data, checks for
tampering and glare, cross-validates the details and compares the selfie with the ID photo;
results, audit logs and status in PostgreSQL, run with Docker Compose.

Identity data is the most sensitive data the platform holds (Aadhaar rules, DPDP Act), and a
vision model can misread fields, be fooled, or be biased in face comparison.

## Decision
1. **New service `kyc-service`** (FastAPI, port 8011, own database `kyc`; SQLite locally,
   PostgreSQL in Docker). Gateway: `/api/v1/kyc` (login), `/api/v1/kyc/admin` (admin role).
2. **Minimal identity data**: ID numbers are stored masked (last 4) plus an HMAC for duplicate
   detection; never the full number. Images are re-encoded with **Pillow** (new dependency),
   which strips EXIF/GPS, and stored in a private container (`kyc-documents`), optionally in a
   separate storage account (`KYC_AZURE_STORAGE_CONNECTION_STRING`).
3. **Temporary links**: `BlobStore.temporary_url` creates a read-only SAS URL valid for 10
   minutes per image for the model; with Azurite (unreachable from Azure) images go inline
   as base64.
4. **The model reports, code decides.** One vision call with a strict JSON schema returns
   observations only. Cross-validation and the decision are deterministic code: objective
   failures reject (customer can retry), judgement calls (face, gesture, real person,
   tampering, duplicates) go to **manual review**; all passes verify automatically.
5. **Blind liveness check**: the server picks a random gesture; the model is NOT told which one
   and reports the gesture it sees from a fixed list; code compares. (Test 1 showed a model that
   is told the expected gesture confirms it even when it is absent.)
6. **Append-only audit log** of every action (customer, system, ai, admin) with timestamps.
7. Same patterns as claims (ADR 0020): background task + start-up recovery, state transition
   table, optimistic locking, model failure → a person decides.

## Alternatives considered
- **Let the model decide (approve/reject) directly:** simpler, but unexplainable and it would
  reject people on a face guess. Rejected.
- **Azure AI Face API / Document Intelligence:** purpose-built and more accurate (Face API
  verification and liveness need Microsoft's limited-access approval). Planned as adapters
  behind the same checks; gpt-4.1 keeps the stack to one AI resource for now.
- **Public blob URLs or long-lived SAS:** simpler for the model, but anyone with the link could
  see someone's ID. 10-minute read-only links limit the exposure.
- **Store images in the database:** see ADR 0019 (size, backups).
- **Video liveness:** stronger against replays, much heavier for a learning project; documented
  as the next step.

## Consequences
- New dependency: `pillow` (kyc-service). New settings: `KYC_DB_PASSWORD`,
  `KYC_AZURE_STORAGE_CONNECTION_STRING` (optional).
- One gpt-4.1 vision call per submitted application (two or three images, "high" detail).
- Synthetic test data is drawn (no real faces), so the automatic *verified* path is exercised
  by unit tests with a fake model, and live only with a real person and ID.
