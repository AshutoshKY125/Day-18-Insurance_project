# 0005 — FastAPI for most services, Flask for two

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
The required stack lists both FastAPI and Flask. The industry uses both. FastAPI is
dominant for new API-first services; Flask has a huge installed base.

## Decision
- **FastAPI** for the gateway and for services that benefit from async I/O or automatic
  OpenAPI docs: gateway, auth, catalogue, policy-analyzer, coverage-advisor, order, payment.
- **Flask** for `vehicle-status-service` (simple synchronous lookups) and
  `notification-service` (template rendering with Jinja2, which is native to Flask).
- Both use **Pydantic v2** for validation, so the contract style is the same everywhere.
- Locally, Flask runs with `flask run --debug`. In Docker it runs with `gunicorn`, which
  does not work on Windows, hence the difference.

## Consequences
- The owner learns both frameworks. `insurewise_common.fastapi_support` and
  `flask_support` implement the same behaviour side by side for comparison.
- Flask services do not get automatic OpenAPI docs. Their README documents the endpoints by hand.
