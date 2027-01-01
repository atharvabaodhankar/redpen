"""The sandbox service. Deploy it separately with no secrets, no permissions, no internet.

uvicorn redpen.sandbox.server:app
"""

import asyncio
import base64
import os
import signal
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from redpen.sandbox.runner import run_test
from redpen.workspace import TooLarge, Workspace

app = FastAPI(title="redpen-sandbox")


class RunRequest(BaseModel):
    tarball_b64: str
    test_path: str
    test_code: str


def kill_strays() -> None:
    """Kill every other process of ours, so nothing a test started (even one that escaped
    its process group) survives to touch the next request. Only as the container's main
    process: anywhere else this would kill the developer's own programs."""
    if os.getpid() != 1:
        return
    me = os.getuid()
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit() and int(entry.name) != 1:
            try:
                if entry.stat().st_uid == me:
                    os.kill(int(entry.name), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, FileNotFoundError):
                pass


def _run(req: RunRequest) -> dict:
    try:
        with Workspace(base64.b64decode(req.tarball_b64)) as ws:
            r = run_test(ws.root, req.test_path, req.test_code)
    finally:
        kill_strays()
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
