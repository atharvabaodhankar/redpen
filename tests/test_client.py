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


@respx.mock
async def test_issue_comments_reads_last_page(gh):
    url = f"{API}/repos/o/r/issues/1/comments"
    # respx matches params as a subset, so the more specific route goes first
    respx.get(url, params={"page": "3"}).mock(return_value=httpx.Response(200, json=[{"id": 250}]))
    respx.get(url).mock(
        return_value=httpx.Response(
            200, json=[{"id": 1}], headers={"Link": f'<{url}?per_page=100&page=3>; rel="last"'}
        )
    )
    assert await gh.issue_comments("o/r", 1) == [{"id": 250}]


@respx.mock
async def test_check_runs_and_a_missing_permission_is_not_fatal(gh):
    runs = respx.post(f"{API}/repos/o/r/check-runs")
    runs.mock(return_value=httpx.Response(201, json={"id": 7}))
    done = respx.patch(f"{API}/repos/o/r/check-runs/7").mock(return_value=httpx.Response(200))
    assert await gh.start_check("o/r", "abc", "https://x") == 7
    await gh.finish_check("o/r", 7, "success", "Nothing to fix", "text")
    assert b'"conclusion":"success"' in done.calls[0].request.content
    runs.mock(return_value=httpx.Response(403))
    assert await gh.start_check("o/r", "abc", "https://x") is None
    await gh.finish_check("o/r", None, "success", "t", "s")
    done.mock(return_value=httpx.Response(500))
    await gh.finish_check("o/r", 7, "success", "t", "s")
