import logging
from typing import Any

import httpx

from redpen.chat import answer
from redpen.config import Settings
from redpen.github.auth import InstallationTokens
from redpen.github.client import GitHubClient
from redpen.llm import chat_model
from redpen.meter import Meter
from redpen.repo_config import CONFIG_PATH, parse_config
from redpen.review import review_pull_request
from redpen.sandbox.client import make_sandbox
from redpen.store import make_store

log = logging.getLogger(__name__)

PR_ACTIONS = {"opened", "reopened", "synchronize", "ready_for_review"}
WRITERS = {"admin", "maintain", "write"}
COMMANDS = {"pause", "resume", "review", "remember"}
# Who may trigger model calls (and so spend the owner's budget) without being asked.
TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}
MAX_CODE_CHARS = 30_000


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

    def cost_usd(self, meter: Meter) -> float:
        s = self.settings
        return (
            meter.input_tokens * s.usd_per_1k_input_tokens
            + meter.output_tokens * s.usd_per_1k_output_tokens
        ) / 1000

    async def handle(self, event: str, payload: dict[str, Any]) -> None:
        try:
            if event == "pull_request" and payload.get("action") in PR_ACTIONS:
                await self.on_pull_request(payload)
            elif event == "issue_comment" and payload.get("action") == "created":
                await self.on_comment(payload)
            elif event == "pull_request_review_comment" and payload.get("action") == "created":
                await self.on_review_comment(payload)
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

    async def within_budget(self, owner: str) -> bool:
        spent, cap = await self.store.spent_usd(owner), await self.store.cap_usd(owner)
        if spent >= cap:
            log.warning("%s reached its monthly cap ($%.2f of $%.2f)", owner, spent, cap)
        return spent < cap

    async def on_pull_request(self, payload: dict[str, Any], requested: bool = False) -> None:
        """requested: a collaborator asked for this review, so outside authors are fine."""
        repo = payload["repository"]["full_name"]
        owner = payload["repository"]["owner"]["login"]
        pr = payload["pull_request"]
        if not await self.allowed(owner) or await self.store.pr_paused(repo, pr["number"]):
            return
        if not requested and pr.get("author_association") not in TRUSTED:
            log.info("skipping %s#%s from outside author", repo, pr["number"])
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
        if not await self.within_budget(owner):
            if payload["action"] == "opened":
                await gh.comment(
                    repo,
                    pr["number"],
                    "redpen skipped this PR: the monthly review budget "
                    "for this account is used up. Reviews resume next month.",
                )
            return

        meter = Meter()
        try:
            outcome = await review_pull_request(
                gh,
                self.model(),
                payload,
                cfg,
                self.settings.public_url,
                self.sandbox,
                [meter],
                self.settings.command_prefix,
            )
        finally:  # a failed review still cost money
            usd = self.cost_usd(meter)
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
        writer = await gh.permission(repo, comment["user"]["login"]) in WRITERS
        if command not in COMMANDS:
            if words and comment.get("author_association") in TRUSTED:
                await self.chat_in_conversation(gh, payload, body[len(prefix) :].strip(), writer)
            return
        if not writer:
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
            await self.on_pull_request(
                {**payload, "action": "opened", "pull_request": pr}, requested=True
            )
            return
        await self.store.set_pr_paused(repo, number, command == "pause")
        await gh.react(repo, comment["id"])

    async def converse(self, gh, payload, question: str, thread, code: str, writer: bool) -> str:
        """Answer one message; save a lesson when a collaborator corrects redpen."""
        repo = payload["repository"]["full_name"]
        owner = payload["repository"]["owner"]["login"]
        meter = Meter()
        try:
            reply = await answer(
                self.model(),
                question,
                thread,
                code[:MAX_CODE_CHARS],
                await self.store.memories(repo),
                [meter],
            )
        finally:
            await self.store.add_spend(owner, self.cost_usd(meter))
        text = reply.reply.strip()
        if reply.remember and writer:  # only collaborators can teach the repo's memory
            await self.store.add_memory(repo, reply.remember.strip()[:300])
            text += (
                f"\n\n<sub>Noted for future reviews in this repo: {reply.remember.strip()}</sub>"
            )
        return text

    async def chat_in_conversation(self, gh, payload, question: str, writer: bool) -> None:
        repo = payload["repository"]["full_name"]
        number = payload["issue"]["number"]
        if not await self.within_budget(payload["repository"]["owner"]["login"]):
            return
        earlier = await gh.issue_comments(repo, number)
        thread = [
            (c["user"]["login"], c["body"]) for c in earlier if c["id"] != payload["comment"]["id"]
        ]
        code = await gh.pr_diff(repo, number)
        text = await self.converse(gh, payload, question, thread[-10:], code, writer)
        await gh.comment(repo, number, text)

    async def on_review_comment(self, payload: dict[str, Any]) -> None:
        """A reply in one of redpen's inline review threads."""
        comment = payload["comment"]
        root_id = comment.get("in_reply_to_id")
        if root_id is None or comment["user"]["type"] == "Bot":
            return
        repo = payload["repository"]["full_name"]
        owner = payload["repository"]["owner"]["login"]
        if not await self.allowed(owner) or not await self.within_budget(owner):
            return
        if comment.get("author_association") not in TRUSTED:
            return
        number = payload["pull_request"]["number"]
        gh = await self.github(payload["installation"]["id"])
        root = await gh.review_comment(repo, root_id)
        if root["user"]["login"] != self.settings.bot_login:
            return  # not one of redpen's threads
        writer = await gh.permission(repo, comment["user"]["login"]) in WRITERS
        replies = [
            c for c in await gh.review_comments(repo, number) if c.get("in_reply_to_id") == root_id
        ]
        thread = [root, *replies]
        earlier = [(c["user"]["login"], c["body"]) for c in thread if c["id"] != comment["id"]]
        code = f"{root['path']}\n{root.get('diff_hunk', '')}"
        text = await self.converse(gh, payload, comment["body"], earlier, code, writer)
        await gh.reply_review_comment(repo, number, root_id, text)
