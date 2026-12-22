import base64
import logging
from typing import Any

import httpx

log = logging.getLogger(__name__)


class GitHubClient:
    """Thin wrapper over the GitHub REST calls redpen needs, for one installation."""

    def __init__(
        self, http: httpx.AsyncClient, token: str, api_url: str = "https://api.github.com"
    ):
        self._http = http
        self._api = api_url.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        headers = {**self._headers, **kwargs.pop("headers", {})}
        resp = await self._http.request(method, f"{self._api}{path}", headers=headers, **kwargs)
        resp.raise_for_status()
        return resp

    async def pr_diff(self, repo: str, number: int) -> str:
        resp = await self._request(
            "GET",
            f"/repos/{repo}/pulls/{number}",
            headers={"Accept": "application/vnd.github.diff"},
        )
        return resp.text

    async def compare_diff(self, repo: str, base: str, head: str) -> str:
        resp = await self._request(
            "GET",
            f"/repos/{repo}/compare/{base}...{head}",
            headers={"Accept": "application/vnd.github.diff"},
        )
        return resp.text

    async def file_text(self, repo: str, path: str, ref: str) -> str | None:
        """File contents at a ref, or None if it does not exist."""
        try:
            resp = await self._request("GET", f"/repos/{repo}/contents/{path}", params={"ref": ref})
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return None
            raise
        return base64.b64decode(resp.json()["content"]).decode(errors="replace")

    async def comment(self, repo: str, number: int, body: str) -> int:
        """Post a comment on the PR and return its id."""
        path = f"/repos/{repo}/issues/{number}/comments"
        return (await self._request("POST", path, json={"body": body})).json()["id"]

    async def edit_comment(self, repo: str, comment_id: int, body: str) -> None:
        path = f"/repos/{repo}/issues/comments/{comment_id}"
        await self._request("PATCH", path, json={"body": body})

    async def review(
        self, repo: str, number: int, commit_id: str, body: str, comments: list[dict]
    ) -> None:
        await self._request(
            "POST",
            f"/repos/{repo}/pulls/{number}/reviews",
            json={"commit_id": commit_id, "body": body, "event": "COMMENT", "comments": comments},
        )

    async def start_check(self, repo: str, sha: str, url: str) -> int | None:
        """Show the review in the PR's list of checks. The review goes on without it: an App
        installed before redpen had checks does not have the permission yet."""
        body = {"name": "redpen", "head_sha": sha, "status": "in_progress", "details_url": url}
        body["output"] = {"title": "Reading the change", "summary": "The result replaces this."}
        try:
            resp = await self._request("POST", f"/repos/{repo}/check-runs", json=body)
        except httpx.HTTPError as e:
            log.warning("no check on %s (does the App have the Checks permission?): %r", repo, e)
            return None
        return resp.json()["id"]

    async def finish_check(
        self, repo: str, check_id: int | None, conclusion: str, title: str, summary: str
    ) -> None:
        if check_id is None:
            return
        body = {"status": "completed", "conclusion": conclusion}
        body["output"] = {"title": title, "summary": summary}
        try:
            await self._request("PATCH", f"/repos/{repo}/check-runs/{check_id}", json=body)
        except httpx.HTTPError as e:  # the review itself is already posted
            log.warning("could not finish the check on %s: %r", repo, e)

    async def permission(self, repo: str, user: str) -> str:
        """The user's permission on the repo: admin, maintain, write, triage, read or none."""
        resp = await self._request("GET", f"/repos/{repo}/collaborators/{user}/permission")
        return resp.json()["permission"]

    async def pull(self, repo: str, number: int) -> dict:
        return (await self._request("GET", f"/repos/{repo}/pulls/{number}")).json()

    async def repositories(self) -> list[dict]:
        """Repos this installation covers. shortcut: the first 100."""
        resp = await self._request("GET", "/installation/repositories", params={"per_page": 100})
        return resp.json()["repositories"]

    async def react(self, repo: str, comment_id: int, content: str = "+1") -> None:
        await self._request(
            "POST",
            f"/repos/{repo}/issues/comments/{comment_id}/reactions",
            json={"content": content},
        )

    async def issue_comments(self, repo: str, number: int) -> list[dict]:
        """The latest 100 comments (GitHub lists oldest first, so read the last page)."""
        path = f"/repos/{repo}/issues/{number}/comments"
        resp = await self._request("GET", path, params={"per_page": 100})
        last = resp.links.get("last", {}).get("url")
        if last:
            resp = await self._request("GET", last.removeprefix(self._api))
        return resp.json()

    async def review_comment(self, repo: str, comment_id: int) -> dict:
        return (await self._request("GET", f"/repos/{repo}/pulls/comments/{comment_id}")).json()

    async def review_comments(self, repo: str, number: int) -> list[dict]:
        # shortcut: first 100 only; enough context for a thread, the root is fetched directly
        path = f"/repos/{repo}/pulls/{number}/comments"
        return (await self._request("GET", path, params={"per_page": 100})).json()

    async def reply_review_comment(self, repo: str, number: int, comment_id: int, body: str):
        path = f"/repos/{repo}/pulls/{number}/comments/{comment_id}/replies"
        await self._request("POST", path, json={"body": body})

    async def tarball(self, repo: str, ref: str) -> bytes:
        resp = await self._request("GET", f"/repos/{repo}/tarball/{ref}", follow_redirects=True)
        return resp.content
