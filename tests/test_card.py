from fastapi.testclient import TestClient

from redpen.main import create_app
from tests.fakes import FakeBot


def test_card_escapes_author_and_shows_verdict():
    with TestClient(create_app(FakeBot())) as client:
        resp = client.get("/card.svg", params={"author": "<script>", "must": 2, "risk": "high"})
    assert resp.headers["content-type"].startswith("image/svg+xml")
    assert "<script>" not in resp.text and "&lt;script&gt;" in resp.text
    assert "2 things to fix" in resp.text and "High risk" in resp.text


def test_card_rejects_bad_numbers_and_unknown_risk():
    with TestClient(create_app(FakeBot())) as client:
        assert client.get("/card.svg", params={"must": -1}).status_code == 422
        assert "Low risk" in client.get("/card.svg", params={"risk": "x"}).text
