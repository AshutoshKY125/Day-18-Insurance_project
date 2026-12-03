"""gpt-4.1 (vision) on Azure AI Foundry through its OpenAI-compatible ``/v1`` API.

Images are passed as ``image_url`` content parts. The URL is either a short-lived SAS link
to the private blob (real Azure) or an inline ``data:image/jpeg;base64,...`` URL (when the
storage is a local emulator the model cannot reach). The answer must follow a strict JSON
schema, so it always parses.
"""

import json
from typing import Any

from openai import OpenAI

from app.config import Settings


class FoundryVisionModel:
    def __init__(self, settings: Settings) -> None:
        self.model_id = settings.azure_foundry_model
        self._client = OpenAI(
            base_url=settings.azure_foundry_endpoint,
            api_key=settings.azure_foundry_api_key.get_secret_value(),
            timeout=settings.llm_timeout_seconds,
            max_retries=1,
        )

    def inspect(
        self, system: str, text: str, images: list[tuple[str, str]], schema: dict[str, Any]
    ) -> dict[str, Any]:
        """``images`` = [(caption, url)]: each caption is sent right before its image."""
        content: list[dict[str, Any]] = [{"type": "text", "text": text}]
        for caption, url in images:
            content.append({"type": "text", "text": caption})
            content.append({"type": "image_url", "image_url": {"url": url, "detail": "high"}})
        response = self._client.chat.completions.create(
            model=self.model_id,
            temperature=0,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "kyc_inspection", "strict": True, "schema": schema},
            },
        )
        message = response.choices[0].message
        if getattr(message, "refusal", None):
            raise RuntimeError(f"model refused: {message.refusal[:150]}")
        return json.loads(message.content or "{}")
