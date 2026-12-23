<p align="center"><img src="docs/img/card-example.svg" alt="The card redpen puts at the top of a review" width="640"></p>

# redpen

redpen reviews pull requests on GitHub. When it thinks a line has a bug, it writes a test
for that bug and runs it in a sandbox with no secrets and no internet. If the test fails,
the comment goes out marked "proven". If the test passes, redpen drops the comment.

Every comment follows one rule: no concrete case, no comment. Each one says what goes
wrong, the smallest fix, and what happens if you skip it.

Watch the 90-second demo (it starts muted, so turn the sound on; voice by elevenlabs.io):

https://github.com/user-attachments/assets/a9f51c05-1b98-4df8-a5a8-7b56c441ae68

Or read [an example review](docs/EXAMPLE.md) to see the result.

## What a review contains

redpen comments as soon as it starts, with a card that animates while it reads. When it is
done, the summary replaces that card in the same comment.

- **A summary for the author.** A short card with the verdict and risk level, then a few
  lines on what the change does.
- **What this could break.** A table of risks, ranked, even when no single line is wrong.
- **Inline comments** labelled Must fix, Should fix or Nice to have. Fixes come as GitHub
  suggested changes, so the author can commit them from the comment.
- **Proof** under each proven comment: the test that failed, folded away until needed.
- **A tested fix.** redpen runs the same test again with its suggested change applied. If the
  test passes, the comment says so. If it still fails, redpen does not offer the change.
- **A check** in the PR's list of checks. It fails while something must be fixed, and has a
  Re-run button.

Before it writes anything, redpen reads the code around the change, finds every caller
with Tree-sitter, and runs Ruff and ESLint with only their bug rules on.

## Talking to it

Reply to any redpen comment, or mention it in the PR.

| Comment | Who can use it | What happens |
|---|---|---|
| `@redpen <question>` | collaborators, PR author | answers in the thread |
| `@redpen review` | collaborators | reviews again from scratch |
| `@redpen pause`, `@redpen resume` | collaborators | stops or restarts reviews on this PR |
| `@redpen remember <rule>` | collaborators | keeps the rule for later reviews in this repo |

Push back on a comment ("this can't be null here") and redpen keeps that as a rule for the
repo. Per-repo settings live on the dashboard, and in `.redpen.yml` ([example](.redpen.example.yml))
for teams that keep them with the code: switch it off, skip drafts, ignore paths, add team
instructions.

## Dashboard

`/dashboard`, behind a GitHub sign-in or a password, is where you run redpen:

- **Overview**: what it found, what it proved, what it cost, and what needs you now.
- **Reviews**: every review with its findings. Paste a pull request link to start one.
- **Repositories**: switch each one on or off, or give it its own settings.
- **Rules**: everything redpen has learned. Add a rule or remove one.
- **Costs**: what the models cost in total, by month, repository, model and review.
- **Settings**: when to review, what to comment on, which model, who may use it, and budgets.

<img src="docs/img/dashboard.png" alt="The redpen dashboard, with sample data" width="720">

## Cost

redpen runs only for accounts on its allowlist. Each account has a monthly spending cap,
and one switch pauses everything. All of it is on the dashboard.

## How it works

```mermaid
flowchart LR
  GH[GitHub webhook] --> W[redpen on Cloud Run]
  W -->|signature, allowlist, pause, cap| G{Gate}
  G --> A[LangGraph agent]
  A -->|read, search, callers| R[(PR checkout)]
  A -->|Ruff, ESLint| R
  A -->|prove_bug| S[Sandbox service<br/>no secrets, no internet]
  A --> M[Model on Vertex AI]
  A --> P[Summary, risks, inline fixes]
  P --> GH
  W <--> F[(Firestore: caps, memory, history)]
```

The model is one setting, `REDPEN_MODEL=provider:model`, so you can change it without
touching code. The service is Python, FastAPI, LangGraph, Tree-sitter and Firestore, on
Cloud Run.

## Running it

- Deploy: [docs/DEPLOY.md](docs/DEPLOY.md) has the `gcloud` commands, cost limits and
  teardown.
- Develop: `uv sync && uv run pytest -q`. The tests need no credentials. See
  [AGENTS.md](AGENTS.md).
- Design notes: [docs/DESIGN.md](docs/DESIGN.md).

## Not done yet

- Learn a team's habits from its past human review comments.
- Split very large pull requests into parts instead of cutting the diff short.

## License

[MIT](LICENSE)
