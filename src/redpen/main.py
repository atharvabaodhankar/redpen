import argparse
import json
import logging
import re
import secrets
from contextlib import asynccontextmanager
from typing import Annotated
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from redpen import __version__, admin
from redpen.bot import Bot
from redpen.card import card_svg, working_svg
from redpen.config import get_settings
from redpen.dashboard import render
from redpen.github.signature import verify_signature

# Cloud Run collects stdout/stderr; without this, INFO lines like "reviewed o/r#4" are lost.
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
# httpx logs full URLs at INFO, and GitHub puts a download token in the tarball URL.
logging.getLogger("httpx").setLevel(logging.WARNING)


def svg_response(svg: str) -> Response:
    # The URL holds all the content, so it can be cached for good.
    headers = {"Cache-Control": "public, max-age=31536000, immutable"}
    return Response(svg, media_type="image/svg+xml", headers=headers)


def parse_action(body: bytes) -> argparse.Namespace:
    """A dashboard form as a redpen-admin command. Raises ValueError on anything unexpected."""
    form = {k: v[0].strip() for k, v in parse_qs(body.decode()).items()}
    cmd, owner = form.get("do", ""), form.get("owner", "")
    if cmd not in {"pause", "resume", "allow", "disallow", "cap"}:
        raise ValueError("unknown action")
    if cmd not in {"pause", "resume"} and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}", owner):
        raise ValueError("not a GitHub account name")
    usd = float(form.get("usd", 0))
    if not 0 <= usd <= 100:  # also refuses nan
        raise ValueError("the cap must be between 0 and 100 dollars")
    return argparse.Namespace(cmd=cmd, owner=owner, usd=usd)


def create_app(bot: Bot | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if bot is not None:
            app.state.bot = bot
            yield
            return
        async with httpx.AsyncClient(timeout=30) as http:
            app.state.bot = Bot(get_settings(), http)
            yield

    app = FastAPI(title="redpen", version=__version__, lifespan=lifespan)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/card.svg")
    def card(
        author: str = "",
        must: int = Query(0, ge=0, le=999),
        should: int = Query(0, ge=0, le=999),
        nice: int = Query(0, ge=0, le=999),
        risk: str = "low",
        proven: int = Query(0, ge=0, le=999),
    ) -> Response:
        return svg_response(card_svg(author, must, should, nice, risk, proven))

    @app.get("/working.svg")
    def working(
        author: str = "",
        sha: str = "",
        files: int = Query(0, ge=0, le=99999),
        lines: int = Query(0, ge=0, le=9999999),
    ) -> Response:
        return svg_response(working_svg(author, sha, files, lines))

    basic = HTTPBasic(realm="redpen")

    def signed_in(request: Request, creds: Annotated[HTTPBasicCredentials, Depends(basic)]) -> Bot:
        bot: Bot = request.app.state.bot
        token = bot.settings.dashboard_token.get_secret_value()
        if not token:
            raise HTTPException(404)
        if not secrets.compare_digest(creds.password.encode(), token.encode()):
            raise HTTPException(401, headers={"WWW-Authenticate": 'Basic realm="redpen"'})
        return bot

    @app.get("/dashboard", response_class=HTMLResponse)
    async def dashboard(response: Response, bot: Annotated[Bot, Depends(signed_in)]) -> str:
        response.headers["X-Frame-Options"] = "DENY"  # no hidden frames around the buttons
        store = bot.store
        config = await store.get_config()
        budgets = [
            (o, await store.spent_usd(o), await store.cap_usd(o)) for o in config["allowlist"]
        ]
        return render(config, budgets, await store.recent_reviews(500))

    @app.post("/dashboard")
    async def change_settings(
        request: Request, bot: Annotated[Bot, Depends(signed_in)]
    ) -> RedirectResponse:
        # Browsers send the saved password with any site's form, so only trust our own page.
        origin = urlsplit(request.headers.get("origin", "")).netloc
        if not origin or origin != request.headers.get("host"):
            raise HTTPException(403, "open the dashboard and use its buttons")
        try:
            command = parse_action(await request.body())
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        await admin.run(command, bot.store)
        return RedirectResponse("/dashboard", status_code=303)

    @app.post("/webhook", status_code=202)
    async def webhook(request: Request, background: BackgroundTasks) -> dict[str, bool]:
        bot: Bot = request.app.state.bot
        body = await request.body()
        secret = bot.settings.github_webhook_secret.get_secret_value()
        if not verify_signature(secret, body, request.headers.get("X-Hub-Signature-256")):
            raise HTTPException(401, "bad signature")
        # shortcut: work runs after the response; needs Cloud Run "CPU always allocated".
        # Move to Cloud Tasks if reviews start getting cut off.
        background.add_task(bot.handle, request.headers.get("X-GitHub-Event", ""), json.loads(body))
        return {"accepted": True}

    return app


app = create_app()
