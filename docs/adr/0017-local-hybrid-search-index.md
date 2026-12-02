# 0017 — Search index: structured facts store + local Chroma vectors

- **Status:** Accepted (implemented; replaces the earlier "SQLite FTS5 + numpy vectors" proposal)
- **Date:** 2026-12-02

## Context
Search needs (a) exact filtering and requirement checks, and (b) semantic relevance ("cover
for my mum" should find senior plans' sections). It must run locally for free and be easy to
move to Azure AI Search later.

## Decision
1. **Facts store:** every brochure received from catalogue-service, kept in memory and
   persisted as `services/policy-search-service/data/brochures.json` (atomic write). Filters
   (category, plan type, budget) and requirement checks run on it.
2. **Vector index:** a persistent **Chroma** collection in `data/chroma/`, cosine distance,
   **one chunk per brochure section** with metadata (`product_slug`, `category`, `plan_type`,
   `premium_paise`, `section`, `line_start`, `line_end`). The collection name includes the
   embedder id, so switching embedders never mixes incompatible vectors.
3. **Ranking:** `score = 0.6 × requirements met + 0.3 × vector relevance + 0.1 × claim
   settlement ratio`; full matches always rank above partial ones.
4. **Incremental indexing** by brochure `content_hash`: unchanged products are skipped,
   removed products are deleted. Startup indexes in a background thread; `POST
   /api/v1/internal/search/reindex` refreshes on demand.
5. Everything under `data/` is derived and git-ignored; deleting it just triggers a rebuild.

## Alternatives considered
- **SQLite FTS5 + numpy vectors + Reciprocal Rank Fusion** (earlier proposal): no extra
  dependency, but more code to own; keyword recall matters less because requirements are
  matched on facts, not text.
- **FAISS:** fast, but no metadata filtering or persistence without extra code.
- **pgvector:** good in Docker, but needs Postgres for local PowerShell runs.
- **Azure AI Search now:** paid; kept as a later adapter with the same chunk fields.

## Consequences
- `chromadb` is a large dependency (~200 MB with ONNX Runtime) installed only in this service's venv.
- The local MiniLM model (~80 MB) downloads once on first start; indexing 60 brochures takes
  a few seconds.
- 60 products × ~8 sections is tiny; the design is sized for clarity, not scale.
