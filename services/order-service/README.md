# order-service (FastAPI, port 8006)

Turns a quote into a policy: **order → payment → signed webhook → policy issued**. It owns
the purchase **state machine** and orchestrates catalogue (price), auth (buyer contact),
payment (money) and notification (emails).

## Lifecycle (`app/domain/state.py`)

```
pending_payment --payment_succeeded--> issued --free_look_refund--> refunded
pending_payment --payment_failed-----> payment_failed --retry_payment--> pending_payment
pending_payment / payment_failed --cancel--> cancelled
```
Every move is one row in `TRANSITIONS`. Anything else gives 409 `INVALID_ORDER_STATE`.
Each change is appended to the order's `history` (audit trail).

## Endpoints

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| POST | `/api/v1/orders` | user + **`Idempotency-Key` header** | Create an order (re-priced via catalogue) and start its payment. 201 new / 200 same key + body |
| GET | `/api/v1/orders` · `/{id}` | user (owner) | My orders · one order with history, `next_action`, `can_cancel` |
| GET | `/api/v1/orders/{id}/document` | owner | Policy certificate PDF of an **issued** policy (409 `POLICY_NOT_ISSUED` otherwise) |
| POST | `/api/v1/orders/{id}/payment` | owner | Start or retry the payment (new intent per attempt) |
| POST | `/api/v1/orders/{id}/cancel` | owner | Cancel before payment, or free-look cancel (30 days, health/term) with pro-rata refund |
| GET | `/api/v1/orders/admin/stats` | **admin** | Dashboard: orders by status, policies issued, premium paid/refunded/net, 7-day trend (IST days) |
| GET | `/api/v1/orders/admin/orders` · `/{id}` | **admin** | All customers' orders (`?status=&q=&page=`; `q` searches ref, policy no., buyer, product) · one order with buyer |
| GET | `/api/v1/orders/admin/orders/{id}/document` | **admin** | Any issued policy's certificate PDF |
| POST | `/api/v1/orders/admin/orders/{id}/cancel` | **admin** | Same rules as the customer's cancel (shared `cancel_order`); history notes "by an administrator" |
| POST | `/api/v1/internal/payment-events` | **HMAC signature** | Webhook from payment-service (never exposed by the gateway) |

Error codes: `IDEMPOTENCY_KEY_REUSED`, `AGE_MISMATCH`, `NOMINEE_REQUIRED`,
`VEHICLE_NUMBER_REQUIRED`, catalogue's own codes (`AGE_NOT_ELIGIBLE`, `COVER_OUT_OF_RANGE`...),
`CATALOGUE_UNAVAILABLE` (503), `NOTHING_TO_PAY`, `FREE_LOOK_NOT_AVAILABLE` (motor),
`FREE_LOOK_EXPIRED`, `REFUND_UNAVAILABLE` (503), `CONCURRENT_UPDATE` (409), `ORDER_NOT_FOUND`.

## Safety properties (all tested)

- **Server-side pricing.** The client sends quote *inputs*. The price comes from catalogue (`extra="forbid"` rejects a client price).
- **Idempotent purchase.** A unique `(user_id, idempotency_key)` pair plus a request hash.
- **Idempotent consumer.** Webhook events are de-duplicated by event id (`processed_events`).
- **Forged webhooks rejected.** HMAC-SHA256 over the raw body, with a 5-minute replay window.
- **Stale events ignored.** An event for an earlier payment attempt can't change the current one.
- **Late payment after cancel** is refunded automatically.
- **Free-look refund moves money first.** If the refund fails, nothing changes (503).
- **Optimistic locking.** The `version` column makes concurrent updates fail with 409 instead of overwriting each other.
- Emails are sent **after** the response (BackgroundTasks) and never fail a purchase.
- **Policy documents never touch the money flow.** The certificate (`app/services/documents.py`,
  `reportlab`) is rendered on the FIRST download and kept in blob storage (container
  `policy-documents`, `policies/<order id>.pdf`); later downloads return the stored file. If
  storage is off or down, a fresh PDF is rendered instead (ADR 0019).

## Demo data

`..\..\scripts\seed-transactions.ps1` (with services running) creates 100 orders through
the real APIs: ~85 issued, ~8 payment failed, ~5 pending, ~2 cancelled.

## Run and test (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8006 --reload
.\.venv\Scripts\python.exe -m pytest -q --cov=app
```
