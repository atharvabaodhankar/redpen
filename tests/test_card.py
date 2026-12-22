import re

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


def test_working_card_uses_the_commit_bits_and_escapes_input():
    with TestClient(create_app(FakeBot())) as client:
        svg = client.get("/working.svg", params={"author": "<b>", "sha": "f0<x", "files": 1}).text
    assert "<b>" not in svg and "<x" not in svg and "1 file " in svg
    assert re.findall(r">([01])</text>", svg) == list("1111" + "0" * 156)
