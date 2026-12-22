import logging
import time
from typing import Any

import httpx

from redpen.chat import answer
from redpen.config import Settings
from redpen.github.auth import InstallationTokens
from redpen.github.client import GitHubClient
from redpen.llm import MODELS, chat_model
from redpen.meter import Meter
from redpen.render import check_result
from redpen.repo_config import CONFIG_PATH, dashboard_config, parse_config
from redpen.review import files_to_review, review_pull_request
from redpen.sandbox.client import make_sandbox
from redpen.store import make_store

log = logging.getLogger(__name__)

PR_ACTIONS = {"opened", "reopened", "synchronize", "ready_for_review"}
WRITERS = {"admin", "maintain", "write"}
COMMANDS = {"pause", "resume", "review", "remember"}
# Who may trigger model calls (and so spend the owner's budget) without being asked.
TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}
MAX_CODE_CHARS = 30_000
REPOS_TTL = 120  # seconds to remember which repos the App is installed on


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
        self._repos: tuple[float, list[dict]] = (0, [])
        if not (settings.usd_per_1k_input_tokens or settings.usd_per_1k_output_tokens):
            log.warning("token prices are 0, so the spending cap can never trigger")

    async def github(self, installation_id: int) -> GitHubClient:
        token = await self.tokens.get(installation_id)
        return GitHubClient(self.http, token, self.settings.github_api_url)

    async def repos(self) -> list[dict]:
        """Every repo the App is installed on, as GitHub describes them."""
        read_at, repos = self._repos
        if time.time() - read_at > REPOS_TTL:
            repos = []
            for installation in await self.tokens.as_app("/app/installations"):
                gh = await self.github(installation["id"])
                extra = {
                    "manage_url": installation["html_url"],
                    "app_slug": installation["app_slug"],
                    "checks": installation["permissions"].get("checks") == "write",
                }
                repos += [r | extra for r in await gh.repositories()]
            self._repos = (time.time(), repos)
        return repos

    async def installation_for(self, repo: str) -> int:
        return (await self.tokens.as_app(f"/repos/{repo}/installation"))["id"]

    async def payload_for(self, repo: str, number: int) -> dict[str, Any]:
        """The event GitHub would send for this PR, so it can be reviewed on demand."""
        installation = await self.installation_for(repo)
        pr = await (await self.github(installation)).pull(repo, number)
        repo = pr["base"]["repo"]["full_name"]  # spelled the way GitHub spells it
        return {
            "action": "opened",
            "installation": {"id": installation},
            "repository": {"full_name": repo, "owner": {"login": repo.split("/")[0]}},
            "pull_request": pr,
        }

    def model(self, config: dict[str, Any]):
        return chat_model(self.settings, config.get("model", ""), config.get("effort", "medium"))

    def cost_usd(self, meter: Meter, config: dict[str, Any]) -> float:
        s = self.settings
        usd_in, usd_out = s.usd_per_1k_input_tokens * 1000, s.usd_per_1k_output_tokens * 1000
        if picked := MODELS.get(config.get("model", "")):
            usd_in, usd_out = picked.usd_in, picked.usd_out
        return (meter.input_tokens * usd_in + meter.output_tokens * usd_out) / 1_000_000

    async def handle(self, event: str, payload: dict[str, Any]) -> None:
        try:
            if event == "pull_request" and payload.get("action") in PR_ACTIONS:
                await self.on_pull_request(payload)
            elif event == "issue_comment" and payload.get("action") == "created":
                await self.on_comment(payload)
            elif event == "pull_request_review_comment" and payload.get("action") == "created":
                await self.on_review_comment(payload)
            elif event in {"check_run", "check_suite"} and payload.get("action") == "rerequested":
                await self.on_rerun(payload, payload[event]["pull_requests"])
        except Exception:
            log.exception("failed to handle %s event", event)

    async def allowed(self, repo: str) -> bool:
        owner = repo.split("/")[0]
        config = await self.store.get_config()
        if config["paused"]:
            log.info("globally paused")
            return False
        if owner not in config["allowlist"]:
            log.info("owner %s not on the allowlist", owner)
            return False
        if not (await self.store.repo_settings(repo)).get("enabled", True):
            log.info("%s is switched off on the dashboard", repo)
            return False
        return True

    async def within_budget(self, owner: str) -> bool:
        spent, cap = await self.store.spent_usd(owner), await self.store.cap_usd(owner)
        if spent >= cap:
            log.warning("%s reached its monthly cap ($%.2f of $%.2f)", owner, spent, cap)
        return spent < cap

    async def on_rerun(self, payload: dict[str, Any], prs: list[dict]) -> None:
        """Someone pressed Re-run on redpen's check."""
        repo = payload["repository"]["full_name"]
        if not await self.allowed(repo):
            return
        gh = await self.github(payload["installation"]["id"])
        if await gh.permission(repo, payload["sender"]["login"]) not in WRITERS:
            return
        for number in (pr["number"] for pr in prs):
            await self.store.set_pr_paused(repo, number, False)
            pr = await gh.pull(repo, number)
            await self.on_pull_request(
                {**payload, "action": "opened", "pull_request": pr}, requested=True
            )

    async def still_open(self, repo: str, number: int, unread: set[str]) -> list[dict]:
        """Must-fix findings from the last review, in files this one does not read. A push is
        reviewed on its own, so without these an unrelated push would look safe to merge."""
        if not unread:
            return []
        done = [r for r in await self.store.pr_reviews(repo, number) if r.get("status") == "done"]
        last = max(done, key=lambda r: r["at"], default={})
        return [f for f in last.get("open", []) if f["path"] in unread]

    async def on_pull_request(self, payload: dict[str, Any], requested: bool = False) -> None:
        """requested: a collaborator asked for this review, so outside authors are fine."""
        repo = payload["repository"]["full_name"]
        owner = payload["repository"]["owner"]["login"]
        pr = payload["pull_request"]
        if not await self.allowed(repo) or await self.store.pr_paused(repo, pr["number"]):
            return
        if not requested and pr.get("author_association") not in TRUSTED:
            log.info("skipping %s#%s from outside author", repo, pr["number"])
            return
        config = await self.store.get_config()
        saved = dashboard_config(config, await self.store.repo_settings(repo))
        if not requested and (
            saved.when == "ask" or (saved.when == "open" and payload["action"] == "synchronize")
        ):
            return
        gh = await self.github(payload["installation"]["id"])
        # Read config from the base branch so a PR cannot switch its own review off.
        cfg = parse_config(await gh.file_text(repo, CONFIG_PATH, pr["base"]["sha"]), saved)
        if memories := await self.store.memories(repo):
            cfg.instructions = "\n".join(
                filter(None, [cfg.instructions, *(f"- {m}" for m in memories)])
            )
        if not cfg.enabled or (pr.get("draft") and cfg.skip_drafts and not requested):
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

        files, unread = await files_to_review(gh, payload, cfg)
        still_open = await self.still_open(repo, pr["number"], unread)
        if not files:  # nothing to read, but the new commit still needs its check
            nothing = {"found": [], "must_fix": 0, "summary": "No changes that redpen reads."}
            result = check_result(nothing | {"open": still_open}, cfg.fail_check)
            url = f"https://github.com/{repo}/pull/{pr['number']}"
            await gh.finish_check(repo, await gh.start_check(repo, pr["head"]["sha"], url), *result)
            return

        meter, started = Meter(), time.monotonic()
        review_id = await self.store.start_review(
            {
                "repo": repo,
                "number": pr["number"],
                "title": pr["title"],
                "author": pr["user"]["login"],
                "sha": pr["head"]["sha"],
                "model": config.get("model") or self.settings.model,
            }
        )
        result = {"status": "failed"}
        try:
            result = await review_pull_request(
                gh,
                self.model(config),
                payload,
                files,
                cfg,
                self.settings.public_url,
                self.sandbox,
                [meter],
                self.settings.command_prefix,
                still_open,
            )
        finally:  # a failed review still cost money
            usd = self.cost_usd(meter, config)
            await self.store.add_spend(owner, usd)
            result |= {
                "usd": usd,
                "seconds": round(time.monotonic() - started),
                "tokens": meter.input_tokens + meter.output_tokens,
            }
            await self.store.finish_review(review_id, result)
        log.info("reviewed %s#%s: %d findings, $%.4f", repo, pr["number"], result["findings"], usd)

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
        if not await self.allowed(repo):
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
        config = await self.store.get_config()
        meter = Meter()
        try:
            reply = await answer(
                self.model(config),
                question,
                thread,
                code[:MAX_CODE_CHARS],
                await self.store.memories(repo),
                [meter],
            )
        finally:
            await self.store.add_spend(owner, self.cost_usd(meter, config))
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
        if not await self.allowed(repo) or not await self.within_budget(owner):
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
