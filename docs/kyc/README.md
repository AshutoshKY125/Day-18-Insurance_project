# e-KYC: ID + live selfie, verified with gpt-4.1 Vision

Before a policy can be issued, Indian insurers must verify who the customer is (IRDAI KYC
rules). InsureWise does it online in about three minutes: the customer enters their details,
photographs their ID and takes a **live webcam selfie while making a random gesture**.
**kyc-service** stores the images privately in **Azure Blob Storage**, hands them to the
**gpt-4.1 vision** model through **10-minute temporary links**, and gets back structured JSON:
the fields printed on the ID, glare/blur, signs of tampering, a face comparison and the
gesture it sees. **Code** then cross-checks everything against what the customer typed and
decides: **verified**, **rejected** (with a reason the customer can fix) or **manual review** by
a person. Every step is written to an append-only **audit log**.

![e-KYC architecture](images/architecture.png)

*Source: `images/architecture.html`. Re-render (PowerShell, from the repo root):*

```powershell
& "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe" --headless --disable-gpu --hide-scrollbars --force-device-scale-factor=1.5 --window-size=1600,620 --screenshot="$PWD\docs\kyc\images\architecture.png" "$PWD\docs\kyc\images\architecture.html"
```

---

## 1. The customer's wizard (`/kyc`, account menu → *Identity (KYC)*)

| Step | What happens |
|------|--------------|
| **1. Your details** | Name (as on the ID), date of birth, gender, mobile, address, city, state, PIN code, ID type (Aadhaar, PAN, driving licence, passport, voter ID) and number, and **consent**. The number's shape is checked per ID type. **Only the last four characters are stored** (`XXXXXXXX5204`) plus a keyed hash (HMAC) to spot one ID used on several accounts; a full Aadhaar number is never kept (UIDAI masking rule). |
| **2. ID document** | A photo of the front of the ID (JPEG/PNG/WebP, max 8 MB; phones open the back camera). |
| **3. Live selfie** | The server picks a **random gesture** (V sign, three fingers, thumbs-up, open palm, touch your left ear), valid for 5 minutes. The browser opens the camera (`getUserMedia`), shows a mirrored preview, and **Take photo** grabs a frame into a JPEG. Retake as often as needed. |
| **4. Review and submit** | A summary and any photo-quality warnings; **Submit** → *Checking your documents*, then the result. A rejection lists plain reasons and offers **Start again**. |

| Step 1: details | Step 2: ID | Step 3: random gesture |
|---|---|---|
| ![Details](images/01-step1-details.jpg) | ![ID](images/02-step2-id.jpg) | ![Gesture](images/03-step3-gesture.jpg) |

*The test server has no camera, so step 3 shows the "Camera not available" message; on a
laptop or phone the live preview and **Take photo** appear there.*

## 2. How a verification works

1. **Clean every image** (`services/images.py`, Pillow): the file must decode as a real
   image; it is **re-encoded as JPEG**, which drops EXIF metadata (camera, time, **GPS
   location**), and resized to at most 1600 px. Three local measurements give instant feedback:
   brightness, **glare** (share of burnt-out pixels) and **sharpness** (edge variance).
2. **Store privately**: blob container `kyc-documents`, `kyc/<application>/id_front.jpg` and
   `selfie.jpg`. Images are only ever served through the authenticated admin API
   (`Cache-Control: private, no-store`).
3. **Temporary links for the model** (`BlobStore.temporary_url`): a **read-only SAS URL that
   expires in 10 minutes** per image. The container stays private; the link is useless
   afterwards. With the local Azurite emulator (which Azure cannot reach) the images are sent
   inline as base64 instead; the admin page shows which mode was used.
4. **One gpt-4.1 vision call** (`services/verification.py`), strict JSON schema, temperature 0.
   The model **reports**, it does not decide:
   * the ID: detected type, name, date of birth, gender, number, address, expiry, has a photo,
     glare/blur (none / minor / severe), tampering signs, screen-or-photocopy;
   * the face: `match / no_match / uncertain / unable` + similarity 0-100, for document
     verification only (it is told not to identify the person);
   * liveness: **the gesture it sees, chosen from a fixed list. It is not told which gesture
     was requested** (a model that knows the answer tends to "see" it), and whether exactly one
     live person is in the frame (drawings, masks, printed photos and screens are not).
5. **Checks and decision** (`domain/decision.py`, plain code):

| Check | Fail (→ rejected, customer can retry) | Warn (→ manual review) |
|-------|---------------------------------------|------------------------|
| Age | under 18 | |
| Document type | other document / unreadable | |
| ID has a photo | no face on the ID | |
| Name | < 60% similar | 60-85% similar, or unreadable |
| Date of birth | different (ISO and day-first formats understood) | unreadable |
| ID number | last 4 differ | unreadable |
| Expiry (licence, passport) | expired | unreadable |
| Image quality | severe glare or blur | minor, or local metrics (dark, bright, glare, blurry) |
| Tampering / photocopy | | any sign reported |
| Face | | anything but a confident match (≥ 70) |
| Gesture | | seen ≠ requested |
| Real person | | not exactly one live person |
| Duplicate ID | | same ID number on another account |

   **Objective** problems reject at once; **judgement calls** go to a person. In particular a
   model is never allowed to reject someone because it thinks two faces differ. Risk score =
   35 × fails + 12 × warnings (max 100). No model configured, a refusal, a timeout or any
   error → manual review, never a stuck application.

## 3. The reviewer (`/admin/kyc`, admin role)

