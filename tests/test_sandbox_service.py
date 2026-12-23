import base64

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from redpen.sandbox.client import RemoteSandbox, make_sandbox
from redpen.sandbox.server import app
from tests.helpers import make_tarball

TARBALL = make_tarball({"app.py": "def avg(xs):\n    return sum(xs) / len(xs)\n"})
TEST = "from app import avg\n\ndef test_empty():\n    assert avg([]) == 0\n"


@pytest.mark.parametrize(
    ("fix", "verdict"),
    [
        (None, "proven"),
        ({"path": "app.py", "text": "    return sum(xs) / len(xs) if xs else 0"}, "not_reproduced"),
        ({"path": "app.py", "text": "    return sum(xs) / len(xs)  # same bug"}, "proven"),
        ({"path": "app.py", "text": "    return ((("}, "proven"),  # the fix broke the file
        ({"path": "../../app.py", "text": "x"}, "inconclusive"),  # never leaves the checkout
        ({"path": "app.py", "text": "x", "line": 9, "end_line": 9}, "inconclusive"),
    ],
)
def test_server_runs_proof(fix, verdict):
    body = {
        "tarball_b64": base64.b64encode(TARBALL).decode(),
        "test_path": "redpen_proof_test.py",
        "test_code": TEST,
        "fix": fix and {"line": 2, "end_line": 2} | fix,
    }
    with TestClient(app) as client:
        assert client.post("/run", json=body).json()["verdict"] == verdict


async def test_local_sandbox_and_factory():
    assert make_sandbox("", None) is None
    local = make_sandbox("local", None)
    assert (await local.prove(TARBALL, "redpen_proof_test.py", TEST)).verdict == "proven"


@respx.mock
async def test_remote_sandbox_outage_is_inconclusive(monkeypatch):
    respx.post("https://sandbox.example/run").mock(return_value=httpx.Response(503))
    async with httpx.AsyncClient() as http:
        sb = RemoteSandbox("https://sandbox.example", http)

        async def fake_token():
            return "tok"

        monkeypatch.setattr(sb, "_id_token", fake_token)
        result = await sb.prove(TARBALL, "t_test.py", TEST)
    assert result.verdict == "inconclusive"
