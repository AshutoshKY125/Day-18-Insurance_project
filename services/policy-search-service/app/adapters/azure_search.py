"""Azure AI Search adapter: the planned cloud replacement for Chroma (VECTOR_STORE=azure_ai_search).

Not implemented yet: the owner decided to stay local and free for now. The mapping is fixed
so implementing it later touches only this file:

* index fields: ``id`` (key), ``content`` (searchable), ``content_vector`` (vector, the
  embedder's dimensions), and filterable ``product_slug``, ``category``, ``plan_type``,
  ``premium_paise``, ``section``, ``line_start``, ``line_end`` (the Chunk metadata);
* ``upsert``  -> POST /indexes/{index}/docs/index (mergeOrUpload);
* ``query``   -> POST /indexes/{index}/docs/search with ``vectorQueries`` and an OData
  ``filter`` built from ``where`` (equality -> ``field eq 'value'``);
* ``delete_products`` -> search ids by product_slug, then delete actions.
"""

from typing import Any

from app.ports import Chunk, Hit


class AzureAISearchStore:  # pragma: no cover - placeholder until deployment
    def __init__(self, *_: Any, **__: Any) -> None:
        raise NotImplementedError(
            "VECTOR_STORE=azure_ai_search is planned but not implemented yet; use chroma."
        )

    def upsert(self, chunks: list[Chunk], vectors: list[list[float]]) -> None: ...

    def delete_products(self, product_slugs: list[str]) -> None: ...

    def query(
        self, vector: list[float], top: int, where: dict[str, Any] | None = None
    ) -> list[Hit]:
        return []

    def count(self) -> int:
        return 0
