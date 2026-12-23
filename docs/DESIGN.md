# redpen: System Design

## Goal
An AI pull request reviewer on Google Cloud, for my repos and a few friends'.
Accurate, low-noise comments. Under about ₹100 a month.

## What makes it different
1. **Proven comments.** The agent writes a test for a suspected bug, runs it in a sandbox, and only comments if it fails. The same test then runs with the suggested change applied, and a change that still fails is not offered.
2. **Learns** from past PR comments and team habits.
3. **Risk notes** on what a PR could break.
4. **One-click fixes** using GitHub suggested changes.
5. **Chat in the PR**, and it remembers pushback.

## Stack
- Model: Meta Muse Ember 1.1 on Vertex AI (`muse-ember-1.1`, Preview, `global` location, Responses API only)
- Agent: LangGraph, with LangChain for model calls and tools
- Server: Python with FastAPI, on Cloud Run
- GitHub App for webhooks and posting reviews
- Tree-sitter to find functions and callers
- Linters: Ruff, ESLint
- Firestore for the allowlist, pause switch, spending caps and memory
- An isolated sandbox for running tests, with no secrets

## Flow
1. PR opens, GitHub sends a webhook to Cloud Run.
2. Verify the signature, then check the allowlist, pause switch, repo config and spending cap.
3. Fetch the diff, run the linters.
4. The agent reviews, using its tools to read files, search the repo, find callers and run tests.
5. Post the summary, risk notes, inline comments and fixes.

## Controls
- App set to "Only on this account" for private use. To share, make it public with a Firestore allowlist.
- Turn it off per repo in the app's installation settings.
- A `.redpen.yml` config file in each repo: enabled, skip drafts, ignored paths.
- PR commands: `@redpen pause` and `@redpen resume` (repo collaborators only).
- A global pause switch and a spending cap for each account.

## Cost
About 81 paise per review at ₹93 to the dollar, so roughly ₹81 for 100 PRs.
The GitHub App is free, and Cloud Run's free tier usually covers hosting.

### Open questions
- Agent runs make several model calls per PR; real cost may be 3–10× the single-call estimate.
- Sandbox: a separate Cloud Run job or gVisor-isolated service with no service-account permissions and no network.

## Milestones
1. Bot posts a hello comment.
2. Basic review from the diff.
3. Agent with tools and linters.
4. Access control and controls.
5. Sandbox proof.
6. Fixes, chat, memory and risk notes.
