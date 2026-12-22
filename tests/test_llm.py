from types import SimpleNamespace

import pytest

from redpen.config import Settings
from redpen.llm import chat_model


def test_rejects_model_without_provider():
    with pytest.raises(ValueError):
        chat_model(Settings(model="just-a-name"))


def test_generic_provider_goes_through_init_chat_model(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    model = chat_model(Settings(model="openai:gpt-test"))
    assert model.model_name == "gpt-test"


@pytest.mark.parametrize(
    ("name", "sent_name", "path", "responses"),
    [
        ("meta/muse-ember-1.1", "muse-ember-1.1", "publishers/meta/v1", True),
        ("meta/llama-test", "meta/llama-test", "endpoints/openapi", None),
    ],
)
def test_vertex_maas_picks_the_api_the_model_speaks(monkeypatch, name, sent_name, path, responses):
    creds = SimpleNamespace(token="t", refresh=lambda request: None)
    monkeypatch.setattr("google.auth.default", lambda scopes: (creds, "p"))
    model = chat_model(
        Settings(model="other:model", gcp_project="p", gcp_location="global"),
        f"vertex_maas:{name}",  # picked on the dashboard, so it wins
        "high",
    )
    base = "https://aiplatform.googleapis.com/v1/projects/p/locations/global"
    assert model.model_name == sent_name
    assert model.openai_api_base == f"{base}/{path}"
    assert model.use_responses_api is responses
    assert model.reasoning == ({"effort": "high"} if responses else None)
