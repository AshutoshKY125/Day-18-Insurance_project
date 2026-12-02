"""The three interfaces (ports) the business logic depends on (ADR 0016).

Business code only knows these protocols. Concrete adapters live in ``app/adapters`` and are
chosen in ``app/deps.py`` from configuration, so Azure AI Foundry, a local model, Chroma or
Azure AI Search can be swapped without touching search or Q&A logic.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class Chunk:
    """One indexed piece of a brochure (one section)."""

    id: str
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Hit:
    chunk: Chunk
    score: float  # similarity, higher is better (0..1)


class ChatModel(Protocol):
    model_id: str

    def complete(self, system: str, user: str) -> str:
        """Return the model's text reply. Raises on transport or provider errors."""
        ...


class Embedder(Protocol):
    model_id: str  # stored with the index: another embedder means another collection

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class VectorStore(Protocol):
    def upsert(self, chunks: list[Chunk], vectors: list[list[float]]) -> None: ...

    def delete_products(self, product_slugs: list[str]) -> None: ...

    def query(
        self, vector: list[float], top: int, where: dict[str, Any] | None = None
    ) -> list[Hit]:
        """Nearest chunks; ``where`` is an equality filter on metadata (e.g. category)."""
        ...

    def count(self) -> int: ...
