"""In-memory stand-ins for GitHub so the bot can be tested without credentials."""

from redpen.bot import Bot
from redpen.config import Settings


class FakeGitHub:
    def __init__(self, files: dict[str, str] | None = None, diff: str = "", permission="write"):
        self.files = files or {}
        self.diff = diff
        self.perm = permission
        self.comments: list[tuple[str, int, str]] = []
        self.reviews: list[dict] = []

    async def pr_diff(self, repo, number):
        return self.diff

    async def file_text(self, repo, path, ref):
        return self.files.get(path)

    async def comment(self, repo, number, body):
        self.comments.append((repo, number, body))

    async def review(self, repo, number, commit_id, body, comments):
        self.reviews.append({"commit_id": commit_id, "body": body, "comments": comments})

    async def permission(self, repo, user):
        return self.perm


class FakeBot(Bot):
    def __init__(self, gh: FakeGitHub | None = None, model=None, **settings):
        super().__init__(Settings(github_webhook_secret="s3cret", **settings), http=None)
        self.gh = gh or FakeGitHub()
        self.fake_model = model

    async def github(self, installation_id):
        return self.gh

    def model(self):
        return self.fake_model


def pr_payload(action="opened", number=1, draft=False, repo="o/r", sender="alice"):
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
            "base": {"sha": "def456", "ref": "main"},
            "user": {"login": sender},
        },
    }


class FakeModel:
    """Returns canned structured output, standing in for a real chat model."""

    def __init__(self, review):
        self.review = review
        self.prompts: list = []

    def with_structured_output(self, schema):
        return self

    async def ainvoke(self, messages):
        self.prompts.append(messages)
        return self.review
