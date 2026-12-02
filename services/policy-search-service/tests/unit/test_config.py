import pytest

from app.config import Settings

KEY = "k" * 40


@pytest.mark.parametrize(
    "given",
    [
        "https://res.services.ai.azure.com/api/projects/my-proj",
        "https://res.services.ai.azure.com/openai/v1/",
        "https://res.services.ai.azure.com/",
    ],
)
def test_any_foundry_url_becomes_the_openai_v1_base(given):
    settings = Settings(internal_api_key=KEY, azure_foundry_endpoint=given)
    assert settings.azure_foundry_endpoint == "https://res.services.ai.azure.com/openai/v1/"


def test_empty_endpoint_means_no_model():
    assert Settings(internal_api_key=KEY, azure_foundry_endpoint="").llm_enabled is False
