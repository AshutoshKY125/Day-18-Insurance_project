# Phase 17 — e-KYC: ID + live selfie with a vision model

**You will learn:** what KYC is and why insurers must do it; data minimisation for identity
data (masking, keyed hashes, EXIF); images in the browser (camera, canvas, Blob, object URLs);
image validation and quality metrics with Pillow; SAS links for private storage; multimodal
(vision) model calls with structured output; why a model should **report** and code should
**decide**; blind liveness checks; append-only audit logs.

**Prerequisites:** [Chapter 15](15-blob-storage.md) (blob storage), [Chapter 16](16-claims.md)
(structured outputs, background tasks, human in the loop), [Chapter 07](07-frontend.md).

**Files covered:** everything in `services/kyc-service/`, `BlobStore.temporary_url` in
`libs/insurewise-common/src/insurewise_common/blob.py`, gateway routes, frontend
`api/kyc.js`, the KYC part of `api/admin.js`, `components/WebcamCapture.jsx`, `AuthImage.jsx`,
pages `KycPage`, `AdminKycListPage`, `AdminKycPage`, `scripts/seed-kyc.ps1`, compose and
Postgres wiring, `docs/kyc/README.md`, ADR 0021.

---

## Primer: KYC

**Know Your Customer** means checking that a customer is who they claim to be before doing
business with them (anti-fraud and anti-money-laundering rules; IRDAI requires it for policies).
Classic KYC needs paper copies; **e-KYC** does it online: details, an officially valid document
(Aadhaar, PAN, driving licence, passport, voter ID) and a live photo that proves the person
holding the ID is present now.

## The flow

![e-KYC architecture](../kyc/images/architecture.png)

```mermaid
sequenceDiagram
    participant B as Browser (wizard)
    participant K as kyc-service
    participant S as Blob storage
    participant M as gpt-4.1 Vision
    B->>K: POST /applications (details, consent)
    B->>K: POST /id-document (image)
    K->>S: put kyc/{id}/id_front.jpg (cleaned)
    B->>K: POST /challenge
    K-->>B: "Show a thumbs-up" (random, 5 min)
    B->>K: POST /selfie (frame from the camera)
    B->>K: POST /submit (202)
    K->>S: SAS link per image (10 min, read-only)
    K->>M: images + strict JSON schema
    M-->>K: what it sees (fields, quality, face, gesture)
    K->>K: checks -> verified / review / rejected, audit
```

## Data minimisation (`domain/catalog.py`, `services/applications.py`)

* `normalise_id_number` + `id_number_valid`: the number must have the shape of its ID type
  (12 digits for Aadhaar, `ABCDE1234F` for PAN...) before anything is stored.
* `mask` keeps only the last four characters (`XXXXXXXX5204`). UIDAI rules forbid storing full
  Aadhaar numbers, and data you never store cannot leak.
* `id_hash` is an **HMAC** (a keyed hash) of the full number. The same ID always gives the same
  hash, so one ID used by several accounts is spotted (`duplicate_id` check); without the key
  the hash cannot be reversed or brute-forced from the small space of ID numbers.
* Consent is a `Literal[True]` field (as for claims) and its time is stored.

## Images (`services/images.py`)

### Primer: what is in a photo file

A JPEG holds pixels **and** metadata (**EXIF**): camera model, time, and often the **GPS
position** where it was taken, which for a selfie is usually someone's home. Re-encoding the
pixels into a new JPEG without copying EXIF removes it.

`clean()`: `Image.open` + `verify()` prove it is a real JPEG/PNG/WebP (the file name proves
nothing); `exif_transpose` applies the phone's rotation first; `convert("RGB")`, `thumbnail()`
to 1600 px, then `save(format="JPEG")` (no EXIF). `MAX_IMAGE_PIXELS` refuses decompression
bombs (a tiny file that decodes into billions of pixels). `measure()` computes three cheap
numbers: mean brightness, glare (share of pixels ≥ 250) and sharpness (variance of an edge
filter: blurry images have weak edges).

## The camera in the browser (`components/WebcamCapture.jsx`)

### Primer: getUserMedia, canvas and Blob

`navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user' } })` asks permission and
returns a live `MediaStream`; setting it as a `<video>`'s `srcObject` shows the preview (only
on `https` or `localhost`). To take a photo, draw the current video frame onto a `<canvas>` and
call `canvas.toBlob(cb, 'image/jpeg', 0.92)`: the Blob is uploaded like a file in `FormData`.
The preview is **mirrored with CSS** (people expect a mirror) but the canvas draws the real
frame, so text and gestures are not reversed. The effect's cleanup stops every track, so the
camera light goes off when the step ends. A refused permission (`NotAllowedError`) and a missing
camera get different plain messages.

`AuthImage.jsx` shows protected images to admins: fetch with the token (`responseType:
'file'`), `URL.createObjectURL(blob)` for the `<img>`, revoke on unmount.

## SAS links (`BlobStore.temporary_url`)

### Primer: Shared Access Signatures

A **SAS** is a query string signed with the storage account key that grants exactly what it
says (here `sp=r`: read one blob) until it expires (`se=`). Anyone with the link can use it, so
it is short-lived (10 minutes) and read-only; the container stays private. `generate_blob_sas`
needs the account key from the connection string. For Azurite the method returns `None`: an
Azure-hosted model cannot reach `127.0.0.1`, so `verification._image_urls` falls back to an
inline `data:image/jpeg;base64,...` URL and records which mode was used.

## The vision call (`services/verification.py`, `adapters/foundry.py`)

A chat message's `content` can be a list of parts: text and `image_url` parts. Each image is
preceded by a caption ("Image A: the FRONT of the ID"), so the model's answer can refer to them
unambiguously. The strict schema has three sections: `document`, `face`, `liveness`, plus a
summary. A `refusal` in the response (models may refuse some face tasks) is raised as an error,
which leads to manual review.

### Why the model reports and code decides

Test 1 is the lesson. When the prompt said which gesture was requested, the model reported it
as performed in an image that showed a different one: **told what to expect, it saw it**. Now
the model chooses the gesture it sees from a fixed list without knowing the request, and
`decision.run_checks` compares. The same idea runs through every check: the model extracts
(`date_of_birth`, `id_number`...) and code compares with what the customer typed, using
tolerant rules (`name_similarity` ignores word order and initials; `_date` reads `12/05/1980`
as well as ISO).

`decide()` maps the checks to an outcome:
* **fail** (objective, and the customer can fix it: wrong document, different DOB or ID number,
  expired, severe glare, under 18) → `rejected` with `customer_reason`s;
* **warn** (judgement: face, gesture, real person, tampering, photocopy, duplicate ID,
  unreadable field) → `manual_review`;
* else `verified`. The model is never allowed to reject someone over a face comparison.

## Audit log (`models.KycAuditEvent`)

Every step appends a row: who (`customer`, `system`, `ai`, `admin:<id>`), what, detail, when.
Rows are never updated. An auditor can replay exactly what happened and who decided.

## Fake data (`app/samples/`)

Real faces are personal data, so `art.py` **draws** cartoon avatars (skin, hair, glasses, face
shape), ID cards marked SAMPLE with no real emblem, and selfies with drawn hands for each
gesture. Scenarios plant one problem each. Because the avatars are drawings, a careful model
says "not a real person", which is correct and sends even the clean sample to review. That is
why the fully automatic path is tested with a fake model in `tests/`.

## Alternatives that were considered

| Option | Why not (for now) |
|--------|-------------------|
| Model decides | unexplainable; could reject on a biased face guess |
| Azure Face API / Document Intelligence | more accurate, but Face verification/liveness need limited-access approval; can be added as adapters |
| Public or long-lived links | anyone with the link could see an ID |
| Video liveness | stronger, much heavier |

## Run and check it yourself

```powershell
.\scripts\run-all.ps1
.\scripts\seed-kyc.ps1
cd services\kyc-service; .\.venv\Scripts\python.exe -m pytest -q; cd ..\..
.\scripts\smoke-test.ps1
```

Then follow `docs/getting-started.md` section 6.16, ideally with your own camera.
