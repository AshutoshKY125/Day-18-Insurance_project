"""Free local adapters: ONNX MiniLM embeddings and a Chroma vector store on disk."""

import re
from pathlib import Path
from typing import Any

from app.ports import Chunk, Hit


class LocalEmbedder:
    """all-MiniLM-L6-v2 run by ONNX Runtime (bundled with Chroma; no PyTorch, no API key).

    384-dimensional sentence embeddings; the model (~80 MB) is downloaded once and cached.
    """

    model_id = "local:all-MiniLM-L6-v2"

    def __init__(self) -> None:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

        self._fn = DefaultEmbeddingFunction()

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [list(map(float, v)) for v in self._fn(texts)]


class ChromaVectorStore:
    """Chroma persistent collection. One collection per embedder, so switching embedders can
    never mix incompatible vectors."""

    def __init__(self, path: Path, embedder_id: str) -> None:
        import chromadb

        path.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=str(path))
        name = "brochures-" + re.sub(r"[^a-zA-Z0-9]+", "-", embedder_id).strip("-").lower()
        self._collection = self._client.get_or_create_collection(
            name=name[:60], metadata={"hnsw:space": "cosine", "embedder": embedder_id}
        )

    def upsert(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        if not chunks:
            return
        self._collection.upsert(
            ids=[c.id for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[c.metadata for c in chunks],
            embeddings=vectors,
        )

    def delete_products(self, product_slugs: list[str]) -> None:
        if product_slugs:
            self._collection.delete(where={"product_slug": {"$in": product_slugs}})

    def query(
        self, vector: list[float], top: int, where: dict[str, Any] | None = None
    ) -> list[Hit]:
        total = self._collection.count()
        if total == 0:
            return []
        result = self._collection.query(
            query_embeddings=[vector], n_results=min(top, total), where=where or None
        )
        hits = []
        for cid, doc, meta, dist in zip(
            result["ids"][0],
            result["documents"][0],
            result["metadatas"][0],
            result["distances"][0],
            strict=True,
        ):
            hits.append(Hit(Chunk(cid, doc, dict(meta)), score=max(0.0, 1.0 - float(dist))))
        return hits

    def count(self) -> int:
        return self._collection.count()
