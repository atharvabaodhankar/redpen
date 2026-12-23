from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from redpen.config import Settings


def chat_model(settings: Settings) -> BaseChatModel:
    """Build the model named by REDPEN_MODEL ("provider:model"). Swapping models is config only."""
    provider, sep, name = settings.model.partition(":")
    if not sep or not name:
        raise ValueError(f"REDPEN_MODEL must look like 'provider:model', got {settings.model!r}")
    if provider == "vertex_maas":
        return _vertex_maas(settings, name)
    kwargs = {"temperature": 0}
    if provider == "google_vertexai":
        kwargs |= {"project": settings.gcp_project or None, "location": settings.gcp_location}
    return init_chat_model(name, model_provider=provider, **kwargs)


def _vertex_maas(settings: Settings, name: str) -> BaseChatModel:
    """Model Garden partner models (Meta and others) via Vertex's OpenAI-compatible endpoint."""
    import google.auth
    import google.auth.transport.requests
    from langchain_openai import ChatOpenAI

    creds, project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(google.auth.transport.requests.Request())  # token lasts an hour: build per review
    project = settings.gcp_project or project
    loc = settings.gcp_location
    host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
    return ChatOpenAI(
        model=name,
        api_key=creds.token,
        base_url=f"https://{host}/v1/projects/{project}/locations/{loc}/endpoints/openapi",
        temperature=0,
    )
