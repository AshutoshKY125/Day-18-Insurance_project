"""Wiring: pick adapters from settings and assemble the engines (the composition root).

This is the only module that knows concrete adapters. Tests build a ``Container`` with fakes.
"""

import logging
import threading
from dataclasses import dataclass, field

from fastapi import Request

from app.clients.catalogue import CatalogueClient
from app.config import Settings, get_settings
from app.ports import ChatModel, Embedder, VectorStore
from app.services.answering import QaEngine
from app.services.ingestion import BrochureStore, IngestReport, ingest
from app.services.llm import LlmGateway
from app.services.search import SearchEngine
from insurewise_common.fastapi_support import internal_key_guard

logger = logging.getLogger(__name__)


@dataclass
class Container:
    store: BrochureStore
    embedder: Embedder
    index: VectorStore
    llm: LlmGateway
    catalogue: CatalogueClient | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def search(self) -> SearchEngine:
        return SearchEngine(self.store, self.embedder, self.index, self.llm)

    @property
    def qa(self) -> QaEngine:
        return QaEngine(self.embedder, self.index, self.llm)

    def reindex(self) -> IngestReport:
        """Fetch brochures from catalogue-service and refresh the index (one run at a time)."""
        if self.catalogue is None:
            raise RuntimeError("no catalogue client configured")
        with self._lock:
            return ingest(self.catalogue.fetch_brochures(), self.store, self.embedder, self.index)

    def reindex_in_background(self) -> None:
        def run() -> None:
            try:
                self.reindex()
            except Exception as exc:  # logged; a later reindex call retries
                logger.warning("background reindex failed", extra={"error": type(exc).__name__})

        threading.Thread(target=run, name="reindex", daemon=True).start()


def build_container(settings: Settings) -> Container:
    embedder: Embedder
    if settings.azure_foundry_embedding_model and settings.llm_enabled:
        from app.adapters.foundry import FoundryEmbedder

        embedder = FoundryEmbedder(settings)
    else:
        from app.adapters.local import LocalEmbedder

        embedder = LocalEmbedder()

    index: VectorStore
    if settings.vector_store == "azure_ai_search":
        from app.adapters.azure_search import AzureAISearchStore

        index = AzureAISearchStore(settings)
    else:
        from app.adapters.local import ChromaVectorStore

        index = ChromaVectorStore(settings.data_dir / "chroma", embedder.model_id)

    chat: ChatModel | None = None
    if settings.llm_enabled:
        from app.adapters.foundry import FoundryChatModel

        chat = FoundryChatModel(settings)

    return Container(
        store=BrochureStore(settings.data_dir / "brochures.json"),
        embedder=embedder,
        index=index,
        llm=LlmGateway(chat),
        catalogue=CatalogueClient(settings),
    )


def get_container(request: Request) -> Container:
    return request.app.state.container


require_internal_key = internal_key_guard(
    lambda: get_settings().internal_api_key.get_secret_value()
)
