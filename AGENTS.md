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

Deploying: follow [docs/DEPLOY.md](docs/DEPLOY.md) top to bottom.

## Layout

| Path | What it does |
|---|---|
| `src/redpen/main.py` | HTTP routes: `/webhook`, `/healthz`, `/card.svg` |
| `src/redpen/bot.py` | Routes GitHub events to the right work |
| `src/redpen/review.py` | One review: diff → model → summary and inline comments |
| `src/redpen/render.py` | Turns a review into GitHub markdown and comments |
| `src/redpen/card.py` | The animated SVG header card |
| `src/redpen/llm.py` | Builds the model from `REDPEN_MODEL` ("provider:model") |
| `src/redpen/github/` | Webhook signature, App auth, REST client |
| `tests/fakes.py` | Fake GitHub, fake model, payload builders |

## Rules

- Smallest complete change. No speculative options, wrappers or config.
- New logic with a branch, parser, money or security gets one focused test using `tests/fakes.py`.
- Never commit secrets; config comes from `REDPEN_*` environment variables (`src/redpen/config.py`).
- Commit messages: short imperative subject, no AI attribution or co-author trailers.
