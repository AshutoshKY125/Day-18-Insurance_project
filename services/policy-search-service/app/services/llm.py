"""A guarded wrapper around the optional chat model.

The model is an enrichment (CLAUDE.md rule 4a): every caller must have a non-AI fallback. This
wrapper turns "not configured", "circuit open", provider errors and unparsable replies into a
plain ``None`` so callers only handle one case.
"""

import json
import logging
import re
from typing import Any

from app.ports import ChatModel
from insurewise_common.circuit_breaker import CircuitBreaker

logger = logging.getLogger(__name__)

_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


class LlmGateway:
    def __init__(self, model: ChatModel | None, breaker: CircuitBreaker | None = None) -> None:
        self.model = model
        self.breaker = breaker or CircuitBreaker(failure_threshold=3, reset_timeout_seconds=60)

    @property
    def available(self) -> bool:
        return self.model is not None

    def ask_json(self, system: str, user: str) -> dict[str, Any] | None:
        """Ask for a JSON object; ``None`` on any failure (the caller falls back)."""
        if self.model is None or not self.breaker.allow():
            return None
        try:
            reply = self.model.complete(system, user)
        except Exception as exc:  # any provider/transport error means "fall back"
            self.breaker.record_failure()
            # The provider's message says what is wrong (bad deployment name, bad URL...);
            # it never contains the key. Truncated to keep logs readable.
            logger.warning(
                "llm call failed",
                extra={"error": type(exc).__name__, "detail": str(exc)[:300]},
            )
            return None
        self.breaker.record_success()
        match = _JSON_OBJECT.search(reply)
        if not match:
            logger.info("llm reply had no JSON object")
            return None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            logger.info("llm reply was not valid JSON")
            return None
        return data if isinstance(data, dict) else None
