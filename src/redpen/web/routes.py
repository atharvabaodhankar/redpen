"""The dashboard: signing in, the pages, and the actions behind their buttons.

Every page needs a listed GitHub account or the dashboard password. Every change must also
come from our own page, because browsers send cookies along with forms on other people's sites.
"""

import hashlib
import hmac
import logging
import re
import secrets
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Annotated
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, PackageLoader

from redpen import __version__
from redpen.bot import Bot
from redpen.config import Settings
from redpen.github.auth import who_signed_in
from redpen.llm import EFFORTS, MODELS
from redpen.repo_config import POST, WHEN, dashboard_config
from redpen.store import MAX_MEMORIES
from redpen.web import views

log = logging.getLogger(__name__)

SESSION_SECONDS = 30 * 86400
STATIC = Path(__file__).parent / "static"
ASSETS = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(STATIC.iterdir()))).hexdigest()[:10]
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
    # Only our own scripts run, so a hostile PR title could not do anything even if it got through.
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; connect-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src https://fonts.gstatic.com; "
    "img-src 'self' https://github.com https://avatars.githubusercontent.com; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
}
OWNER = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")
PR = re.compile(rf"(?:https://github\.com/)?({REPO.pattern})(?:/pull/|#)(\d{{1,9}})(?:[/?#].*)?")

pages = Environment(
    loader=PackageLoader("redpen.web"), autoescape=True, trim_blocks=True, lstrip_blocks=True
)
pages.filters |= {"code": views.code, "money": views.money, "took": views.took}
pages.globals |= {"assets": ASSETS, "version": __version__, "severity": views.SEVERITY}
router = APIRouter(include_in_schema=False)


# ---- signing in ----


def _signature(settings: Settings, user: str, expires: str) -> str:
    """Signed with the secret behind each way in, so changing that secret signs its users out."""
    secret = settings.github_client_secret if user else settings.dashboard_token
    if not (key := secret.get_secret_value()):  # an empty key would let anyone sign a cookie
        return ""
    return hmac.new(key.encode(), f"session:{user}:{expires}".encode(), "sha256").hexdigest()


def new_session(settings: Settings, user: str = "") -> str:
    """A session cookie for a GitHub user, or for whoever knows the password if user is empty."""
    expires = str(int(time.time()) + SESSION_SECONDS)
    return f"{user}.{expires}.{_signature(settings, user, expires)}"


def valid_session(cookie: str, settings: Settings) -> bool:
    user, _, rest = cookie.partition(".")
    expires, _, signature = rest.partition(".")
    good = _signature(settings, user, expires)
    if not good or not hmac.compare_digest(signature.encode(), good.encode()):
        return False
    # Checked on every request, so taking someone off the list signs them out.
    return int(expires) > time.time() and (not user or user in settings.people)


def dashboard_bot(request: Request) -> Bot:
    bot: Bot = request.app.state.bot
    if not (bot.settings.dashboard_token.get_secret_value() or bot.settings.people):
        raise HTTPException(404)
    return bot


def signed_in(request: Request, bot: Annotated[Bot, Depends(dashboard_bot)]) -> Bot:
    if not valid_session(request.cookies.get("session", ""), bot.settings):
        raise HTTPException(303, headers={"Location": "/login"})
    return bot


def same_origin(request: Request, bot: Annotated[Bot, Depends(dashboard_bot)]) -> None:
    origin = urlsplit(request.headers.get("origin", "")).netloc
    # A custom domain in front of redpen may send on its own Host, so accept our set address too.
    ours = request.headers.get("host"), urlsplit(bot.settings.public_url).netloc
    if not origin or origin not in ours:
        raise HTTPException(403, "open the dashboard and use its buttons")


SignedIn = Annotated[Bot, Depends(signed_in)]


async def form_of(request: Request) -> dict[str, str]:
    body = (await request.body()).decode(errors="replace")
    fields = parse_qs(body, keep_blank_values=True, max_num_fields=50)
    return {k: v[-1].strip() for k, v in fields.items()}


