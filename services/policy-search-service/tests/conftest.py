"""Test fixtures: real catalogue brochures (copied from the live API) and fake adapters.

No network, no model download: a hashing embedder and an in-memory vector store stand in for
MiniLM and Chroma; a scripted chat model stands in for Azure AI Foundry.
"""

import hashlib
import json
import math
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

os.environ["INTERNAL_API_KEY"] = "test-internal-key-" + "z" * 32
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["AZURE_FOUNDRY_ENDPOINT"] = ""  # tests never reach a real provider
os.environ["AZURE_FOUNDRY_API_KEY"] = ""

import pytest
from fastapi.testclient import TestClient

from app.deps import Container
from app.main import create_app
from app.ports import Chunk, Hit
from app.services.ingestion import BrochureStore, ingest
from app.services.llm import LlmGateway

INTERNAL_KEY = os.environ["INTERNAL_API_KEY"]
FIXTURE = Path(__file__).parent / "fixtures" / "brochures.json"
DIMENSIONS = 256


class HashEmbedder:
    """Bag-of-words hashed into a fixed-size unit vector: deterministic and instant."""

    model_id = "test:hash"

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            v = [0.0] * DIMENSIONS
            for word in re.findall(r"[a-z0-9]+", text.lower()):
                v[int(hashlib.sha256(word.encode()).hexdigest(), 16) % DIMENSIONS] += 1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            vectors.append([x / norm for x in v])
        return vectors


class MemoryVectorStore:
    def __init__(self) -> None:
        self.rows: dict[str, tuple[Chunk, list[float]]] = {}

    def upsert(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        for chunk, vector in zip(chunks, vectors, strict=True):
            self.rows[chunk.id] = (chunk, vector)

    def delete_products(self, product_slugs: list[str]) -> None:
        self.rows = {
            k: v for k, v in self.rows.items() if v[0].metadata["product_slug"] not in product_slugs
        }

    def query(
        self, vector: list[float], top: int, where: dict[str, Any] | None = None
    ) -> list[Hit]:
        hits = [
            Hit(chunk, sum(a * b for a, b in zip(vector, v, strict=True)))
            for chunk, v in self.rows.values()
            if not where or all(chunk.metadata.get(k) == val for k, val in where.items())
        ]
        return sorted(hits, key=lambda h: h.score, reverse=True)[:top]

    def count(self) -> int:
        return len(self.rows)


class ScriptedChat:
    """Returns whatever the test's ``reply`` function produces for (system, user)."""

    model_id = "test:scripted"

    def __init__(self, reply: Callable[[str, str], str]) -> None:
        self.reply = reply
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        return self.reply(system, user)


@pytest.fixture(scope="session")
def brochures() -> list[dict[str, Any]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def make_container(brochures: list[dict[str, Any]], chat: Any = None) -> Container:
    container = Container(
        store=BrochureStore(None),
        embedder=HashEmbedder(),
        index=MemoryVectorStore(),
        llm=LlmGateway(chat),
    )
    ingest(brochures, container.store, container.embedder, container.index)
    return container


@pytest.fixture
def container(brochures) -> Container:
    return make_container(brochures)


@pytest.fixture
def client(container) -> TestClient:
    return TestClient(create_app(container), headers={"X-Internal-Key": INTERNAL_KEY})
