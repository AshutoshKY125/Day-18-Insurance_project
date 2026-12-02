# Smart policy search: RAG architecture (as built)

The feature lets a visitor type what they need in plain English, ranks policies against it,
explains **why** each one matches with the **exact brochure lines**, and answers follow-up
questions about one policy strictly from its brochure. Decisions: ADR 0016 (service, ports,
Azure AI Foundry), ADR 0017 (index), ADR 0018 (brochures).

## 1. Principles

1. **Facts decide, text proves, the model words.** Whether a policy has "no co-pay" is read
   from structured facts. Brochure lines are quoted as proof. The model only interprets the
   query and writes short sentences, and those are checked.
2. **Works without a model.** With no `AZURE_FOUNDRY_*` settings, or when Foundry fails,
   everything still works (`mode: "basic"`): rules for understanding, quoted lines for answers.
3. **Swappable providers.** Three ports; one composition root (`app/deps.py`).
4. **Same platform rules.** Own data only (brochures come through catalogue's API), internal
   key on every `/api/v1` route, error envelope, timeouts, money in paise.

## 2. Components

```mermaid
flowchart LR
    FE[frontend<br/>/smart-search, PolicyQA] -->|/api/v1/search/*| GW[api-gateway<br/>bucket "ai", 60 s]
    GW --> PS[policy-search-service :8009]
    PS -->|GET /internal/catalogue/brochures| CAT[catalogue-service :8002]
    PS --> U[understanding.py<br/>rules + optional LLM]
    PS --> S[search.py<br/>filter, check, rank, explain]
    PS --> A[answering.py<br/>Q&A with verified citations]
    S --> VS[(VectorStore port<br/>Chroma in data/chroma)]
    S --> FS[(facts store<br/>data/brochures.json)]
    A --> VS
    U & S & A -.-> LLM[ChatModel port<br/>Azure AI Foundry /v1]
    VS --- EMB[Embedder port<br/>local MiniLM or Foundry]
```

| File | Role |
|------|------|
| `app/ports.py` | `ChatModel`, `Embedder`, `VectorStore` protocols; `Chunk`, `Hit` |
| `app/adapters/foundry.py` | `FoundryChatModel`, `FoundryEmbedder` (OpenAI SDK, `base_url` = Foundry endpoint) |
| `app/adapters/local.py` | `LocalEmbedder` (all-MiniLM-L6-v2 on ONNX Runtime), `ChromaVectorStore` |
| `app/adapters/azure_search.py` | Azure AI Search placeholder with the field mapping |
| `app/deps.py` | Picks adapters from settings; `Container` with `reindex()` |
| `app/domain/requirements.py` | The requirement catalogue: patterns, fact check, evidence keys |
| `app/services/llm.py` | `LlmGateway`: circuit breaker + JSON parsing; any failure → `None` |
| `app/services/understanding.py` | Query → `Intent` (category, plan type, budget, requirements) |
| `app/services/ingestion.py` | Chunking, incremental indexing by content hash, facts store |
| `app/services/search.py` | `SearchEngine`: candidates, scoring, reasons, verified summaries |
| `app/services/answering.py` | `QaEngine`: model answer with citation checks, extractive fallback |

## 3. Data: brochures

catalogue-service builds a brochure per product from its features (ADR 0018). Each brochure
has `facts` (typed values), `sections` of numbered `lines`, and a `content_hash`. Every line
lists the fact **keys** it states, e.g. `{"n": 14, "text": "A co-payment of 20% applies…",
"keys": ["copay_percent"]}`. That link is what lets search quote the exact line behind a reason.

## 4. Ingestion

1. Fetch all brochures (internal API, 20 s timeout).
2. Compare `content_hash` with the facts store; only new or changed products are re-embedded;
   removed products are deleted. An empty vector collection forces a full rebuild.
3. One **chunk per section** (`"<product> (<insurer>) - <section>"` + the section's lines),
   with metadata `product_slug, category, plan_type, premium_paise, section, line_start, line_end`.
4. Embed in batches of 64 and upsert into Chroma; write `brochures.json` atomically.

Runs in a background thread at startup when the index is empty; `POST
/api/v1/internal/search/reindex` refreshes on demand. `/ready` is 503 until the facts store exists.

## 5. Search flow

```mermaid
sequenceDiagram
    participant U as Browser
    participant P as policy-search
    participant M as Foundry (optional)
    U->>P: POST /search/policies {query}
    P->>P: rules: category, plan type, budget, requirements
    P-->>M: optional: add allowed requirement keys (JSON)
    P->>P: filter facts store (category, plan type; relaxed with a note)
    P->>P: Chroma relevance (query embedding, same category)
    P->>P: check each requirement on facts, attach evidence lines
    P->>P: score = 0.6 req + 0.3 relevance + 0.1 claim ratio; full matches first
    P-->>M: optional: one batched call for one-sentence summaries
    P->>P: drop any summary with a number not in its evidence
    P-->>U: intent, results with reasons + quoted lines, notes, mode
```

- **Budget** is a soft requirement compared with the indicative premium, so an over-budget
  plan can still appear, marked "is above your budget".
- If nothing meets everything, the response says so (`notes`) and shows the closest matches.
- A query with no requirements shows each product's most relevant section as its reason.

## 6. Follow-up Q&A

`POST /search/ask {product_slug, question}`:

- **With the model:** it receives the brochure's numbered lines and must reply
  `{"answer": "...", "lines": [n, ...]}` or `NOT_STATED`. The answer is rejected if any cited
  line does not exist, no line is cited, or the answer contains a number absent from the
  cited lines.
- **Fallback (or no model):** the lines with the highest word overlap with the question
  (section relevance from Chroma breaks ties) are quoted: "From the brochure: …". No overlap →
  "The brochure does not state this."

## 7. Configuration

| Variable | Default | Effect |
|----------|---------|--------|
| `AZURE_FOUNDRY_ENDPOINT`, `AZURE_FOUNDRY_API_KEY`, `AZURE_FOUNDRY_MODEL` | empty | All three set → chat model on |
| `AZURE_FOUNDRY_EMBEDDING_MODEL` | empty | Set → Foundry embeddings (new Chroma collection) |
| `AZURE_FOUNDRY_REASONING_EFFORT` | empty | Sent as `reasoning_effort` (gpt-oss: low/medium/high) |
| `VECTOR_STORE` | `chroma` | `azure_ai_search` reserved for the future adapter |
| `CATALOGUE_SERVICE_URL` | `http://127.0.0.1:8002` | Brochure source |

Secrets stay in the owner's `.env`; nothing is logged except error type names.

## 8. Safety notes

- The model never sees personal data: only the query text and brochure lines.
- Prompt injection inside a query can at most add allowed requirement keys; it cannot change
  facts, prices or which lines exist.
- Rate limit `ai` (30 requests/min per client) bounds cost.

## 9. Later

Azure AI Search adapter (`azure_search.py` documents the mapping), Docker wiring with a
volume for `data/`, a golden evaluation set (precision@k, groundedness), and caching
repeated queries in Redis.
