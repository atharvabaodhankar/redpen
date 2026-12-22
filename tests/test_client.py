import base64

import httpx
import pytest
import respx

from redpen.github.client import GitHubClient

API = "https://api.github.com"


@pytest.fixture
async def gh():
    async with httpx.AsyncClient() as http:
        yield GitHubClient(http, "tok", API)


@respx.mock
async def test_file_text_missing_returns_none(gh):
    respx.get(f"{API}/repos/o/r/contents/.redpen.yml").mock(return_value=httpx.Response(404))
    assert await gh.file_text("o/r", ".redpen.yml", "main") is None


@respx.mock
async def test_file_text_decodes(gh):
    content = base64.b64encode(b"enabled: true\n").decode()
    respx.get(f"{API}/repos/o/r/contents/a.yml").mock(
        return_value=httpx.Response(200, json={"content": content})
    )
    assert await gh.file_text("o/r", "a.yml", "main") == "enabled: true\n"


@respx.mock
async def test_diff_uses_diff_media_type(gh):
    route = respx.get(f"{API}/repos/o/r/pulls/3").mock(return_value=httpx.Response(200, text="d"))
    assert await gh.pr_diff("o/r", 3) == "d"
    assert route.calls[0].request.headers["Accept"] == "application/vnd.github.diff"
    assert route.calls[0].request.headers["Authorization"] == "Bearer tok"
