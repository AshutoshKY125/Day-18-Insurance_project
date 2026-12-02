# 0016 — Smart search: a separate RAG service, Azure AI Foundry model behind swappable adapters

- **Status:** Accepted (implemented; supersedes the earlier "local Ollama model" proposal)
- **Date:** 2026-12-02

## Context
Users want to describe a policy in plain words ("health cover for my parents under 25k, no
co-pay") and see *why* each result matches, with proof. The owner now has an Azure AI Foundry
key and wants the LLM from there, everything else local and free, and the design ready for
Azure AI Search later. Insurance answers must never be invented: a wrong "no co-pay" claim
could make someone buy the wrong policy.

## Decision
1. A new **`policy-search-service`** (FastAPI, port 8009) owns search, explanations and
   follow-up Q&A. It reads brochures only through catalogue-service's internal API.
2. **Facts first.** Requirements (co-pay, waiting periods, add-ons, riders, budget) are checked
   on the brochure's structured `facts`. The model never decides whether a policy qualifies.
3. Three **ports** (`app/ports.py`) hide providers:

   | Port | Default | Alternative |
   |------|---------|-------------|
   | `ChatModel` | Azure AI Foundry through the OpenAI-compatible `/v1` API (`openai` SDK, `base_url` = `AZURE_FOUNDRY_ENDPOINT`) | none: the service works without a model |
   | `Embedder` | local all-MiniLM-L6-v2 run by ONNX Runtime (ships with Chroma) | Foundry embedding deployment when `AZURE_FOUNDRY_EMBEDDING_MODEL` is set |
   | `VectorStore` | local Chroma (ADR 0017) | Azure AI Search (`VECTOR_STORE=azure_ai_search`; adapter stubbed with its field mapping) |

   Only `app/deps.py` knows the concrete adapters.
4. **The model is an enrichment** (CLAUDE.md rule 4a). It may: add allowed requirement keys
   to the parsed query, word one-sentence summaries, and answer follow-up questions. Every use
   is guarded: a circuit breaker, JSON-only replies, summaries dropped if they contain a number
   that is not in the evidence, answers rejected unless every cited brochure line exists and
   every number appears in those lines. Any failure falls back to rules, templates and quoted
   brochure lines. Responses say which happened (`mode: "ai" | "basic"`).
5. The gateway exposes `/api/v1/search/*` publicly with its own `ai` rate-limit bucket
   (30/min) and a 60 s timeout.

## Alternatives considered
- **Local model through Ollama** (the earlier proposal): free and private, but slow on this
  CPU-only machine and weaker at structured JSON. The port keeps it possible later.
- **LLM decides matches from retrieved text:** simplest RAG, but can hallucinate a benefit.
- **Search inside catalogue-service:** adds heavy dependencies (Chroma, ONNX, openai) and an
  external-API failure mode to a read-heavy core service.
- **LangChain / LlamaIndex:** fast to start, but hides the steps the owner wants to learn and
  adds large dependency trees. Plain code with three small protocols is enough.

## Consequences
- New runtime libraries: `chromadb` (brings `onnxruntime`) and `openai`. Recorded in CLAUDE.md §3.
- The API key lives only in the owner's `.env` (`AZURE_FOUNDRY_*`); `.env.example` lists the
  names with empty values.
- Search works fully offline; the model only improves wording and query understanding.
- Swapping to Azure AI Search or another embedder changes configuration plus one adapter file.
