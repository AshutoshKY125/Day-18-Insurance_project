# 0010 — Synchronous PDF analysis with a concurrency gate; documents never stored

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
Analysing a policy PDF is CPU-bound (parsing plus rule matching). Typical documents take
0.1–2 s, and large ones longer. Two designs are common:

1. **Synchronous:** the upload request waits and returns the report.
2. **Asynchronous job:** the upload returns `202 Accepted` with a job id, a worker pool
   (Celery/RQ + Redis) processes it, and the client polls or gets a notification.

Uploaded policies also contain personal data (names, addresses, medical history).

## Decision
- **Synchronous** analysis inside the request, run in FastAPI's thread pool (`def` endpoint).
- A process-wide **concurrency gate** (`threading.BoundedSemaphore`, default 4). A request
  waits up to 5 s for a slot, then gets `503 ANALYZER_BUSY` with `Retry-After`. This is
  **backpressure**: under load, the service sheds work quickly instead of slowing everyone down.
- The gateway gives the analyzer upstream a 30 s read timeout and its own `upload` rate-limit
  bucket for POST (10/min per IP).
- The PDF bytes are **never persisted**. Only logged-in users' reports are saved (findings,
  short quotes, SHA-256 fingerprint), addressed by random UUID, owner-only, and deletable.

## Consequences
- Simple: no broker, no workers, no polling UI. A good fit for documents of seconds-scale size.
- Python threads share one GIL, so true parallel CPU work is limited per process. Scale
  out with more processes/containers (the gate is per process). If analysis grows (OCR,
  ML), move to option 2. The `analyse()` function is already pure and can be called by a worker.
- Without the PDF we cannot re-run a newer ruleset on old uploads. Each report records its
  `ruleset_version` instead. This is accepted for privacy.
