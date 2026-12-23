import re
import time
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from redpen.config import Settings
from redpen.llm import MODELS
from redpen.main import create_app
from redpen.schema import Review
from redpen.store import MemoryStore
from redpen.web.routes import new_session, pages, valid_session
from redpen.web.views import code, costs, money, overview, tidy
from tests.fakes import FakeBot, FakeGitHub, FakeModel
from tests.test_review_flow import DIFF

PASSWORD = "t0ken"
HERE = {"origin": "https://testserver"}
GITHUB = {
    "github_client_id": "Iv1",
    "github_client_secret": "shh",
    "dashboard_users": "Alice, bob",
    "public_url": "https://testserver",
}


def client_for(store=None, signed_in=True, **bot_args):
    bot = FakeBot(store=store, **{"dashboard_token": PASSWORD} | bot_args)
    bot.http = httpx.AsyncClient()
    client = TestClient(create_app(bot), base_url="https://testserver")
    if signed_in:
        client.cookies.set("session", new_session(bot.settings))
    return client


def click(client, **form):
    return client.post("/dashboard/do", data=form, headers=HERE)


async def store_with_reviews() -> MemoryStore:
    store = MemoryStore(allowlist=["o"])
    done = await store.start_review(
        {"repo": "o/r", "number": 4, "title": "<script>x</script>", "author": "a", "sha": "abc"}
    )
    found = {
        "path": "a.py",
        "line": 3,
        "severity": "must_fix",
        "title": "Breaks on `None`",
        "problem": "<b>bad</b>",
        "fix": "Check it",
        "proven": True,
    }
    await store.finish_review(
        done,
        {"status": "done", "findings": 1, "must_fix": 1, "should_fix": 0, "proven": 1}
        | {"usd": 0.01, "seconds": 70, "found": [found], "summary": "Adds a thing."},
    )
    # Saved by an older version: no title, status or details.
    store.reviews.append(
        {"id": "2", "at": time.time() - 60, "repo": "o/r", "number": 1, "findings": 2}
        | {"must_fix": 0, "author": "a", "usd": 0.02}
    )
    await store.start_review({"repo": "o/r", "number": 5, "title": "Now", "author": "a"})
    await store.add_memory("o/r", "Use tabs & spaces")
    await store.set_pr_paused("o/r", 9, True)
    return store


PAGES = ["", "/reviews", "/reviews/1", "/reviews/2", "/reviews/3", "/repos", "/repos/o/r"]
PAGES += ["/rules", "/costs", "/costs?days=90", "/settings", "/jump", "?days=90"]


@pytest.mark.parametrize("filled", [True, False])
@pytest.mark.parametrize("page", PAGES)
async def test_every_page_renders(page, filled):
    store = await store_with_reviews() if filled else MemoryStore()
    with client_for(store) as client:
        answer = client.get(f"/dashboard{page}")
    if not filled and page.startswith("/reviews/"):
        assert answer.status_code == 404
        return
    assert answer.status_code == 200
    assert "<script>x" not in answer.text and "<b>bad" not in answer.text
    assert "default-src 'none'" in answer.headers["content-security-policy"]


async def test_signing_in():
    with client_for(signed_in=False) as client:
        assert client.get("/dashboard", follow_redirects=False).headers["location"] == "/login"
        assert click(client, do="pause").url.path == "/login"
        wrong = client.post("/login", data={"password": "nope"}, headers=HERE)
        assert wrong.status_code == 401 and "session" not in client.cookies
        client.post("/login", data={"password": PASSWORD}, headers=HERE)
        assert client.get("/dashboard").url.path == "/dashboard"
        client.post("/logout", headers=HERE)
        assert client.get("/dashboard").url.path == "/login"


def github_sign_in(client, login="alice", token="gho_1"):
    """Press the button, then come back from GitHub as this user."""
    asked = client.get("/login/github", follow_redirects=False).headers["location"]
    query = parse_qs(urlsplit(asked).query)
    assert query["redirect_uri"] == ["https://testserver/login/github/done"]
    with respx.mock:
        answer = {"access_token": token} if token else {"error": "bad_verification_code"}
        respx.post("https://github.com/login/oauth/access_token").respond(json=answer)
        respx.get("https://api.github.com/user").respond(json={"login": login})
        back = f"/login/github/done?code=c&state={query['state'][0]}"
        return client.get(back, follow_redirects=False)


async def test_signing_in_with_github():
    with client_for(signed_in=False, dashboard_token="", **GITHUB) as client:
        assert "Sign in with GitHub" in client.get("/login").text
        assert github_sign_in(client, "ALICE").headers["location"] == "/dashboard"
        assert client.get("/dashboard").url.path == "/dashboard"
        assert "alice, bob" in client.get("/dashboard/settings").text


@pytest.mark.parametrize(("login", "token", "status"), [("mallory", "gho_1", 403), ("", "", 502)])
async def test_github_sign_in_refuses(login, token, status):
    with client_for(signed_in=False, **GITHUB) as client:
        assert github_sign_in(client, login, token).status_code == status
        # An answer this browser did not ask for: someone else's code, or a replayed link.
        for query in ["", "?code=c&state=", "?code=c&state=forged"]:
            assert client.get(f"/login/github/done{query}").status_code == 400
        assert client.get("/dashboard").url.path == "/login"


