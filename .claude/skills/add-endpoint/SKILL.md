---
name: add-endpoint
description: Add or change an InsureWise API endpoint end to end, from the Pydantic schema through business logic, router, gateway route and tests to the frontend API client. Use for any new or changed HTTP route.
---

# Add an endpoint

Follow the layering rule (api → services → repositories → models) and the API conventions in
`CLAUDE.md` §7.

## Steps
1. **Contract first.** Add request/response models to `app/schemas.py`, with `snake_case`
   fields, examples (`model_config = {"json_schema_extra": ...}`) and validation
   (lengths, ranges, regex for registration numbers, etc.).
2. **Model/migration.** If storage changes, edit `app/models.py` and create an Alembic
   migration (`alembic revision --autogenerate -m "<what>"`). Read the generated file before applying it.
3. **Business logic** in `app/services/<area>.py`: pure functions or a small class that takes a
   session/clients as arguments. Raise domain exceptions (`NotFoundError`, `ConflictError`…)
   from `insurewise_common.errors`, never HTTP exceptions.
4. **Router/blueprint** in `app/api/v1/<area>.py`: parse input, call the service, return the
   schema. Set the correct status code. Handle auth via the shared dependency/decorator that
   reads `X-User-Id`.
5. **Gateway.** If the route is new to the outside world, make sure the gateway route table
   covers it and marks it `public` or `auth_required`.
6. **Tests.**
   - Unit test the service function (happy path + every error branch).
   - Integration test the route with the test client (status code, body shape, error envelope).
   - Mock other services with `respx`.
7. **Frontend.** Add a function in `frontend/src/api/<service>.js` that uses `client.js`.
8. **Docs.** Update the service README endpoint table and the study chapter.

## Done when
`ruff check`, `ruff format --check` and `pytest` pass, and `/docs` (FastAPI) shows the endpoint
with a correct schema.
