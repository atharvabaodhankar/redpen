import logging

from fastapi.testclient import TestClient

from redpen.main import create_app


def test_healthz():
    client = TestClient(create_app())
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_request_urls_are_not_logged():
    """GitHub's tarball URL carries a token, so it must not reach the logs."""
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)
