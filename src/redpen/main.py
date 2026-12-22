import json
from contextlib import asynccontextmanager

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request

from redpen import __version__
from redpen.bot import Bot
from redpen.config import get_settings
from redpen.github.signature import verify_signature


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
