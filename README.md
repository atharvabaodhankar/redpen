<p align="center"><img src="docs/img/card-example.svg" alt="redpen review card" width="640"></p>

# redpen

**The AI code reviewer that proves it before it says it.**

redpen reviews your pull requests like a senior engineer who will be paged when the code
breaks. When it suspects a bug, it writes a test for it, runs that test in an isolated
sandbox, and marks the finding **🧪 Proven** only when the test really fails. If the test
passes, the finding is dropped. Fewer comments, and the ones you get are real.

[See a real example review →](docs/EXAMPLE.md)

## What it does

| | |
|---|---|
| 🧪 **Proven findings** | Suspected bugs are checked with a failing test in a locked-down sandbox before they're posted. |
| 🔍 **Reads the whole repo** | An agent reads the code around each change, finds every caller with Tree-sitter, and runs Ruff and ESLint, keeping only the bug rules. |
| ⚠️ **Risk notes** | A plain-English table of what this PR could break, even when no line is wrong. |
| ✨ **One-click fixes** | Fixes arrive as GitHub suggested changes, so you can commit them with one click. |
| 💬 **Chat** | Ask `@redpen` anything in the PR, or reply to one of its comments. |
| 🧠 **Remembers pushback** | Tell it "that can't happen here" and it learns the rule for future reviews in that repo. |
| 🎞️ **Animated summary** | Each review opens with an animated card: verdict, risk level and what's proven. |
| 💸 **Hard cost limits** | Allowlist, a global pause switch, a monthly spending cap per account, and a dashboard. |

Every review follows one rule: **no concrete case, no comment.** Each finding says what
goes wrong, the smallest fix, and what happens if you skip it, in everyday words.

## Dashboard

A password-protected page at `/dashboard` shows what redpen caught, what it cost, and how
much budget each account has left.

<img src="docs/img/dashboard.png" alt="redpen dashboard" width="720">

## Commands in a PR

| Comment | Who | What happens |
|---|---|---|
| `@redpen <question>` | collaborators, PR author | redpen answers in the thread |
| `@redpen review` | collaborators | review again from scratch |
| `@redpen pause` / `@redpen resume` | collaborators | stop or restart reviews on this PR |
| `@redpen remember <rule>` | collaborators | save a team rule for future reviews |

Per-repo settings live in `.redpen.yml` ([example](.redpen.example.yml)): turn it off,
skip drafts, ignore paths, add team instructions.

## How it works

```mermaid
flowchart LR
  GH[GitHub webhook] --> W[redpen on Cloud Run]
  W -->|signature, allowlist, pause, cap| G{Gate}
  G --> A[LangGraph agent]
  A -->|read, search, callers| R[(PR checkout)]
  A -->|Ruff, ESLint| R
  A -->|prove_bug| S[Sandbox service<br/>no secrets, no internet]
  A --> M[Vertex AI model]
  A --> P[Summary, risks, inline fixes]
  P --> GH
  W <--> F[(Firestore: caps, memory, history)]
```

- **Model:** any Vertex AI model, set with one variable (`REDPEN_MODEL=provider:model`). Switch models without code changes.
- **Stack:** Python, FastAPI, LangGraph/LangChain, Tree-sitter, Firestore, Cloud Run.

## Get started

- **Deploy:** [docs/DEPLOY.md](docs/DEPLOY.md) has copy-paste `gcloud` commands, cost guardrails and teardown.
- **Develop:** `uv sync && uv run pytest -q`. The tests need no credentials. See [AGENTS.md](AGENTS.md).
- **Design:** [docs/DESIGN.md](docs/DESIGN.md).

## Roadmap

- [x] 1. Bot answers webhooks and posts to PRs
- [x] 2. Review from the diff
- [x] 3. Agent with tools, linters and caller map
- [x] 4. Access control: allowlist, pauses, caps, dashboard
- [x] 5. Sandbox proof
- [x] 6. One-click fixes, chat, memory and risk notes
- [ ] Learn team habits from past human review comments
- [ ] Split very large PRs into chunks instead of truncating
