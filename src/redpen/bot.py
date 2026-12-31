import logging
from typing import Any

import httpx

from redpen.config import Settings
from redpen.github.auth import InstallationTokens
from redpen.github.client import GitHubClient
from redpen.llm import chat_model
from redpen.repo_config import CONFIG_PATH, parse_config
from redpen.review import review_pull_request
from redpen.sandbox.client import make_sandbox
from redpen.store import make_store

log = logging.getLogger(__name__)

PR_ACTIONS = {"opened", "reopened", "synchronize", "ready_for_review"}
WRITERS = {"admin", "maintain", "write"}


class Bot:
    """Routes GitHub events to the right work."""

    def __init__(self, settings: Settings, http: httpx.AsyncClient, store=None):
        self.settings = settings
        self.http = http
        self.store = store or make_store(settings.store_backend, settings.gcp_project)
        self.sandbox = make_sandbox(settings.sandbox_url, http)
        self.tokens = InstallationTokens(
            settings.github_app_id,
            settings.github_private_key.get_secret_value(),
            settings.github_api_url,
            http,
        )
        if not (settings.usd_per_1k_input_tokens or settings.usd_per_1k_output_tokens):
            log.warning("token prices are 0, so the spending cap can never trigger")

    async def github(self, installation_id: int) -> GitHubClient:
        token = await self.tokens.get(installation_id)
        return GitHubClient(self.http, token, self.settings.github_api_url)

    def model(self):
        return chat_model(self.settings)

    def cost_usd(self, input_tokens: int, output_tokens: int) -> float:
        s = self.settings
        return (
            input_tokens * s.usd_per_1k_input_tokens + output_tokens * s.usd_per_1k_output_tokens
        ) / 1000

    async def handle(self, event: str, payload: dict[str, Any]) -> None:
        try:
            if event == "pull_request" and payload.get("action") in PR_ACTIONS:
                await self.on_pull_request(payload)
            elif event == "issue_comment" and payload.get("action") == "created":
                await self.on_comment(payload)
        except Exception:
            log.exception("failed to handle %s event", event)

    async def allowed(self, owner: str) -> bool:
        config = await self.store.get_config()
        if config["paused"]:
            log.info("globally paused")
            return False
        if owner not in config["allowlist"]:
            log.info("owner %s not on the allowlist", owner)
            return False
        return True

    async def on_pull_request(self, payload: dict[str, Any]) -> None:
        repo = payload["repository"]["full_name"]
        owner = payload["repository"]["owner"]["login"]
        pr = payload["pull_request"]
        if not await self.allowed(owner) or await self.store.pr_paused(repo, pr["number"]):
            return
        gh = await self.github(payload["installation"]["id"])
        # Read config from the base branch so a PR cannot switch its own review off.
        cfg = parse_config(await gh.file_text(repo, CONFIG_PATH, pr["base"]["sha"]))
        if memories := await self.store.memories(repo):
            cfg.instructions = "\n".join(
                filter(None, [cfg.instructions, *(f"- {m}" for m in memories)])
            )
        if not cfg.enabled or (pr.get("draft") and cfg.skip_drafts):
            return
        # shortcut: reviews running at the same time can overshoot the cap by one review each.
        spent, cap = await self.store.spent_usd(owner), await self.store.cap_usd(owner)
        if spent >= cap:
            log.warning("%s reached its monthly cap ($%.2f of $%.2f)", owner, spent, cap)
            if payload["action"] == "opened":
                await gh.comment(
                    repo,
                    pr["number"],
                    "✒️ redpen skipped this PR: the monthly review budget "
                    "for this account is used up. Reviews resume next month.",
                )
            return

        outcome = await review_pull_request(
            gh, self.model(), payload, cfg, self.settings.public_url, self.sandbox
        )
        usd = self.cost_usd(outcome.input_tokens, outcome.output_tokens)
        await self.store.add_spend(owner, usd)
        await self.store.record_review(
            {
                "repo": repo,
                "number": pr["number"],
                "author": pr["user"]["login"],
                "findings": outcome.findings,
                "must_fix": outcome.must_fix,
                "proven": outcome.proven,
                "usd": usd,
            }
        )
        log.info("reviewed %s#%s: %d findings, $%.4f", repo, pr["number"], outcome.findings, usd)

    async def on_comment(self, payload: dict[str, Any]) -> None:
        comment = payload["comment"]
        body = comment["body"].strip()
        prefix = self.settings.command_prefix
        if (
            "pull_request" not in payload["issue"]
            or comment["user"]["type"] == "Bot"
            or not body.lower().startswith(prefix)
        ):
            return
        repo = payload["repository"]["full_name"]
        if not await self.allowed(payload["repository"]["owner"]["login"]):
            return
        number = payload["issue"]["number"]
        words = body[len(prefix) :].split()
        command = words[0].lower().rstrip(":,.!") if words else ""
        gh = await self.github(payload["installation"]["id"])
        if command not in {"pause", "resume", "review", "remember"}:
            return  # free-form questions are handled by chat
        if await gh.permission(repo, comment["user"]["login"]) not in WRITERS:
            return
        if command == "remember":
            note = body[len(prefix) :].strip()[len("remember") :].strip(" :")
            if note:
                await self.store.add_memory(repo, note[:300])
                await gh.react(repo, comment["id"])
            return
        if command == "review":
            pr = await gh.pull(repo, number)
            await gh.react(repo, comment["id"], "eyes")
            await self.store.set_pr_paused(repo, number, False)
            await self.on_pull_request({**payload, "action": "opened", "pull_request": pr})
            return
        await self.store.set_pr_paused(repo, number, command == "pause")
        await gh.react(repo, comment["id"])
