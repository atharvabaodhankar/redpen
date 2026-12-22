import time

import pytest
from fastapi.testclient import TestClient

from redpen.main import create_app
from redpen.store import MemoryStore
from tests.fakes import FakeBot


async def seeded_store():
    store = MemoryStore(allowlist=["o", "<b>"], default_cap_usd=1.0)
    await store.add_spend("o", 0.95)
    await store.record_review(
        {"repo": "o/r", "number": 4, "author": "alice", "findings": 3, "must_fix": 2, "usd": 0.01}
    )
    store.reviews.append(
        {"at": time.time() - 90 * 86400, "repo": "o/r", "number": 1, "must_fix": 7}
    )  # an old one, not this month
    return store


async def test_dashboard_needs_token_and_renders():
    bot = FakeBot(store=await seeded_store(), dashboard_token="t0ken")
    with TestClient(create_app(bot)) as client:
        assert client.get("/dashboard").status_code == 401
        assert client.get("/dashboard", auth=("admin", "nope")).status_code == 401
        html = client.get("/dashboard", auth=("admin", "t0ken")).text
    assert "<h1>2 bugs" in html  # the headline counts this month only
    assert "At limit" in html and "o/r#4" in html
    assert "&lt;b&gt;" in html  # owner names are escaped


async def test_dashboard_off_without_token():
    with TestClient(create_app(FakeBot())) as client:
        assert client.get("/dashboard", auth=("a", "b")).status_code == 404


AUTH = ("admin", "t0ken")
SAME_SITE = {"origin": "http://testserver"}


async def test_dashboard_buttons_change_settings():
    store = MemoryStore(allowlist=["o"])
    with TestClient(create_app(FakeBot(store=store, dashboard_token="t0ken"))) as client:

        def click(**form):
            return client.post("/dashboard", data=form, auth=AUTH, headers=SAME_SITE)

        assert "Resume reviews" in click(do="pause").text
        assert store.config["paused"] is True
        click(do="resume")
        click(do="allow", owner="friend")
        click(do="cap", owner="friend", usd="2.5")
        click(do="cap", owner="default", usd="0.5")
        click(do="disallow", owner="o")
    assert store.config == {"allowlist": ["friend"], "paused": False, "default_cap_usd": 0.5}
    assert store.caps == {"friend": 2.5}


@pytest.mark.parametrize(
    ("auth", "headers", "form", "status"),
    [
        (("admin", "nope"), SAME_SITE, {"do": "pause"}, 401),
        (AUTH, {"origin": "https://evil.example"}, {"do": "pause"}, 403),
        (AUTH, {}, {"do": "pause"}, 403),
        (AUTH, SAME_SITE, {"do": "drop"}, 422),
        (AUTH, SAME_SITE, {"do": "allow", "owner": "a/b"}, 422),
        (AUTH, SAME_SITE, {"do": "cap", "owner": "o", "usd": "nan"}, 422),
        (AUTH, SAME_SITE, {"do": "cap", "owner": "o", "usd": "101"}, 422),
    ],
)
async def test_dashboard_refuses_bad_changes(auth, headers, form, status):
    store = MemoryStore(allowlist=["o"])
    before = dict(store.config)
    with TestClient(create_app(FakeBot(store=store, dashboard_token="t0ken"))) as client:
        assert (
            client.post("/dashboard", data=form, auth=auth, headers=headers).status_code == status
        )
    assert store.config == before and store.caps == {}
