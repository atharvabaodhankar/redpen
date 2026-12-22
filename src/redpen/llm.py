from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter

from redpen.config import Settings

# A new Google Cloud project gets 6 Muse Ember requests a minute. Shared by every review.
# shortcut: fixed at the default quota and per instance (we run one); raise it with the quota.
MUSE_PACE = InMemoryRateLimiter(requests_per_second=0.1, max_bucket_size=1)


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
    """Model Garden partner models (Meta and others) via Vertex's OpenAI-compatible endpoints."""
    import google.auth
    import google.auth.transport.requests
    from langchain_openai import ChatOpenAI

    creds, project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(google.auth.transport.requests.Request())  # token lasts an hour: build per review
    project = settings.gcp_project or project
    loc = settings.gcp_location
    host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
    base = f"https://{host}/v1/projects/{project}/locations/{loc}"
    if name.startswith("meta/muse-"):  # Muse models only speak the Responses API
        return ChatOpenAI(
            model=name.removeprefix("meta/"),
            api_key=creds.token,
            base_url=f"{base}/publishers/meta/v1",
            temperature=0,
            use_responses_api=True,
            output_version="responses/v1",
            store=False,
            rate_limiter=MUSE_PACE,
            max_retries=8,
            reasoning={"effort": "medium"},  # the default is "max", which costs far more
        )
    return ChatOpenAI(
        model=name, api_key=creds.token, base_url=f"{base}/endpoints/openapi", temperature=0
    )
