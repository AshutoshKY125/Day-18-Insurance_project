# Phase 15 — File storage: Azure Blob Storage and Azurite

**You will learn:** what blob (object) storage is and why files don't belong in a database;
containers, blobs and connection strings; the Azurite emulator; hiding a cloud SDK behind a
small interface (a "port"); storage as an optional dependency that degrades gracefully;
opt-in retention and the right to erasure; lazily generated, cached documents; serving files
through your own API; `Content-Disposition` and its non-English file names; why a browser
hides some response headers across origins (CORS `expose_headers`); saving a downloaded file
in the browser with an object URL.

**Prerequisites:** [Chapter 01](01-foundations.md) (config, `.env`), [Chapter 02](02-auth-and-gateway.md)
(gateway, CORS), [Chapter 04](04-policy-analyzer.md) (uploads, privacy), [Chapter 05](05-coverage-advisor.md)
(graceful degradation), [Chapter 06](06-orders-payments-notifications.md) (orders, webhooks),
[Chapter 07](07-frontend.md) (the API client), [Chapter 08](08-docker.md) (Compose).

**Files covered:** `libs/insurewise-common/src/insurewise_common/blob.py`,
`insurewise_common/headers.py` (`attachment_disposition`), `libs/insurewise-common/pyproject.toml`
(`[blob]` extra), the analyzer's `config.py`, `models.py`, `schemas.py`, `api/deps.py`,
`api/v1/analyzer.py`, `services/analysis.py` and its new migration, order-service's
`config.py`, `api/deps.py`, `api/v1/orders.py`, `api/v1/admin.py`, `services/documents.py`,
the gateway's CORS setting, `frontend/src/api/client.js`, `utils/download.js`,
`components/DownloadButton.jsx`, the decoder, report, history, order and admin order pages,
`scripts/azurite/package.json`, `scripts/_common.ps1`, `setup.ps1`, `run-all.ps1`,
`stop-all.ps1`, `status.ps1`, `docker-compose.yml`, `.env.example`,
`docs/adr/0019-blob-storage-for-documents.md`.

---

## The big picture

```mermaid
flowchart LR
    B([Browser]) -->|GET .../original<br/>GET .../document| GW[api-gateway]
    GW --> AN[policy-analyzer]
    GW --> OR[order-service]
    AN -->|BlobStore| ST[(Blob storage<br/>Azure or Azurite)]
    OR -->|BlobStore| ST
    AN --> ADB[(analyzer.db<br/>report + blob name)]
    OR --> ODB[(order.db)]
```

Two features keep files:

| Feature | Container | Blob name | When it is written | When it is deleted |
|---------|-----------|-----------|--------------------|--------------------|
| Kept policy PDF (decoder) | `policy-uploads` | `analyses/<report id>.pdf` | on upload, only if a logged-in user ticked *keep a copy* | with its report |
| Policy certificate (orders) | `policy-documents` | `policies/<order id>.pdf` | on the first download | never (regenerated if deleted) |

---

## Primer: what is blob storage?

A **blob** ("binary large object") is just a file: bytes plus a little metadata (content
type, size). **Blob storage** (Azure Blob Storage, Amazon S3, Google Cloud Storage) keeps
huge numbers of them cheaply and durably, and you reach them over HTTPS by name.

* A **storage account** is your space in Azure. It has two **access keys**.
* A **container** is a folder-like group of blobs inside the account. It can be private
  (only callers with a key) or public. Ours are private.
* A **blob name** can contain `/`, so `analyses/1234.pdf` *looks* like a folder path, but
  storage is flat: the "folder" is just part of the name.
* A **connection string** bundles everything a client needs in one line:
  `DefaultEndpointsProtocol=https;AccountName=...;AccountKey=...;EndpointSuffix=core.windows.net`.
  That is why the guide asks only for the connection string: it already contains the key.

**Why not keep files in the database?** A 10 MB PDF in a table row makes every backup,
copy and query slower, and SQLite and PostgreSQL store large values differently. Databases
are best at small, structured, searchable rows; blob storage is best at files. The usual
pattern, used here, is: the **file** goes to blob storage and the **database row** stores the
blob's name (`analyses.original_blob`).

## Primer: Azurite

**Azurite** is Microsoft's open-source emulator of Azure Storage. It speaks the same HTTP API
on `127.0.0.1:10000`, so the same SDK code works unchanged. It uses a fixed, publicly
documented development account (`devstoreaccount1`) and key. The SDK understands the
shortcut connection string `UseDevelopmentStorage=true`, which means "Azurite on this
computer". Inside Docker the hostname is `azurite`, not `127.0.0.1`, so compose passes the
long form with `BlobEndpoint=http://azurite:10000/devstoreaccount1`.

