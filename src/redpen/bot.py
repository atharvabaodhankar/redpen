import logging
from typing import Any

import httpx

from redpen.config import Settings
from redpen.github.auth import InstallationTokens
from redpen.github.client import GitHubClient

log = logging.getLogger(__name__)

PR_ACTIONS = {"opened", "reopened", "synchronize", "ready_for_review"}


class Bot:
    """Routes GitHub events to the right work."""

    def __init__(self, settings: Settings, http: httpx.AsyncClient):
        self.settings = settings
        self.http = http
        self.tokens = InstallationTokens(
            settings.github_app_id,
            settings.github_private_key.get_secret_value(),
            settings.github_api_url,
            http,
        )

    async def github(self, installation_id: int) -> GitHubClient:
        token = await self.tokens.get(installation_id)
        return GitHubClient(self.http, token, self.settings.github_api_url)

    async def handle(self, event: str, payload: dict[str, Any]) -> None:
        try:
            if event == "pull_request" and payload.get("action") in PR_ACTIONS:
                await self.on_pull_request(payload)
        except Exception:
            log.exception("failed to handle %s event", event)

    async def on_pull_request(self, payload: dict[str, Any]) -> None:
        if payload["action"] != "opened":
            return
        gh = await self.github(payload["installation"]["id"])
        await gh.comment(
            payload["repository"]["full_name"],
            payload["pull_request"]["number"],
            "👋 redpen is here. A review is on its way.",
        )
