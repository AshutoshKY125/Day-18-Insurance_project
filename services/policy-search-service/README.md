# policy-search-service

Smart policy search (RAG) for InsureWise: natural-language search over all policies, "why
this policy matches" with exact brochure lines, and follow-up questions answered only from a
policy's brochure. Port **8009**. Design: `docs/smart-search/architecture.md`, ADR 0016–0018.

## Endpoints

All `/api/v1` routes need `X-Internal-Key` (the gateway adds it; public as `/api/v1/search/*`).

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/v1/search/policies` | `{query, top?}` → intent, ranked results with reasons and evidence lines, notes, `mode` |
| POST | `/api/v1/search/ask` | `{product_slug, question}` → answer, cited lines, `grounded`, `mode` |
| GET | `/api/v1/search/examples` | Example queries |
| POST | `/api/v1/internal/search/reindex` | Re-read brochures from catalogue-service (not exposed by the gateway) |
| GET | `/health`, `/ready` | Liveness; readiness = the index has been built |

`503 SEARCH_INDEX_NOT_READY` is returned while the first index build is running.

## Configuration

Read from the repo-root `.env`, then `services/policy-search-service/.env`.

| Variable | Notes |
|----------|-------|
| `CATALOGUE_SERVICE_URL` | Brochure source (default `http://127.0.0.1:8002`) |
| `AZURE_FOUNDRY_ENDPOINT`, `AZURE_FOUNDRY_API_KEY`, `AZURE_FOUNDRY_MODEL` | Optional. All three set → model-assisted mode |
| `AZURE_FOUNDRY_EMBEDDING_MODEL` | Optional. Empty → free local MiniLM embeddings |
| `AZURE_FOUNDRY_REASONING_EFFORT` | Optional (`low`/`medium`/`high` for gpt-oss) |
| `VECTOR_STORE` | `chroma` (default); `azure_ai_search` is planned |

The index lives in `data/` (git-ignored, rebuilt automatically). Delete the folder to force a
full rebuild. The first start downloads the ~80 MB embedding model once.

## Run and test (PowerShell)

```powershell
cd services\policy-search-service
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8009 --reload
.\.venv\Scripts\python.exe -m pytest -q --cov=app/services
.\.venv\Scripts\python.exe -m ruff check .
```

catalogue-service must be running for the first index build. Tests need nothing running:
they use real brochures copied from the live API (`tests/fixtures/brochures.json`) with a
hashing embedder, an in-memory vector store and a scripted chat model.
