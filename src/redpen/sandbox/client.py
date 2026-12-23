import asyncio
import base64
import logging
from dataclasses import asdict, dataclass

import httpx

from redpen.sandbox.runner import RunResult
from redpen.workspace import Edit

log = logging.getLogger(__name__)


@dataclass
class Proof:
    """A test redpen wrote, what it did on the PR's code, and what it did with the fix applied."""

    code: str
    result: RunResult
    with_fix: RunResult | None = None


class RemoteSandbox:
    """Calls the sandbox service, authenticated with this service account's ID token."""

    def __init__(self, url: str, http: httpx.AsyncClient):
        self.url = url.rstrip("/")
        self.http = http

    async def _id_token(self) -> str:
        import google.auth.transport.requests
        import google.oauth2.id_token

        request = google.auth.transport.requests.Request()
        return await asyncio.to_thread(google.oauth2.id_token.fetch_id_token, request, self.url)

    async def prove(
        self, tarball: bytes, test_path: str, test_code: str, fix: Edit | None = None
    ) -> RunResult:
        try:
            resp = await self.http.post(
                f"{self.url}/run",
                headers={"Authorization": f"Bearer {await self._id_token()}"},
                json={
                    "tarball_b64": base64.b64encode(tarball).decode(),
                    "test_path": test_path,
                    "test_code": test_code,
                    "fix": asdict(fix) if fix else None,
                },
                timeout=180,
            )
            resp.raise_for_status()
        except Exception as e:  # a sandbox outage must not break the review
            log.warning("sandbox call failed: %s", e)
            return RunResult("inconclusive", f"sandbox unavailable: {e}")
        data = resp.json()
        return RunResult(data["verdict"], data["output"])


class LocalSandbox:
    """Runs proofs in this process. NOT isolated: local development only."""

    async def prove(
        self, tarball: bytes, test_path: str, test_code: str, fix: Edit | None = None
    ) -> RunResult:
        from redpen.sandbox.runner import prove

        return await asyncio.to_thread(prove, tarball, test_path, test_code, fix)


def make_sandbox(setting: str, http: httpx.AsyncClient):
    """REDPEN_SANDBOX_URL: empty turns proofs off, "local" runs them here, else the service URL."""
    if not setting:
        return None
    if setting == "local":
        log.warning("proof tests run unisolated in this process (REDPEN_SANDBOX_URL=local)")
        return LocalSandbox()
    return RemoteSandbox(setting, http)
