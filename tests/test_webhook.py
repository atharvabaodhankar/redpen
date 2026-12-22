import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from redpen.main import create_app
from tests.fakes import FakeBot, pr_payload


def post(client, event, payload, secret="s3cret"):
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        "/webhook",
        content=body,
        headers={"X-GitHub-Event": event, "X-Hub-Signature-256": sig},
    )


def test_rejects_bad_signature():
    with TestClient(create_app(FakeBot())) as client:
        assert post(client, "pull_request", pr_payload(), secret="wrong").status_code == 401


def test_hello_comment_on_opened_pr():
    bot = FakeBot()
    with TestClient(create_app(bot)) as client:
        assert post(client, "pull_request", pr_payload()).status_code == 202
    assert bot.gh.comments and "redpen" in bot.gh.comments[0][2]


def test_ignores_other_events():
    bot = FakeBot()
    with TestClient(create_app(bot)) as client:
        post(client, "push", {"ref": "main"})
    assert bot.gh.comments == []
