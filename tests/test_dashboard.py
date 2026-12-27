import time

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
    assert '<div class="value">2</div>' in html  # hero counts this month only
    assert "At limit" in html and "o/r#4" in html
    assert "<b>" not in html.split("<main>")[1].replace("<b>redpen", "")  # owner escaped


async def test_dashboard_off_without_token():
    with TestClient(create_app(FakeBot())) as client:
        assert client.get("/dashboard", auth=("a", "b")).status_code == 404
