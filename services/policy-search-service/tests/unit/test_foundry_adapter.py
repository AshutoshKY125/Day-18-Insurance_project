from types import SimpleNamespace

from openai import BadRequestError

from app.adapters.foundry import FoundryChatModel
from app.config import Settings


def _rejection() -> BadRequestError:
    exc = BadRequestError.__new__(BadRequestError)  # skip the SDK's HTTP-response plumbing
    Exception.__init__(exc, "Unrecognized request argument supplied: reasoning_effort")
    return exc


class FakeCompletions:
    """Rejects ``reasoning_effort`` like gpt-4.1 does; records every call."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if "reasoning_effort" in kwargs:
            raise _rejection()
        message = SimpleNamespace(content=" ok ")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def test_reasoning_effort_is_dropped_for_models_that_reject_it():
    settings = Settings(
        internal_api_key="k" * 40,
        azure_foundry_endpoint="https://res.services.ai.azure.com/",
        azure_foundry_api_key="test-key",
        azure_foundry_model="gpt-4.1",
        azure_foundry_reasoning_effort="low",
    )
    model = FoundryChatModel(settings)
    fake = FakeCompletions()
    model._client = SimpleNamespace(chat=SimpleNamespace(completions=fake))

    assert model.complete("sys", "hi") == "ok"
    assert len(fake.calls) == 2  # rejected once, retried without the option
    assert model.complete("sys", "hi") == "ok"
    assert len(fake.calls) == 3  # remembered: no second rejection