Because that key is public, putting it in `docker-compose.yml` is not a leak. Your real
storage account's connection string, in contrast, lives only in your `.env`.

---

## `insurewise_common/blob.py`: one small interface

```python
class BlobStore(Protocol):
    def put(self, name: str, data: bytes, content_type: str) -> None: ...
    def get(self, name: str) -> bytes | None: ...
    def delete(self, name: str) -> None: ...
```

**Why an interface (a "port")?** The services need three operations, not the whole Azure
SDK. Depending on this small `Protocol` means:

* tests use `InMemoryBlobStore` (a dictionary) and need no emulator, exactly like `respx`
  replaces HTTP upstreams (CLAUDE.md §7: tests must not need other services);
* swapping Azure for S3 would mean one new adapter class, no service changes;
* every failure is ONE exception type, `BlobStoreError`, so callers write one `except`.

Walk-through of the parts that are not self-evident:

* **`check_name`** rejects names with `..`, a leading `/` or odd characters. Our names are
  always built from our own UUIDs, never from the uploaded file name (CLAUDE.md §7 security),
  so this is defence in depth.
* **`InMemoryBlobStore(fail=True)`** simulates an outage, which lets tests prove the
  graceful-degradation paths.
* **`AzureBlobStore.from_connection_string`** passes `connection_timeout`, `read_timeout` and
  `retry_total`: never call a dependency without a timeout, and keep SDK retries short so a
  request never hangs.
* **`_ensure_container`** creates the container on the first write and ignores
  `ResourceExistsError`. A fresh Azurite or a fresh storage account then needs no manual setup.
* **`get`** maps `ResourceNotFoundError` to `None` ("no such file" is an answer, not a
  failure) and every other `AzureError` (network refused, timeout, auth) to `BlobStoreError`.
* **Lazy imports.** `from azure.storage.blob import ...` happens inside the methods, so the
  shared library can be imported by services that never installed the `[blob]` extra.
* **`build_blob_store("")` returns `None`:** an empty connection string means "storage off".

## The analyzer: opt-in copies and erasure

The upload form gains `keep_original` (default `false`). The router passes the bytes to
`service.save(..., original=data if keep_original else None, store=store)` **only for a
logged-in user**: a guest's PDF is analysed in memory and discarded, as before.

```python
db.flush()  # generates public_id
if original is not None and store is not None:
    name = _original_blob_name(row.public_id)
    try:
        store.put(name, original, PDF_CONTENT_TYPE)
        row.original_blob = name
    except BlobStoreError:
        logger.warning("original not kept: storage unavailable", exc_info=True)
```

* `flush()` makes the database assign the report's UUID, which becomes the blob name.
* If storage is down, the **report is still saved** and comes back with
  `original_kept: false`; the page then says *"a copy of the PDF could not be kept right
  now"*. This is CLAUDE.md §4 rule 4a: an enrichment must not break the core feature.

**Erasure order matters.** `delete_for_user` deletes the **blob first, then the row**:

| Order | If storage is down... |
|-------|-----------------------|
| row first, then blob | the row is gone, the PDF stays forever, and nothing points to it any more (an orphan holding personal data) |
| **blob first, then row** (ours) | we answer 503 `STORAGE_UNAVAILABLE`, the report stays, and the user can simply try again |

