"""Azure AI Foundry chat model through its OpenAI-compatible ``/v1`` API.

Structured outputs (``response_format=json_schema``, ``strict``) make the model answer with
exactly the JSON shape the assessment expects, so parsing never guesses. The key comes from
settings (environment), never from code.
"""

import json
from typing import Any

from openai import OpenAI

from app.config import Settings


class FoundryChatModel:
    def __init__(self, settings: Settings) -> None:
        self.model_id = settings.azure_foundry_model
        self._client = OpenAI(
            base_url=settings.azure_foundry_endpoint,
            api_key=settings.azure_foundry_api_key.get_secret_value(),
            timeout=settings.llm_timeout_seconds,
            max_retries=1,
        )

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        response = self._client.chat.completions.create(
            model=self.model_id,
            temperature=0,  # the same claim should get the same assessment
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "claim_assessment", "strict": True, "schema": schema},
            },
        )
        return json.loads(response.choices[0].message.content or "{}")
