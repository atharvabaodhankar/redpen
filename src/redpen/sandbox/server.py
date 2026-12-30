"""The sandbox service. Deploy it separately with no secrets, no permissions, no internet.

uvicorn redpen.sandbox.server:app
"""

import asyncio
import base64

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from redpen.sandbox.runner import run_test
from redpen.workspace import TooLarge, Workspace

app = FastAPI(title="redpen-sandbox")


class RunRequest(BaseModel):
    tarball_b64: str
    test_path: str
    test_code: str


def _run(req: RunRequest) -> dict:
    with Workspace(base64.b64decode(req.tarball_b64)) as ws:
        r = run_test(ws.root, req.test_path, req.test_code)
    return {"verdict": r.verdict, "output": r.output}


@app.post("/run")
async def run(req: RunRequest) -> dict:
    try:
        return await asyncio.to_thread(_run, req)
    except TooLarge as e:
        raise HTTPException(413, "repository too large") from e


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}