async def test_an_empty_password_never_signs_in():
    with client_for(signed_in=False, dashboard_token="", **GITHUB) as client:
        assert client.post("/login", data={"password": ""}, headers=HERE).status_code == 401
        assert 'type="password"' not in client.get("/login").text


def test_session_is_signed_and_expires(monkeypatch):
    ours = Settings(dashboard_token=PASSWORD, **GITHUB)
    for user in ["", "alice"]:
        cookie = new_session(ours, user)
        name, expires, signature = cookie.split(".")
        assert valid_session(cookie, ours)
        assert not valid_session(f"{name}.9999999999.{signature}", ours)
        assert not valid_session(f"bob.{expires}.{signature}", ours)
    changed = {"dashboard_token": "new password", "github_client_secret": "new"}
    for other in [Settings(**{**GITHUB, **changed}), Settings()]:  # Settings(): both keys empty
        assert not valid_session(new_session(ours), other)
        assert not valid_session(new_session(ours, "alice"), other)
        assert not valid_session(new_session(Settings(), "alice"), other)
    assert not valid_session(new_session(ours, "mallory"), ours)  # taken off the list
    assert not valid_session("", ours) and not valid_session("é.é.é", ours)
    monkeypatch.setattr(time, "time", lambda: 9_999_999_999)
    assert not valid_session(cookie, ours)


async def test_dashboard_is_off_without_a_password():
    with TestClient(create_app(FakeBot())) as client:
        assert client.get("/dashboard").status_code == client.get("/login").status_code == 404


@pytest.mark.parametrize("headers", [{}, {"origin": "https://evil.example"}, {"origin": "null"}])
async def test_changes_must_come_from_our_own_page(headers):
    store = MemoryStore(allowlist=["o"])
    with client_for(store) as client:
        for path, form in [("/dashboard/do", {"do": "pause"}), ("/login", {"password": PASSWORD})]:
            assert client.post(path, data=form, headers=headers).status_code == 403
    assert store.config["paused"] is False


async def test_a_custom_domain_in_front_works():
    store = MemoryStore(allowlist=["o"])
    with client_for(store, public_url="https://redpen.example") as client:
        for origin, status in [("https://redpen.example", 200), ("https://evil.example", 403)]:
            form, headers = {"password": PASSWORD}, {"origin": origin}
            assert client.post("/login", data=form, headers=headers).status_code == status


async def test_buttons_change_settings():
    store = MemoryStore(allowlist=["o"])
    model = list(MODELS)[1]
    review = {"when": "open", "post": "must_fix", "proofs": "on", "ignore": " docs/* \n\n*.svg"}
    with client_for(store) as client:
        assert "redpen is paused" in click(client, do="pause").text
        click(client, do="resume")
        click(client, do="allow", owner="friend")
        click(client, do="disallow", owner="o")
        click(client, do="cap", owner="friend", usd="2.5")
        click(client, do="default_cap", usd="0.5")
        click(client, do="model", model=model, effort="high")
        click(client, do="defaults", instructions="Be kind", **review)
        click(client, do="repo_switch", repo="o/r")
        click(client, do="repo_settings", repo="o/r", use="own", **review)
        click(client, do="repo_settings", repo="o/s", use="default", **review)
        click(client, do="remember", repo="o/r", note="Use  tabs")
        click(client, do="remember", repo="o/r", note="Old rule")
        click(client, do="forget", repo="o/r", note="Old rule")
        click(client, do="pr_pause", pr="o/r#7")
    saved = {
        "when": "open",
        "post": "must_fix",
        "skip_drafts": False,
        "proofs": True,
        "fail_check": False,
    }
    saved |= {"ignore": ["docs/*", "*.svg"], "instructions": ""}
    assert store.config == {
        "allowlist": ["friend"],
        "paused": False,
        "default_cap_usd": 0.5,
        "model": model,
        "effort": "high",
        "review": saved | {"instructions": "Be kind"},
    }
    assert store.caps == {"friend": 2.5}
    assert store.repos == {"o/r": {"enabled": False, "review": saved}, "o/s": {"review": None}}
    assert store.memory == {"o/r": ["Use tabs"]}
    assert await store.paused_prs() == [("o/r", 7)]


@pytest.mark.parametrize(
    "form",
    [
        {"do": "allow", "owner": "a/b"},
        {"do": "cap", "owner": "o", "usd": "nan"},
        {"do": "cap", "owner": "o", "usd": "101"},
        {"do": "default_cap", "usd": "-1"},
        {"do": "model", "model": "openai:other", "effort": "low"},
        {"do": "defaults", "when": "never", "post": "must_fix"},
        {"do": "repo_switch", "repo": "o/../x"},
        {"do": "remember", "repo": "o/r", "note": "  "},
        {"do": "pr_pause", "pr": "https://evil.example/o/r/pull/1"},
    ],
)
async def test_bad_values_change_nothing_and_say_why(form):
    store = MemoryStore(allowlist=["o"])
    before = dict(store.config)
    with client_for(store) as client:
        assert 'class="toast error"' in click(client, **form).text
        assert click(client, do="drop").status_code == 422
    assert store.config == before
    assert not (store.caps or store.repos or store.memory or store.paused)


