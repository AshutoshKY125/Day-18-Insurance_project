"""Azure AI Foundry adapters, through its OpenAI-compatible ``/v1`` API.

The same client works for any OpenAI-compatible endpoint, which is what makes the provider a
configuration choice. Keys come from settings (environment), never from code.
"""

from openai import BadRequestError, OpenAI

from app.config import Settings


def _client(settings: Settings) -> OpenAI:
    return OpenAI(
        base_url=settings.azure_foundry_endpoint,
        api_key=settings.azure_foundry_api_key.get_secret_value(),
        timeout=settings.llm_timeout_seconds,
        max_retries=1,
    )


class FoundryChatModel:
    """Chat completions on an Azure AI Foundry deployment (e.g. gpt-oss)."""

    def __init__(self, settings: Settings) -> None:
        self.model_id = settings.azure_foundry_model
        self._effort = settings.azure_foundry_reasoning_effort
        self._client = _client(settings)

    def complete(self, system: str, user: str) -> str:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        if self._effort:
            try:
                response = self._client.chat.completions.create(
                    model=self.model_id, messages=messages, reasoning_effort=self._effort
                )
                return (response.choices[0].message.content or "").strip()
            except BadRequestError as exc:
                if "reasoning_effort" not in str(exc):
                    raise
                # Non-reasoning models (e.g. gpt-4.1) reject the option: stop sending it.
                self._effort = ""
        response = self._client.chat.completions.create(model=self.model_id, messages=messages)
        return (response.choices[0].message.content or "").strip()


class FoundryEmbedder:
    """Embeddings from a Foundry embedding deployment (only when one is configured)."""

    def __init__(self, settings: Settings) -> None:
        self.model_id = f"foundry:{settings.azure_foundry_embedding_model}"
        self._model = settings.azure_foundry_embedding_model
        self._client = _client(settings)

    def embed(self, texts: list[str]) -> list[list[float]]:
        response = self._client.embeddings.create(model=self._model, input=texts)
        return [item.embedding for item in response.data]
