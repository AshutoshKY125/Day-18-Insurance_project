# payment-service (FastAPI, port 8007): MOCK gateway

Simulates a payment gateway in test mode. **No real money and no card data:** only named
test methods are accepted.

| Test method | Outcome |
|-------------|---------|
| `upi_test_success` | succeeds |
| `card_test_success` | succeeds |
| `card_test_declined` | fails: `card_declined` |
| `card_test_insufficient_funds` | fails: `insufficient_funds` |

## Endpoints

| Method | Path | Who | Purpose |
|--------|------|-----|---------|
| GET | `/api/v1/payments/methods` | user (gateway) | Test methods for the checkout screen |
| GET | `/api/v1/payments/intents/{id}` | owner | Payment status |
| POST | `/api/v1/payments/intents/{id}/confirm` | owner | Pay. Idempotent by state: a double click charges once |
| GET | `/api/v1/payments/admin/stats` | **admin** | Payments by status, money captured, refunded, refund count |
| GET | `/api/v1/payments/admin/payments` | **admin** | All payment intents (`?status=&q=&page=`) |
| POST | `/api/v1/internal/payments/intents` | order-service + **Idempotency-Key** | Create an intent |
| POST | `/api/v1/internal/payments/intents/{id}/cancel` | order-service | Cancel an unpaid intent |
| POST | `/api/v1/internal/payments/intents/{id}/refunds` | order-service + **Idempotency-Key** | Full or partial refund |

## How results reach order-service: transactional outbox + signed webhooks

1. `confirm` changes the intent **and** inserts an `outbox_events` row in **one commit**.
2. It immediately tries to POST the event to order-service, signed with
   `X-Signature: t=<unix>,v1=<HMAC-SHA256>`.
3. If that fails, a background **dispatcher** (every 5 s) retries with exponential backoff
   (2, 4, 8 … ≤ 300 s), up to 8 attempts, then marks the event `dead`.
4. A **lease** (`locked_until`, claimed by one conditional UPDATE) guarantees only one worker
   delivers an event at a time.

Delivery is at-least-once, and order-service de-duplicates by event id. Verified live: with
order-service stopped, a payment still succeeds, the event waits as `pending`, and it is
delivered about 7 s after order-service returns.

## Run and test (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8007 --reload
.\.venv\Scripts\python.exe -m pytest -q --cov=app
```