The download endpoint `GET /analyses/{id}/original` uses the same owner check as the report
(another user gets 404, never 403, so the report's existence is not revealed) and answers
with `Cache-Control: private, no-store` so no shared cache keeps someone's policy.

The migration `..._add_original_blob_to_analyses.py` adds one nullable column. Old reports
simply have `NULL` (no copy kept).

## order-service: certificates created on first download

`app/services/documents.py` renders a one-page certificate with `reportlab` (the same library
the analyzer uses for its sample PDFs): policy number, order reference, insurer, plan,
policyholder, cover period, vehicle or nominee, free-look date and the premium lines
including GST. A notice says it is a demo, not a real policy.

**Why not create it when the policy is issued?** Issuing happens inside the payment
webhook, part of the money flow (Chapter 06). Rendering and uploading there would add two
new ways for that critical path to be slow or fail. Creating the document **lazily**, on
the first download, keeps the money flow untouched:

```text
GET /orders/{id}/document
  status != issued          -> 409 POLICY_NOT_ISSUED
  stored copy exists        -> return it
  otherwise                 -> render, try to store, return it
  storage off or failing    -> render and return it (logged)
```

`render()` passes `invariant=True` to reportlab, which leaves out the creation timestamp,
so the same order always produces the same bytes (a test checks this). The download name
replaces `/` in `IW/HLT/2026/000042` with `-`, because `/` is not allowed in file names.

Admins get the same document at `GET /orders/admin/orders/{id}/document`; the admin router's
role check (gateway `AuthMode.ADMIN` plus `require_admin`) protects it.

## Downloads in HTTP: `Content-Disposition`

```text
Content-Type: application/pdf
Content-Disposition: attachment; filename="IW-HLT-2026-000042.pdf"; filename*=UTF-8''IW-HLT-2026-000042.pdf
```

`attachment` tells the browser to save the file instead of showing it; `filename` suggests
a name. HTTP headers are Latin-1, so a Hindi file name such as `पॉलिसी.pdf` cannot go into
`filename="..."` (the server would crash encoding it). `attachment_disposition()` in
`insurewise_common/headers.py` therefore sends an ASCII fallback plus the exact name,
percent-encoded, in `filename*` (RFC 6266 / RFC 5987), which browsers prefer.

## The gateway: exposing a header across origins

The frontend (`localhost:5173`) and the gateway (`localhost:8000`) are different
**origins**. For cross-origin responses, JavaScript can read only a few "safe" headers
(`Content-Type` and a handful of others) unless the server lists more in
`Access-Control-Expose-Headers`. Without it, `response.headers.get('Content-Disposition')`
returns `null` and every download is called `download`. The gateway's CORS middleware now
exposes `Content-Disposition` (it already exposed `X-Request-ID` and `Retry-After`). The
live check in this phase found exactly this bug; `test_pdf_download_name_is_readable_cross_origin`
now pins it.

## The frontend

* **`api/client.js`** gains `responseType: 'file'`. A successful response resolves to
  `{ blob, fileName }`; a failed one still goes through the normal JSON error handling, so a
  409 or 503 becomes the usual `ApiError`. `fileNameFrom()` prefers `filename*`.
* **Why not a plain `<a href>` link?** The access token lives in memory and is sent in the
  `Authorization` header (ADR 0013). A link cannot send headers, and putting the token in the
  URL would leak it into history and logs. So the file is fetched like any API call.
* **`utils/download.js` (`saveFile`)** turns the Blob into a temporary **object URL**
  (`blob:http://localhost:5173/...`), clicks a hidden `<a download>`, then revokes the URL
  after 30 seconds (revoking immediately can cancel the download in some browsers).
* **`DownloadButton`** owns the busy state and the error message, so pages only say what to
  download: `<DownloadButton download={() => downloadPolicyDocument(o.id)}>`.
* The decoder shows the *keep a copy* checkbox **only to logged-in users**; *My saved
  reports* shows a **PDF kept** badge.

## Local runs and Docker

* `scripts/azurite/package.json` pins `azurite` 3.37.0. `setup.ps1` runs `npm install` there.
* `run-all.ps1` starts Azurite in its own window (`azurite :10000`) **only when**
  `AZURE_STORAGE_CONNECTION_STRING` points at it (`Test-UsesAzurite` in `_common.ps1`). With
  a real Azure string, nothing extra starts. `stop-all.ps1` also frees port 10000, and
  `status.ps1` shows an Azurite row. Files live in `data/azurite/` (git-ignored).
* `docker-compose.yml` adds an `azurite` service with a named volume `blobdata`, and a YAML
  anchor `x-blob-env` that gives the analyzer and order-service their connection string.
  `<<: [*common-env, *blob-env]` merges two anchors into one `environment` block.
* `.env.example` adds `AZURE_STORAGE_CONNECTION_STRING=UseDevelopmentStorage=true` and
  `DOCKER_AZURE_STORAGE_CONNECTION_STRING=` (empty = Azurite container). `Update-RootEnv`
  appends them to an existing `.env` without touching your other values.

## Alternatives that were considered

| Option | Why not (for now) |
|--------|-------------------|
| Files in the database | slow backups, different behaviour in SQLite and Postgres |
| A local folder | not shared between containers or replicas; not what production uses |
| SAS links straight to Azure | a second host for the browser; links can leak while valid; Azurite links differ between Docker and local runs |
| Certificate at issue time | would put rendering and storage inside the money flow |
| Always keep uploaded PDFs | collects personal data nobody asked us to keep |

## Run and check it yourself

```powershell
.\scripts\setup.ps1          # installs Azurite (scripts\azurite) and adds the new .env keys
.\scripts\run-all.ps1        # starts azurite :10000 plus every service
.\scripts\status.ps1         # last row: azurite (blob storage) UP

# the tests (no Azurite needed)
cd libs\insurewise-common; .\.venv\Scripts\python.exe -m pytest -q tests\test_blob.py; cd ..\..
cd services\policy-analyzer-service; .\.venv\Scripts\python.exe -m pytest -q tests\integration; cd ..\..
cd services\order-service; .\.venv\Scripts\python.exe -m pytest -q tests\integration\test_documents.py; cd ..\..
```

Then follow `docs/getting-started.md` section 6.14 in the browser, and to switch to your own
storage account, paste its connection string into `.env` and restart.
