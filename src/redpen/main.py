import json
import logging
import secrets
from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from redpen import __version__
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

    @app.get("/dashboard", response_class=HTMLResponse)
    async def dashboard(
        request: Request, creds: Annotated[HTTPBasicCredentials, Depends(basic)]
    ) -> str:
        bot: Bot = request.app.state.bot
        token = bot.settings.dashboard_token.get_secret_value()
        if not token:
            raise HTTPException(404)
        if not secrets.compare_digest(creds.password.encode(), token.encode()):
            raise HTTPException(401, headers={"WWW-Authenticate": 'Basic realm="redpen"'})
        store = bot.store
        config = await store.get_config()
        budgets = [
            (o, await store.spent_usd(o), await store.cap_usd(o)) for o in config["allowlist"]
        ]
        return render(config, budgets, await store.recent_reviews(500))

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