The queue shows each application's face result, gesture match, risk score and status, with
counts of manual reviews and automatic outcomes. The review page shows the **ID and selfie side
by side** (loaded with the admin's token), the model's notes, the **checks table**, an
**entered vs read from the ID** comparison, the **audit log**, and **VERIFY / REJECT** with a
required note (confirmed, final) or **Run the AI check again**.

| Queue | ID and selfie side by side |
|---|---|
| ![Queue](images/04-admin-queue.jpg) | ![Review](images/05-admin-review.jpg) |

| Checks | Audit log (customer → system → ai → admin) |
|---|---|
| ![Checks](images/06-admin-checks.jpg) | ![Audit](images/07-audit-log.jpg) |

## 4. API (through the gateway, `/api/v1`)

| Method | Path | Who | Purpose |
|--------|------|-----|---------|
| GET | `/kyc/requirements` | user | ID types (with examples), limits |
| GET | `/kyc/me` | user | My latest application (404 `KYC_NOT_STARTED`) |
| POST | `/kyc/applications` | user | Step 1: details + consent → draft (409 `KYC_EXISTS`) |
| GET / DELETE | `/kyc/applications/{id}` | owner | One application · delete a draft and its images |
| POST | `/kyc/applications/{id}/id-document` | owner | Step 2: `file`, `side` front/back |
| POST | `/kyc/applications/{id}/challenge` | owner | Step 3a: new random gesture (5 min) |
| POST | `/kyc/applications/{id}/selfie` | owner | Step 3b: `file`, `challenge_code` (422 `CHALLENGE_INVALID/EXPIRED`) |
| POST | `/kyc/applications/{id}/submit` | owner | Step 4 → 202, verification in the background |
| GET | `/kyc/admin/stats` · `/kyc/admin/applications` | admin | KPIs · queue (`?status=&q=&page=`) |
| GET | `/kyc/admin/applications/{id}` | admin | Review data (checks, model output, audit) |
| GET | `/kyc/admin/applications/{id}/images/{kind}` | admin | `id_front`, `id_back`, `selfie` |
| POST | `/kyc/admin/applications/{id}/review` | admin | `{decision: verify|reject, note}` (manual review only) |
| POST | `/kyc/admin/applications/{id}/reverify` | admin | Run the model again |

## 5. Fake data and the test runs

Real faces are personal data and the project uses synthetic data only, so
`services/kyc-service/app/samples/` **draws** fictional ID cards (marked SAMPLE, no real emblem)
and cartoon selfies with hand gestures. Each scenario plants one problem:

| | ID card | Selfie |
|---|---|---|
| Sample | ![Tampered licence (K3)](images/sample-id-k3.jpg) | ![Selfie with a V sign (K1)](images/sample-selfie-k1.jpg) |

```powershell
.\scripts\seed-kyc.ps1               # six applications through the gateway, by six demo customers
.\scripts\seed-kyc.ps1 -FilesOnly    # only write the images to data\sample-kyc\<key>\
```

**Test 1 (mid-point, live gpt-4.1)** found three real problems, all fixed:

| Problem seen | Fix |
|--------------|-----|
| K5 (wrong gesture) was auto-verified: the prompt named the requested gesture and the model agreed | Blind check: the model picks the gesture it sees from a list; code compares |
| K3's date of birth came back as `12/05/1980`, so the check could not compare it | Day-first date formats are parsed in code |
| The model called drawn avatars "real persons" | Prompt: drawings, cartoons, masks, prints and screens are not live people |

**Test 2 (final, live)**: images went to the model as SAS links; outcomes:

| Key | Planted problem | Result | Why |
|-----|-----------------|--------|-----|
| K1 | none (drawn avatar) | manual review | not a real person (correct for a cartoon); every document check passed |
| K2 | DOB on PAN differs | **rejected** | "The date of birth you entered does not match your ID." |
| K3 | pasted photo, red name, glare | **rejected** | glare made the DOB unreadable/misread; customer asked to retake |
| K4 | different person | manual review → **rejected by the officer** | face `no_match` (0/100) |
| K5 | wrong gesture | manual review | asked thumbs-up, model saw open palm |
| K6 | expired licence | **rejected** | "Your ID has expired." |

Also passing: `test-all.ps1` (all 13 Python components and the frontend: 175 frontend tests,
15 kyc-service tests) and `smoke-test.ps1` with four new e-KYC checks.

**Not exercised here:** a real webcam (the server has none) and the fully automatic
*verified* path with a real face (the drawn samples cannot pass the real-person check, by
design). Both are covered by unit tests with a fake model; try them yourself with your own
camera and ID on your machine.

## 6. Configuration

| Setting (repo-root `.env`) | Purpose |
|----------------------------|---------|
| `AZURE_STORAGE_CONNECTION_STRING` | Images (container `kyc-documents`) when no KYC-only account is set |
| `KYC_AZURE_STORAGE_CONNECTION_STRING` | **Optional**: a separate storage account just for identity images |
| `AZURE_FOUNDRY_ENDPOINT` / `_API_KEY` / `_MODEL` | The gpt-4.1 deployment (vision capable). Empty = everything goes to manual review |
| `KYC_DB_PASSWORD` | Docker only (PostgreSQL role `kyc`) |

## 7. Limits and next steps

* Gesture + one still photo is **basic** liveness: it stops old photos and casual replays, not
  deep fakes or masks. Production systems add video/motion checks or a certified liveness SDK.
* Face comparison by a general model is for assisting a reviewer, not biometric matching; the
  rules never auto-reject on it. A dedicated face-verification service would be the upgrade.
* No OCR fallback, no DigiLocker / Aadhaar OTP integration, no retention job yet (images should
  be deleted after a set period once verified; the delete path exists for drafts).
* Background tasks run in the web process (same trade-off and recovery sweep as claims).
