# 0019 — Blob storage for kept policy PDFs and issued policy documents

- **Status:** Accepted (implemented)
- **Date:** 2026-12-02

## Context
Two features need to keep files:

1. **Policy analyzer.** Logged-in users want to download the PDF they analysed again from
   their history. Until now the analyzer stored only the report and a SHA-256 fingerprint,
   never the document (privacy by design).
2. **Order service.** Customers should be able to download a policy certificate (PDF) for
   every issued policy, from the website and from the back office.

Files do not belong in the services' databases (big rows, slow backups, Postgres and SQLite
treat blobs differently). The owner has an Azure Blob Storage account, and the project is
built to be Azure-ready (ADR 0016).

## Decision
1. **One small interface, `insurewise_common.blob.BlobStore`** (`put`, `get`, `delete`) with
   three implementations: `AzureBlobStore` (official `azure-storage-blob` SDK), Azurite
   (the same adapter, pointed at the emulator) and `InMemoryBlobStore` (tests). Services
   depend only on the interface; any outage surfaces as one exception, `BlobStoreError`.
2. **Configuration is one connection string**, `AZURE_STORAGE_CONNECTION_STRING`:
   * `UseDevelopmentStorage=true` (default): the local **Azurite** emulator, which
     `run-all.ps1` starts (installed by `setup.ps1` in `scripts/azurite/`);
   * the storage account's connection string: real Azure;
   * empty: storage switched off.
   Docker runs an `azurite` container; `DOCKER_AZURE_STORAGE_CONNECTION_STRING` switches the
   containers to real Azure.
3. **One private container per use:** `policy-uploads` (analyzer) and `policy-documents`
   (orders), created on first write. Files are only ever served through our own
   authenticated APIs (owner check, `Cache-Control: private, no-store`), never through public
   or SAS URLs, so the frontend still talks only to the gateway.
4. **Analyzer: opt-in.** The PDF is kept only when a logged-in user ticks "keep a copy"
   (`keep_original=true`); guests' PDFs are never stored. Deleting the report deletes the
   PDF **first**; if storage is down the answer is 503 and the report stays, so erasure can
   be retried and never leaves an orphan file.
5. **Orders: created on first download.** The certificate is rendered with `reportlab`
   from the order's data when first requested, stored, and served from storage afterwards.
   Issuing a policy (inside the payment webhook) does not depend on storage or rendering.
6. **Storage is an enrichment (CLAUDE.md §4 rule 4a).** If it is off or down, analyses are
   still saved (`original_kept: false`, and the page says so) and certificates are rendered
   on the fly. Only downloading or erasing a kept PDF needs storage, and answers 503.

## Alternatives considered
- **Store files in the database (BLOB column):** no new dependency, but bloats backups and
  differs between SQLite and Postgres.
- **Local folder (like the notification outbox):** simplest, but not shared between
  containers or replicas and not what production would use.
- **SAS download links straight from Azure:** offloads bandwidth, but the browser would talk
  to a second host, links can leak while valid, and Azurite links differ between Docker and
  local runs. Worth revisiting for large files.
- **Generate the certificate at issue time:** the document would exist earlier, but a
  storage or rendering problem could then interfere with the money flow.

## Consequences
- New runtime dependencies: `azure-storage-blob` (analyzer, order) and `reportlab` (order,
  previously an analyzer dev-only dependency). The shared library gains a `[blob]` extra.
- Local runs need Node.js for Azurite (already needed for the frontend).
- A kept PDF is personal data: it is deleted with its report, and `data/azurite/` is
  git-ignored.
- A certificate is cached once created; if certificate wording changes, delete the
  `policy-documents` container (or its blobs) to regenerate them.