def html(request: Request, name: str, status: int = 200, **data) -> HTMLResponse:
    theme = request.cookies.get("theme")  # app.js sets it; without it, the device decides
    data["theme"] = theme if theme in {"light", "dark"} else ""
    return HTMLResponse(pages.get_template(name).render(**data), status, headers=HEADERS)


@router.get("/")
def home(bot: Annotated[Bot, Depends(dashboard_bot)]) -> RedirectResponse:
    return RedirectResponse("/dashboard", 303)


def door(request: Request, bot: Bot, status: int = 200, problem: str = "") -> HTMLResponse:
    # The full address, because GitHub sends people back to public_url and cookies stay per site.
    github = f"{bot.settings.public_url}/login/github" if bot.settings.people else ""
    password = bool(bot.settings.dashboard_token.get_secret_value())
    return html(request, "login.html", status, github=github, password=password, problem=problem)


def let_in(settings: Settings, user: str = "") -> RedirectResponse:
    response = RedirectResponse("/dashboard", 303)
    response.set_cookie(
        "session",
        new_session(settings, user),
        max_age=SESSION_SECONDS,
        secure=True,
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/login")
def login_page(request: Request, bot: Annotated[Bot, Depends(dashboard_bot)]) -> HTMLResponse:
    return door(request, bot)


@router.post("/login", dependencies=[Depends(same_origin)])
async def login(request: Request, bot: Annotated[Bot, Depends(dashboard_bot)]) -> Response:
    password = bot.settings.dashboard_token.get_secret_value()
    given = (await form_of(request)).get("password", "")
    if not password or not hmac.compare_digest(given.encode(), password.encode()):
        problem = "That password is not right. Check for a missing character and try again."
        return door(request, bot, 401, problem)
    return let_in(bot.settings)


@router.get("/login/github")
def ask_github(bot: Annotated[Bot, Depends(dashboard_bot)]) -> RedirectResponse:
    if not bot.settings.people:
        raise HTTPException(404)
    state = secrets.token_urlsafe(24)
    asked = {
        "client_id": bot.settings.github_client_id,
        "redirect_uri": f"{bot.settings.public_url}/login/github/done",
        "state": state,
    }
    response = RedirectResponse(f"https://github.com/login/oauth/authorize?{urlencode(asked)}", 303)
    # Proves the answer belongs to a sign-in this browser started.
    response.set_cookie(
        "state",
        state,
        max_age=600,
        path="/login/github",
        secure=True,
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/login/github/done")
async def github_answer(
    request: Request,
    bot: Annotated[Bot, Depends(dashboard_bot)],
    code: str = "",
    state: str = "",
) -> Response:
    if not bot.settings.people:
        raise HTTPException(404)
    started = request.cookies.get("state", "")
    if not code or not started or not hmac.compare_digest(state.encode(), started.encode()):
        return door(request, bot, 400, "That sign-in was cancelled or took too long. Try again.")
    try:
        user = await who_signed_in(
            bot.http,
            bot.settings.github_api_url,
            client_id=bot.settings.github_client_id,
            client_secret=bot.settings.github_client_secret.get_secret_value(),
            code=code,
            redirect_uri=f"{bot.settings.public_url}/login/github/done",
        )
    except httpx.HTTPError as e:
        log.warning("GitHub sign-in failed: %r", e)
        user = ""
    if not user:
        return door(request, bot, 502, "GitHub did not confirm who you are. Try again.")
    if user.lower() not in bot.settings.people:
        log.warning("refused dashboard sign-in by %s", user)
        return door(request, bot, 403, f"{user} may not open this dashboard. Ask its owner.")
    response = let_in(bot.settings, user.lower())
    response.delete_cookie("state", path="/login/github")
    return response


@router.post("/logout", dependencies=[Depends(same_origin)])
def logout() -> RedirectResponse:
    response = RedirectResponse("/login", 303)
    response.delete_cookie("session")
    return response


# ---- pages ----


def zone_of(request: Request) -> tzinfo:
    """The viewer's time zone, which app.js keeps in a cookie as minutes behind UTC."""
    raw = request.cookies.get("tz", "")
    if re.fullmatch(r"-?\d{1,3}", raw) and abs(int(raw)) <= 840:
        return timezone(timedelta(minutes=-int(raw)))
    return UTC


async def page(request: Request, bot: Bot, name: str, **data) -> HTMLResponse:
    """Render a page inside the app's frame, with any message left by the last action."""
    kind, _, said = unquote(request.cookies.get("said", "")).partition("|")
    response = html(
        request,
        name,
        config=await bot.store.get_config(),
        path=request.url.path,
        toast={"kind": kind, "text": said} if said else None,
        zone=zone_of(request),
        **data,
    )
    if said:
        response.delete_cookie("said")
    return response


async def installed(bot: Bot) -> list[dict] | None:
    """Repos the App can see, or None when GitHub does not answer."""
    try:
        return await bot.repos()
    except (httpx.HTTPError, ValueError) as e:
        log.warning("could not list repositories: %r", e)
        return None


async def latest(bot: Bot, limit: int = 200, since: float = 0) -> list[dict]:
    now = time.time()
    return [views.tidy(r, now) for r in await bot.store.recent_reviews(limit, since)]


async def accounts(bot: Bot, config: dict) -> list[dict]:
    rows = []
    for owner in config["allowlist"]:
        spent, cap = await bot.store.spent_usd(owner), await bot.store.cap_usd(owner)
        share = spent / cap if cap > 0 else 1.0
        rows.append({"owner": owner, "spent": spent, "cap": cap, "share": min(share, 1.0)})
    return rows


def pulse(reviews: list[dict]) -> str:
    """Changes whenever a review starts or ends, so open pages know to refresh."""
    return " ".join(f"{r['id']}:{r['status']}" for r in reviews[:5])


@router.get("/dashboard")
async def overview(request: Request, bot: SignedIn, days: int = 7) -> HTMLResponse:
    days = days if days in views.RANGES else 7
    now, zone = time.time(), zone_of(request)
    before, _, _ = views.window(days, now, zone)
    config = await bot.store.get_config()
    reviews = await latest(bot, 1000, before.timestamp())
    recent = reviews[:7] or await latest(bot, 7)
    newest: dict[tuple, dict] = {}
    for r in reviews:
        newest.setdefault((r["repo"], r["number"]), r)
    repos = await installed(bot)
    owners = {r["full_name"].split("/")[0] for r in repos or []}
    return await page(
        request,
        bot,
        "overview.html",
        days=days,
        ranges=views.RANGES,
        o=views.overview(reviews, days, now, zone),
        recent=recent,
        running=[r for r in recent if r["status"] == "running"],
        failed=[r for r in newest.values() if r["status"] == "failed"][:3],
        paused=await bot.store.paused_prs(),
        blocked=sorted(owners - set(config["allowlist"])),
        accounts=await accounts(bot, config),
        repos=repos,
        pulse=pulse(recent),
    )


@router.get("/dashboard/pulse")
async def current_pulse(bot: SignedIn) -> dict[str, str]:
    return {"pulse": pulse(await latest(bot, 5))}


@router.get("/dashboard/jump")
async def jump(request: Request, bot: SignedIn) -> HTMLResponse:
    """What the quick search can go to. Loaded the first time it opens."""
    repos, reviews = await installed(bot) or [], await latest(bot, 30)
    return html(request, "jump.html", repos=repos, reviews=reviews)


@router.get("/dashboard/reviews")
async def reviews_page(request: Request, bot: SignedIn, repo: str = "") -> HTMLResponse:
    reviews = await latest(bot)
    return await page(
        request,
        bot,
        "reviews.html",
        reviews=reviews,
        repos=sorted({r["repo"] for r in reviews}),
        chosen=repo,
        pulse=pulse(reviews),
    )


@router.get("/dashboard/reviews/{review_id}")
async def review_page(request: Request, bot: SignedIn, review_id: str) -> HTMLResponse:
    found = await bot.store.review(review_id)
    if found is None:
        raise HTTPException(404)
    r = views.tidy(found, time.time())
    model = MODELS.get(r.get("model", ""))
    return await page(
        request,
        bot,
        "review.html",
        r=r,
        model=model.name if model else r.get("model", ""),
        paused=await bot.store.pr_paused(r["repo"], r["number"]),
        pulse=pulse(await latest(bot, 5)) if r["status"] == "running" else "",
    )


@router.get("/dashboard/repos")
async def repos_page(request: Request, bot: SignedIn) -> HTMLResponse:
    repos, reviews = await installed(bot), await latest(bot, 1000)
    saved = await bot.store.all_repo_settings()
    rules = await bot.store.all_memories()
    config = await bot.store.get_config()
    known = repos if repos is not None else [{"full_name": n} for n in {r["repo"] for r in reviews}]
    rows = []
    for repo in known:
        name = repo["full_name"]
        mine = [r for r in reviews if r["repo"] == name]
        rows.append(
            {
                "name": name,
                "private": repo.get("private"),
                "about": repo.get("description") or "",
                "on": saved.get(name, {}).get("enabled", True),
                "own": bool(saved.get(name, {}).get("review")),
                "allowed": name.split("/")[0] in config["allowlist"],
                "rules": len(rules.get(name, [])),
                "reviews": len(mine),
                "must": sum(r["counts"]["must_fix"] for r in mine),
                "last": mine[0]["ago"] if mine else "",
            }
        )
    rows.sort(key=lambda r: (-r["reviews"], r["name"].lower()))
    manage = next((r["manage_url"] for r in repos or [] if "manage_url" in r), "")
    return await page(request, bot, "repos.html", rows=rows, offline=repos is None, manage=manage)


@router.get("/dashboard/repos/{owner}/{name}")
async def repo_page(request: Request, bot: SignedIn, owner: str, name: str) -> HTMLResponse:
    repo = f"{owner}/{name}"
    reviews = [r for r in await latest(bot, 1000) if r["repo"] == repo]
    if not reviews and repo not in {r["full_name"] for r in await installed(bot) or []}:
        raise HTTPException(404)
    saved = await bot.store.repo_settings(repo)
    config = await bot.store.get_config()
    return await page(
        request,
        bot,
        "repo.html",
        repo=repo,
        on=saved.get("enabled", True),
        own=bool(saved.get("review")),
        s=dashboard_config(config, saved),
        ignore=(saved.get("review") or config.get("review") or {}).get("ignore", []),
        when=views.WHEN,
        post=views.POST,
        rules=await bot.store.memories(repo),
        max_rules=MAX_MEMORIES,
        reviews=reviews[:10],
        f=views.figures(reviews),
        prefix=bot.settings.command_prefix,
    )


@router.get("/dashboard/rules")
async def rules_page(request: Request, bot: SignedIn) -> HTMLResponse:
    rules = await bot.store.all_memories()
    names = {r["full_name"] for r in await installed(bot) or []} | set(rules)
    return await page(
        request,
        bot,
        "rules.html",
        rules=dict(sorted(rules.items())),
        repos=sorted(names, key=str.lower),
        max_rules=MAX_MEMORIES,
        prefix=bot.settings.command_prefix,
    )


@router.get("/dashboard/costs")
async def costs_page(request: Request, bot: SignedIn, days: int = 30) -> HTMLResponse:
    days = days if days in views.RANGES else 30
    config = await bot.store.get_config()
    spend, reviews = await bot.store.all_spend(), await latest(bot, 1000)
    return await page(
        request,
        bot,
        "costs.html",
        days=days,
        ranges=views.RANGES,
        c=views.costs(spend, reviews, days, time.time(), zone_of(request)),
        models=MODELS,
        accounts=await accounts(bot, config),
        project=bot.settings.gcp_project,
    )


@router.get("/dashboard/settings")
async def settings_page(request: Request, bot: SignedIn) -> HTMLResponse:
    config = await bot.store.get_config()
    picked = config.get("model") or bot.settings.model
    return await page(
        request,
        bot,
        "settings.html",
        s=dashboard_config(config, {}),
        ignore=(config.get("review") or {}).get("ignore", []),
        when=views.WHEN,
        post=views.POST,
        efforts=views.EFFORT,
        effort=config.get("effort", "medium"),
        models=MODELS,
        picked=picked,
        accounts=await accounts(bot, config),
        sandbox=bot.sandbox is not None,
        site=bot.settings.public_url,
        people=sorted(bot.settings.people)
        + ["anyone with the password"] * bool(bot.settings.dashboard_token.get_secret_value()),
        prefix=bot.settings.command_prefix,
    )


# ---- actions ----

Action = Callable[[Bot, dict[str, str], BackgroundTasks], Awaitable[str]]
ACTIONS: dict[str, Action] = {}


def action(fn: Action) -> Action:
    """A button on the dashboard. Returns what to tell the person; ValueError says what's wrong."""
    ACTIONS[fn.__name__] = fn
    return fn


def owner_in(form: dict[str, str]) -> str:
    if not OWNER.fullmatch(form.get("owner", "")):
        raise ValueError("That is not a GitHub account name.")
    return form["owner"]


def repo_in(form: dict[str, str]) -> str:
    if not REPO.fullmatch(form.get("repo", "")):
        raise ValueError("That is not a repository name.")
    return form["repo"]


def dollars_in(form: dict[str, str]) -> float:
    try:
        usd = float(form.get("usd", ""))
    except ValueError:
        usd = -1
    if not 0 <= usd <= 100:  # also refuses nan
        raise ValueError("The cap must be between $0 and $100.")
    return usd


def pr_in(form: dict[str, str]) -> tuple[str, int]:
    found = PR.fullmatch(form.get("pr", ""))
    if not found:
        raise ValueError("Paste a pull request link, or write it as owner/repo#12.")
    return found[1], int(found[2])


def review_settings_in(form: dict[str, str]) -> dict:
    if form.get("when") not in WHEN or form.get("post") not in POST:
        raise ValueError("Choose when to review and what to post.")
    ignore = [line.strip() for line in form.get("ignore", "").splitlines() if line.strip()]
    return {
        "when": form["when"],
        "post": form["post"],
        "skip_drafts": "skip_drafts" in form,
        "proofs": "proofs" in form,
        "fail_check": "fail_check" in form,
        "ignore": [line[:200] for line in ignore[:50]],
        "instructions": form.get("instructions", "")[:4000],
    }


@action
async def pause(bot: Bot, form, background) -> str:
    await bot.store.update_config(paused=True)
    return "Paused. Nothing is reviewed until you resume."


@action
async def resume(bot: Bot, form, background) -> str:
    await bot.store.update_config(paused=False)
    return "redpen is reviewing again."


@action
async def allow(bot: Bot, form, background) -> str:
    owner = owner_in(form)
    config = await bot.store.get_config()
    await bot.store.update_config(allowlist=sorted({*config["allowlist"], owner}))
    return f"{owner} can use redpen now."


@action
async def disallow(bot: Bot, form, background) -> str:
    owner = owner_in(form)
    config = await bot.store.get_config()
    await bot.store.update_config(allowlist=sorted({*config["allowlist"]} - {owner}))
    return f"{owner} was removed. Their pull requests are no longer reviewed."


@action
async def cap(bot: Bot, form, background) -> str:
    owner, usd = owner_in(form), dollars_in(form)
    await bot.store.set_cap(owner, usd)
    return f"{owner} can spend up to ${usd:.2f} a month."


@action
async def default_cap(bot: Bot, form, background) -> str:
    usd = dollars_in(form)
    await bot.store.update_config(default_cap_usd=usd)
    return f"New accounts start with ${usd:.2f} a month."


@action
async def model(bot: Bot, form, background) -> str:
    if form.get("model") not in MODELS or form.get("effort") not in EFFORTS:
        raise ValueError("Choose a model from the list.")
    await bot.store.update_config(model=form["model"], effort=form["effort"])
    return f"The next review uses {MODELS[form['model']].name}."


@action
async def defaults(bot: Bot, form, background) -> str:
    await bot.store.update_config(review=review_settings_in(form))
    return "Saved. This applies to every repository without its own settings."


@action
async def repo_switch(bot: Bot, form, background) -> str:
    repo, on = repo_in(form), "on" in form
    await bot.store.set_repo_settings(repo, enabled=on)
    return f"{repo} is {'reviewed again' if on else 'switched off'}."


@action
async def repo_settings(bot: Bot, form, background) -> str:
    repo = repo_in(form)
    own = form.get("use") == "own"
    await bot.store.set_repo_settings(repo, review=review_settings_in(form) if own else None)
    return f"Saved. {repo} uses {'its own' if own else 'the default'} settings."


@action
async def remember(bot: Bot, form, background) -> str:
    repo, note = repo_in(form), " ".join(form.get("note", "").split())[:300]
    if not note:
        raise ValueError("Write the rule first.")
    await bot.store.add_memory(repo, note)
    return "Rule added. The next review follows it."


@action
async def forget(bot: Bot, form, background) -> str:
    await bot.store.forget(repo_in(form), form.get("note", ""))
    return "Rule removed."


@action
async def pr_pause(bot: Bot, form, background) -> str:
    repo, number = pr_in(form)
    await bot.store.set_pr_paused(repo, number, True)
    return f"{repo}#{number} is paused."


@action
async def pr_resume(bot: Bot, form, background) -> str:
    repo, number = pr_in(form)
    await bot.store.set_pr_paused(repo, number, False)
    return f"{repo}#{number} is reviewed again."


@action
async def review(bot: Bot, form, background: BackgroundTasks) -> str:
    repo, number = pr_in(form)
    try:
        payload = await bot.payload_for(repo, number)
    except httpx.HTTPStatusError as e:
        raise ValueError(
            f"redpen can't open {repo}#{number}. Check the link and that the app is installed."
        ) from e
    repo = payload["repository"]["full_name"]
    if payload["pull_request"]["state"] != "open":
        raise ValueError(f"{repo}#{number} is already closed.")
    if not await bot.allowed(repo):
        raise ValueError(
            f"{repo} can't be reviewed: redpen is paused, or it is switched off there."
        )
    if not await bot.within_budget(repo.split("/")[0]):
        raise ValueError("This month's budget is used up. Raise the cap in Settings first.")
    await bot.store.set_pr_paused(repo, number, False)
    background.add_task(bot.on_pull_request, payload, requested=True)
    return f"Reviewing {repo}#{number}. It shows up here in a few seconds."


@router.post("/dashboard/do", dependencies=[Depends(same_origin)])
async def do(request: Request, background: BackgroundTasks, bot: SignedIn) -> RedirectResponse:
    form = await form_of(request)
    act = ACTIONS.get(form.get("do", ""))
    if act is None:
        raise HTTPException(422, "unknown action")
    try:
        said = "ok|" + await act(bot, form, background)
    except ValueError as e:
        said = f"error|{e}"
    back = urlsplit(request.headers.get("referer", ""))
    target = back.path if back.path.startswith("/dashboard") else "/dashboard"
    response = RedirectResponse(target + (f"?{back.query}" if back.query else ""), 303)
    response.set_cookie("said", quote(said), max_age=60, secure=True, httponly=True, samesite="lax")
    return response


def install(app: FastAPI) -> None:
    app.mount("/assets", StaticFiles(directory=STATIC), name="assets")
    app.include_router(router)

    @app.exception_handler(404)
    async def not_found(request: Request, exc: HTTPException) -> Response:
        if request.url.path.startswith("/dashboard"):
            return html(request, "missing.html", 404)
        return Response("Not Found", 404)
