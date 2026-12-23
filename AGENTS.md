# Notes for coding agents

redpen is an AI pull request reviewer: a GitHub App served by FastAPI on Cloud Run,
with the model on Vertex AI.

## Commands

```bash
uv sync                      # install
uv run pytest -q             # tests (no credentials needed; GitHub and the model are faked)
uv run ruff check . && uv run ruff format --check .
uv run uvicorn redpen.main:app --reload   # local server on :8000
uv run redpen-admin status                # allowlist, pause, caps, spend
```

A push to `main` deploys both services once the tests pass (`.github/workflows/ci.yml`).
First-time setup: follow [docs/DEPLOY.md](docs/DEPLOY.md) top to bottom.

## Layout

| Path | What it does |
|---|---|
| `src/redpen/main.py` | HTTP routes: `/webhook`, `/healthz`, `/card.svg`, `/working.svg` |
| `src/redpen/bot.py` | Routes GitHub events to the right work |
| `src/redpen/review.py` | One review: diff → model → summary and inline comments |
| `src/redpen/render.py` | Turns a review into GitHub markdown and comments |
| `src/redpen/card.py` | The animated SVG cards: "working" while a review runs, then the result |
| `src/redpen/llm.py` | Builds the model from `REDPEN_MODEL` ("provider:model") |
| `src/redpen/github/` | Webhook signature, App auth, REST client |
| `src/redpen/agent.py` | LangGraph agent loop that ends in a structured `Review` |
| `src/redpen/tools.py` | Agent tools: read_file, search_code, list_dir, callers, prove_bug |
| `src/redpen/code_index.py` | Tree-sitter: changed functions and their callers |
| `src/redpen/linters.py` | Ruff and ESLint, bug rules only |
| `src/redpen/sandbox/` | Proof tests: runner, the sandbox service, and its client |
| `src/redpen/chat.py` | Answers in PR threads; returns a rule to remember on valid pushback |
| `src/redpen/meter.py` | Counts tokens of every model call, so spend is charged even on failure |
| `src/redpen/repo_config.py` | Review settings: the dashboard's, with `.redpen.yml` on top |
| `src/redpen/store.py` | Firestore (prod) or memory (tests): allowlist, pauses, spend, history |
| `src/redpen/web/routes.py` | Dashboard: sign-in, pages, and one `@action` per button |
| `src/redpen/web/views.py` | Turns stored reviews into the numbers and charts the pages show |
| `src/redpen/web/templates/`, `static/` | Jinja pages, one stylesheet, one script. No build step |
| `src/redpen/admin.py` | `redpen-admin` command |
| `site/` | Public home page: static files on Vercel, published by hand (docs/DEPLOY.md, step 7) |
| `tests/fakes.py` | Fake GitHub, fake model, payload builders |
| `tests/scripted_model.py` | Chat model that replays scripted tool calls, for agent tests |

## Safety rules for this codebase

- PR code is untrusted. Only `src/redpen/sandbox/runner.py` executes it, and only inside
  the sandbox service. Never import the runner into the main service path
  (`REDPEN_SANDBOX_URL=local` is for local development only).
- Every path from the model or a PR goes through `Workspace.resolve`.
- Model calls happen only for owners, members and collaborators (`TRUSTED` in `bot.py`),
  and every model call gets the `Meter` callback so the spending cap sees it.
- Dashboard pages need `SignedIn`, and every POST needs `same_origin`. Templates escape
  everything: PR titles and model text are untrusted, so never use `|safe`.

## Rules

- Smallest complete change. No speculative options, wrappers or config.
- New logic with a branch, parser, money or security gets one focused test using `tests/fakes.py`.
- Never commit secrets; config comes from `REDPEN_*` environment variables (`src/redpen/config.py`).
- Commit messages: short imperative subject, no AI attribution or co-author trailers.
