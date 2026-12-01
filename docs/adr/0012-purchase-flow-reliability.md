# 0012 — Purchase flow: state machine, idempotency, signed webhooks, transactional outbox

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
Buying a policy spans three services and three databases: order-service (the order),
payment-service (the money) and notification-service (emails). Networks fail, users
double-click, requests are retried, and services restart. In a money flow, every one of
these must leave the system consistent: never charge twice, never lose a payment, never
issue a policy without payment, never issue a refund without the money moving.

## Decision
1. **Explicit state machine** for orders (one transition table). Illegal moves are
   impossible (409), and every change is appended to an audit history.
2. **Idempotency keys** on every money-moving write (order create, intent create, refund),
   enforced by UNIQUE constraints. A key reused with a different body is rejected.
3. **Server-side pricing.** order-service re-quotes through catalogue and never accepts a price.
4. **Signed webhooks** (HMAC-SHA256 over timestamp + raw body, 5-minute window) carry
   payment results. The webhook route is authenticated by signature, not by the internal key.
5. **Transactional outbox** in payment-service: the event row is committed atomically with
   the status change, delivered immediately if possible, and otherwise retried with exponential
   backoff by a background dispatcher. A **lease** claimed with a conditional UPDATE makes
   exactly one worker deliver each event.
6. **Idempotent consumer**: order-service records processed event ids (UNIQUE), ignores
   events for superseded payment attempts, and auto-refunds money that arrives for a
   cancelled order.
7. **Optimistic locking** (`version` column) on orders: a concurrent update fails with 409
   instead of silently overwriting.
8. Emails are **fire-and-forget** after the response, de-duplicated by `dedupe_key`.

## Consequences
- Verified live: with order-service stopped, payments still succeed. The event waits in the
  outbox and is delivered after restart. 100 seeded orders reconcile exactly across all three
  databases (issued orders = successful payments = policy emails).
- The live test also found a race (request thread and dispatcher delivering the same
  event, losing an `attempts` increment). It was fixed with the lease and covered by a regression test.
- More moving parts than a direct call. The background dispatcher is per process. With
  several replicas, the lease keeps them from delivering the same event.
- Notifications are still best-effort HTTP. A message broker would make them durable too.