@pytest.mark.parametrize("allowed", [True, False])
async def test_reviews_a_pull_request_on_demand(allowed):
    gh = FakeGitHub(diff=DIFF)
    review = Review(summary="Adds x.", walkthrough=[], risks=[], findings=[])
    store = MemoryStore(allowlist=["o"] if allowed else [])
    await store.set_pr_paused("o/r", 3, True)
    with client_for(store, gh=gh, model=FakeModel(review)) as client:
        text = click(client, do="review", pr="https://github.com/o/r/pull/3/files").text
    if allowed:
        assert "Reviewing o/r#3" in text and "Nothing to fix" in gh.summaries[0]
        assert store.reviews[0]["status"] == "done" and not await store.pr_paused("o/r", 3)
    else:
        assert "be reviewed" in text and not gh.comments and not store.reviews


def test_code_filter_escapes_first():
    assert code("`<i>` & `b`") == "<code>&lt;i&gt;</code> &amp; <code>b</code>"


def test_overview_compares_with_the_period_before():
    now = datetime(2026, 12, 22, 12, tzinfo=UTC).timestamp()
    day = 86400

    def saved(days_ago, must, **more):
        r = {"id": "x", "repo": "o/r", "number": 1, "at": now - days_ago * day, "usd": 0.5}
        return tidy(r | {"must_fix": must, "findings": must + 1, "seconds": 60} | more, now)

    reviews = [saved(0, 2, proven=1), saved(6, 1), saved(7, 4), saved(20, 9)]
    o = overview(reviews, 7, now, UTC)
    assert (o["now"]["reviews"], o["now"]["must"], o["now"]["usd"]) == (2, 3, 1.0)
    assert (o["before"]["reviews"], o["before"]["must"]) == (1, 4)
    assert [c["total"] for c in o["columns"]] == [2, 0, 0, 0, 0, 0, 3]
    assert o["columns"][0]["name"] == "16 Dec" and o["repos"] == [("o/r", 5)]
    assert sum(c["reviews"] for c in overview(reviews, 90, now, UTC)["columns"]) == 4


def test_costs_add_up():
    now = datetime(2026, 12, 22, 12, tzinfo=UTC).timestamp()

    def saved(days_ago, usd, **more):
        r = {"id": "x", "repo": "o/r", "number": 1, "at": now - days_ago * 86400, "usd": usd}
        return tidy(r | {"tokens": 100} | more, now)

    spend = {("o", "2026-12"): 0.75, ("p", "2026-12"): 0.25, ("o", "2026-11"): 0.5}
    reviews = [saved(0, 0.25, model="m"), saved(1, 0.5, repo="o/s"), saved(40, 0.5)]
    running = tidy({"id": "y", "repo": "o/r", "number": 2, "at": now, "status": "running"}, now)
    c = costs(spend, [running, *reviews], 7, now, UTC)
    assert (c["total"], c["month"], c["other"]) == (1.5, 1.0, 0.25)
    assert c["months"] == [("December 2026", 1.0), ("November 2026", 0.5)]
    assert (c["reviews"], c["tokens"], c["period"]) == (3, 300, 0.75)
    assert [d["usd"] for d in c["columns"]] == [0, 0, 0, 0, 0, 0.5, 0.25]
    assert c["repos"] == [("o/s", 0.5), ("o/r", 0.25)] and c["models"] == [("", 0.5), ("m", 0.25)]
    assert [r["usd"] for r in c["dearest"]] == [0.5, 0.25] and c["top"] == 0.6
    assert costs({}, [], 90, now, UTC)["total"] == 0


def test_money_never_rounds_a_cost_to_nothing():
    assert [money(n) for n in (0, 0.0001, 0.0018, 0.25)] == ["$0.00", "<$0.001", "$0.002", "$0.25"]


@pytest.mark.parametrize(("cookie", "sent"), [("light", True), ("dark", True), ("x", False)])
async def test_light_and_dark_are_remembered(cookie, sent):
    with client_for() as client:
        client.cookies.set("theme", cookie)
        for page in ("/dashboard", "/login", "/dashboard/nope"):
            assert (f'data-theme="{cookie}"' in client.get(page).text) is sent


def test_a_review_that_lost_its_server_is_shown_as_failed():
    now = time.time()
    r = {"id": "1", "repo": "o/r", "number": 1, "status": "running", "at": now - 3600}
    assert tidy(r, now)["status"] == "failed"
    assert tidy(r | {"at": now - 60}, now)["status"] == "running"


def test_every_icon_exists():
    source = "".join(
        pages.loader.get_source(pages, name)[0]
        for name in pages.list_templates()
        if name.endswith((".html", ".svg"))
    )
    drawn = set(re.findall(r'<g id="i-([\w-]+)"', source))
    used = set(re.findall(r'icon\("([\w-]+)"\)', source)) | {"overview", "reviews", "repos"}
    assert used | {"rules", "settings"} <= drawn
