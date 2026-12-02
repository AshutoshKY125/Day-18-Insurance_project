"""Build and refresh the search index from catalogue brochures.

Two things are kept:

* the **facts store** (``brochures.json``): every brochure as received, used for filtering,
  requirement checks and quoting exact lines. It is derived data and can be rebuilt any time;
* the **vector index** (Chroma): one chunk per brochure section, for semantic relevance.

Re-indexing is incremental: unchanged brochures (same ``content_hash``) are skipped, and
products that disappeared from the catalogue are deleted from the index.
"""

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.ports import Chunk, Embedder, VectorStore

logger = logging.getLogger(__name__)

Brochure = dict[str, Any]


@dataclass(slots=True)
class IngestReport:
    total: int
    indexed: int
    unchanged: int
    removed: int


def chunk_brochure(brochure: Brochure) -> list[Chunk]:
    """One chunk per section; the title line gives the embedder product context."""
    chunks = []
    for index, section in enumerate(brochure["sections"]):
        lines = section["lines"]
        if not lines:
            continue
        header = f"{brochure['product_name']} ({brochure['insurer_name']}) - {section['title']}"
        body = "\n".join(line["text"] for line in lines)
        chunks.append(
            Chunk(
                id=f"{brochure['product_slug']}:{index}",
                text=f"{header}\n{body}",
                metadata={
                    "product_slug": brochure["product_slug"],
                    "category": brochure["category"],
                    "plan_type": brochure["plan_type"],
                    "premium_paise": int(brochure["indicative_premium_paise"]),
                    "section": section["title"],
                    "line_start": lines[0]["n"],
                    "line_end": lines[-1]["n"],
                },
            )
        )
    return chunks


class BrochureStore:
    """In-memory brochures by slug, persisted to one JSON file."""

    def __init__(self, path: Path | None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self.items: dict[str, Brochure] = {}
        if path is not None and path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            self.items = {b["product_slug"]: b for b in data}

    @property
    def ready(self) -> bool:
        return bool(self.items)

    def get(self, slug: str) -> Brochure | None:
        return self.items.get(slug)

    def replace(self, brochures: list[Brochure]) -> None:
        with self._lock:
            self.items = {b["product_slug"]: b for b in brochures}
            if self._path is not None:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self._path.with_suffix(".tmp")
                tmp.write_text(json.dumps(brochures, ensure_ascii=False), encoding="utf-8")
                tmp.replace(self._path)  # atomic swap: readers never see half a file


def ingest(
    brochures: list[Brochure], store: BrochureStore, embedder: Embedder, index: VectorStore
) -> IngestReport:
    previous = {slug: b.get("content_hash") for slug, b in store.items.items()}
    if index.count() == 0:
        previous = {}  # empty vector index (new embedder or wiped folder): rebuild everything
    current = {b["product_slug"] for b in brochures}
    removed = sorted(set(previous) - current)
    changed = [b for b in brochures if previous.get(b["product_slug"]) != b.get("content_hash")]

    index.delete_products(removed + [b["product_slug"] for b in changed])
    chunks = [c for b in changed for c in chunk_brochure(b)]
    batch = 64
    for start in range(0, len(chunks), batch):
        part = chunks[start : start + batch]
        index.upsert(part, embedder.embed([c.text for c in part]))
    store.replace(brochures)
    report = IngestReport(len(brochures), len(changed), len(brochures) - len(changed), len(removed))
    logger.info("index refreshed", extra={"indexed": report.indexed, "removed": report.removed})
    return report
