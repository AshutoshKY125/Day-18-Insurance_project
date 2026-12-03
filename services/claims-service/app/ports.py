"""The one thing the assessment needs from a language model (a "port", ADR 0016)."""

from typing import Any, Protocol


class ChatModel(Protocol):
    model_id: str

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Answer with a JSON object that matches ``schema`` (raises on any failure)."""
        ...
