"""In-memory stand-ins for GitHub so the bot can be tested without credentials."""

from types import SimpleNamespace

import httpx

from redpen.bot import Bot
from redpen.config import Settings
from redpen.store import MemoryStore
from tests.helpers import make_tarball


class FakeGitHub:
    def __init__(self, files: dict[str, str] | None = None, diff: str = "", permission="write"):
        self.files = files or {}
        self.diff = diff
        self.perm = permission
        self.comments: list[tuple[str, int, str]] = []
        self.reviews: list[dict] = []
        self.summaries: list[str] = []  # what the "working" comment became
        self.reactions: list[tuple[int, str]] = []
        self.checks: list[dict] = []
        self.push_diff: str | None = None
        self.repo_files: dict[str, str] | None = None  # None: tarball unavailable
        self.thread: list[dict] = []
        self.replies: list[tuple[int, str]] = []

    async def pr_diff(self, repo, number):
        return self.diff

    async def compare_diff(self, repo, base, head):
        if self.push_diff is None:
            raise httpx.HTTPStatusError("gone", request=None, response=httpx.Response(404))
        return self.push_diff

    async def file_text(self, repo, path, ref):
        return self.files.get(path)

    async def comment(self, repo, number, body):
        self.comments.append((repo, number, body))
        return len(self.comments)

    async def edit_comment(self, repo, comment_id, body):
        self.summaries.append(body)

    async def review(self, repo, number, commit_id, body, comments):
        self.reviews.append({"commit_id": commit_id, "body": body, "comments": comments})

    async def start_check(self, repo, sha, url):
        self.checks.append({"sha": sha, "url": url})
        return len(self.checks)

    async def finish_check(self, repo, check_id, conclusion, title, summary):
        done = {"conclusion": conclusion, "title": title, "summary": summary}
        self.checks[check_id - 1] |= done

    async def permission(self, repo, user):
        return self.perm

    async def tarball(self, repo, ref):
        if self.repo_files is None:
            raise httpx.HTTPStatusError("no", request=None, response=httpx.Response(404))
        return make_tarball(self.repo_files)

    async def issue_comments(self, repo, number):
        return self.thread

    async def review_comments(self, repo, number):
        return self.thread

    async def review_comment(self, repo, comment_id):
        return next(c for c in self.thread if c["id"] == comment_id)

    async def reply_review_comment(self, repo, number, comment_id, body):
        self.replies.append((comment_id, body))

    async def pull(self, repo, number):
        return pr_payload(number=number, repo=repo)["pull_request"]

    async def react(self, repo, comment_id, content="+1"):
        self.reactions.append((comment_id, content))


class FakeBot(Bot):
    def __init__(self, gh: FakeGitHub | None = None, model=None, store=None, **settings):
        store = store or MemoryStore(allowlist=["o"])
        super().__init__(Settings(github_webhook_secret="s3cret", **settings), None, store)
        self.gh = gh or FakeGitHub()
        self.fake_model = model

    async def github(self, installation_id):
        return self.gh

    def model(self, config):
        return self.fake_model

    async def repos(self):
        return [
            {"full_name": "o/r", "private": True, "description": "", "checks": True}
            | {"manage_url": "https://gh/i/9", "app_slug": "redpen-o"}
        ]

    async def installation_for(self, repo):
        return 9


def pr_payload(
    action="opened", number=1, draft=False, repo="o/r", sender="alice", association="OWNER"
):
    return {
        "action": action,
        "installation": {"id": 9},
        "repository": {"full_name": repo, "owner": {"login": repo.split("/")[0]}},
        "sender": {"login": sender},
        "pull_request": {
            "number": number,
            "draft": draft,
            "title": "Add thing",
            "body": "",
            "head": {"sha": "abc123", "ref": "feature"},
            "base": {"sha": "def456", "ref": "main", "repo": {"full_name": repo}},
            "state": "open",
            "user": {"login": sender},
            "author_association": association,
        },
    }


class FakeModel:
    """Returns canned structured output, standing in for a real chat model."""

    def __init__(self, review, input_tokens=1000, output_tokens=200):
        self.review = review
        self.usage = {"input_tokens": input_tokens, "output_tokens": output_tokens}
        self.prompts: list = []

    def with_structured_output(self, schema, include_raw=False):
        return self

    async def ainvoke(self, messages, config=None):
        self.prompts.append(messages)
        for cb in (config or {}).get("callbacks", []):
            cb.input_tokens += self.usage["input_tokens"]  # what a real model call reports
            cb.output_tokens += self.usage["output_tokens"]
        raw = SimpleNamespace(usage_metadata=self.usage)
        return {"raw": raw, "parsed": self.review, "parsing_error": None}


def comment_payload(
    body, sender="alice", number=1, repo="o/r", sender_type="User", association="COLLABORATOR"
):
    return {
        "action": "created",
        "installation": {"id": 9},
        "repository": {"full_name": repo, "owner": {"login": repo.split("/")[0]}},
        "issue": {"number": number, "pull_request": {"url": "x"}, "user": {"login": "pr-author"}},
        "comment": {
            "id": 55,
            "body": body,
            "user": {"login": sender, "type": sender_type},
            "author_association": association,
        },
        "sender": {"login": sender, "type": sender_type},
    }


def review_reply_payload(
    body, root_id=100, sender="alice", sender_type="User", association="COLLABORATOR"
):
    p = pr_payload(sender=sender)
    p["pull_request"]["user"] = {"login": "pr-author"}
    return p | {
        "action": "created",
        "comment": {
            "id": 101,
            "in_reply_to_id": root_id,
            "body": body,
            "user": {"login": sender, "type": sender_type},
            "author_association": association,
        },
    }
