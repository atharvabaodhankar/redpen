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

    # Dashboard: sign in with GitHub (needs all three, and public_url), a password, or both.
    # With neither set, the dashboard is off.
    github_client_id: str = ""
    github_client_secret: SecretStr = SecretStr("")
    dashboard_users: str = ""  # GitHub usernames that may sign in, separated by commas
    dashboard_token: SecretStr = SecretStr("")

    @property
    def people(self) -> set[str]:
        """Who may sign in with GitHub. Empty when GitHub sign-in is not set up."""
        if not (self.github_client_id and self.github_client_secret and self.public_url):
            return set()
        return {name.strip().lower() for name in self.dashboard_users.split(",") if name.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
