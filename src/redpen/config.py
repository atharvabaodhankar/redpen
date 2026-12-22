from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings, read from environment variables prefixed with REDPEN_."""

    model_config = SettingsConfigDict(env_prefix="REDPEN_", env_file=".env", extra="ignore")

    # GitHub App
    github_app_id: str = ""
    github_private_key: SecretStr = SecretStr("")
    github_webhook_secret: SecretStr = SecretStr("")
    github_api_url: str = "https://api.github.com"
    bot_login: str = "redpen[bot]"
    command_prefix: str = "@redpen"

    # Model (Vertex AI)
    gcp_project: str = ""
    gcp_location: str = "us-central1"
    # "provider:model". Examples: "vertex_maas:meta/muse-ember-1.1" (Model Garden, pay per token),
    # "google_vertexai:gemini-3.1-flash-lite", or any provider LangChain's init_chat_model knows.
    model: str = ""
    usd_per_1k_input_tokens: float = 0.0
    usd_per_1k_output_tokens: float = 0.0

    # Proof sandbox: "" (off), "local" (dev only, not isolated) or the sandbox service URL.
    sandbox_url: str = ""

    # Storage
    store_backend: str = "memory"  # "memory" or "firestore"

    # Public URL of this service, used for the animated review card. Empty: no card.
    public_url: str = ""

    # Dashboard
    dashboard_token: SecretStr = SecretStr("")


@lru_cache
def get_settings() -> Settings:
    return Settings()
