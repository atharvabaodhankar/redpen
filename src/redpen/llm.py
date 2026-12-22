from typing import NamedTuple

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter

from redpen.config import Settings

# A new Google Cloud project gets 6 Muse Ember requests a minute. Shared by every review.
# shortcut: fixed at the default quota and per instance (we run one); raise it with the quota.
MUSE_PACE = InMemoryRateLimiter(requests_per_second=0.1, max_bucket_size=1)
EFFORTS = ("low", "medium", "high")


class Choice(NamedTuple):
    name: str
    note: str
    usd_in: float  # per million tokens
    usd_out: float
    has_effort: bool  # whether EFFORTS change anything for it


# Models the dashboard can switch to. Prices drive the spending cap: check them on Google's page.
MODELS = {
    "vertex_maas:meta/muse-ember-1.1": Choice(
        "Muse Ember 1.1",
        "Meta, in preview. The cheapest, but limited to 6 calls a minute, so reviews take longer.",
        0.07,
        0.35,
        True,
    ),
    "google_vertexai:gemini-3.1-flash-lite": Choice(
        "Gemini 3.1 Flash-Lite",
        "Google, stable. Faster, and costs about four times more per review.",
        0.25,
        1.50,
        False,
    ),
}


def chat_model(settings: Settings, model: str = "", effort: str = "medium") -> BaseChatModel:
    """Build a model from "provider:model": the one picked on the dashboard, or REDPEN_MODEL."""
    model = model or settings.model
    provider, sep, name = model.partition(":")
    if not sep or not name:
        raise ValueError(f"REDPEN_MODEL must look like 'provider:model', got {model!r}")
    if provider == "vertex_maas":
        return _vertex_maas(settings, name, effort)
    kwargs = {"temperature": 0}
    if provider == "google_vertexai":
        kwargs |= {"project": settings.gcp_project or None, "location": settings.gcp_location}
    return init_chat_model(name, model_provider=provider, **kwargs)


def _vertex_maas(settings: Settings, name: str, effort: str) -> BaseChatModel:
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
            reasoning={"effort": effort},  # left out, it is "max", which costs far more
        )
    return ChatOpenAI(
        model=name, api_key=creds.token, base_url=f"{base}/endpoints/openapi", temperature=0
    )
