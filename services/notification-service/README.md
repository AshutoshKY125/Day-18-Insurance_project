# notification-service (Flask, port 8008)

Renders and "sends" emails for the other services. In local mode every email is written
as a standard **`.eml` file** to `outbox/` (open it with Outlook or any mail app) and
stored in the database, so users can read it in their in-app inbox.

## Endpoints (Flask: no `/docs`, so this table is the documentation)

| Method | Path | Who | Purpose |
|--------|------|-----|---------|
| POST | `/api/v1/internal/notifications` | services (internal key) | Send a templated email. **202** new / **200** same `dedupe_key` (not sent twice) |
| GET | `/api/v1/notifications` | user (gateway) | My inbox (subject + preview) |
| GET | `/api/v1/notifications/{id}` | owner | One message with full text |
| GET | `/health`, `/ready` | none | Probes |

Request body:
```json
{"template": "policy_issued", "channel": "email", "dedupe_key": "policy_issued:<order id>",
 "user_id": 7, "to": {"email": "asha@example.in", "name": "Asha Rao"},
 "data": {"policy_number": "IW/HLT/2026/000001", "amount_paise": 2327602, "...": "..."}}
```

## Templates (`app/templates/email/`)

`welcome`, `policy_issued`, `payment_receipt`, `payment_failed`, `order_cancelled`,
`refund_processed`. Each has a `.txt.j2` and an `.html.j2` (both are sent, as a MIME
multipart/alternative message). Jinja2 runs with:

- `StrictUndefined`: missing data is a 422 `TEMPLATE_DATA_MISSING`, never a blank "Dear ,";
- HTML-only autoescaping: `<script>` in a name is shown, not executed;
- an `inr` filter: callers send paise, and templates show `₹23,276.02`.

Who sends what: auth (`welcome`), order (`policy_issued`, `payment_failed`,
`order_cancelled`, `refund_processed`), payment (`payment_receipt`). Every call goes through
`insurewise_common.notifications.NotificationClient`, which never raises
(fire-and-forget).

## Run and test (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m flask --app app.main run --port 8008 --debug
.\.venv\Scripts\python.exe -m pytest -q --cov=app
```
