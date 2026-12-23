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
