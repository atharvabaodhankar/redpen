import time
from dataclasses import dataclass
from typing import Any

import httpx
import jwt


def app_jwt(app_id: str, private_key_pem: str, now: int | None = None) -> str:
    """A short-lived JWT that authenticates as the GitHub App itself."""
    now = int(now if now is not None else time.time())
    payload = {"iat": now - 60, "exp": now + 9 * 60, "iss": app_id}
    return jwt.encode(payload, private_key_pem, algorithm="RS256")


async def who_signed_in(http: httpx.AsyncClient, api_url: str, **grant: str) -> str:
    """Swap the one-time code from GitHub's sign-in page for a username. "" if GitHub refuses it.

    The user's token is used once, here, and never stored."""
    accept = {"Accept": "application/json"}
    url = "https://github.com/login/oauth/access_token"
    resp = await http.post(url, data=grant, headers=accept)
    resp.raise_for_status()
    token = resp.json().get("access_token")
    if not token:
        return ""
    bearer = accept | {"Authorization": f"Bearer {token}"}
    me = await http.get(f"{api_url.rstrip('/')}/user", headers=bearer)
    me.raise_for_status()
    return me.json()["login"]


@dataclass
class _CachedToken:
    token: str
    expires_at: float


class InstallationTokens:
    """Fetches and caches installation access tokens (valid for one hour)."""

    def __init__(self, app_id: str, private_key_pem: str, api_url: str, http: httpx.AsyncClient):
        self._app_id = app_id
        self._key = private_key_pem
        self._api = api_url.rstrip("/")
        self._http = http
        self._cache: dict[int, _CachedToken] = {}

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {app_jwt(self._app_id, self._key)}",
            "Accept": "application/vnd.github+json",
        }

    async def as_app(self, path: str) -> Any:
        """GET something GitHub shows only to the App itself, such as its installations."""
        resp = await self._http.get(f"{self._api}{path}", headers=self._headers())
        resp.raise_for_status()
        return resp.json()

    async def get(self, installation_id: int) -> str:
        cached = self._cache.get(installation_id)
        if cached and cached.expires_at - time.time() > 300:
            return cached.token
        resp = await self._http.post(
            f"{self._api}/app/installations/{installation_id}/access_tokens",
            headers=self._headers(),
        )
        resp.raise_for_status()
        token = resp.json()["token"]
        self._cache[installation_id] = _CachedToken(token, time.time() + 3600)
        return token
