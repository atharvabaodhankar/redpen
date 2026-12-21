# redpen

An AI pull request reviewer that only speaks up when it can prove it: it writes a
failing test for a suspected bug in a sandbox before commenting.

Runs on Google Cloud (Cloud Run + Vertex AI) as a GitHub App, for a handful of
repos, on a budget of under ₹100 a month.

See [docs/DESIGN.md](docs/DESIGN.md) for the full design.

## Roadmap
- [ ] 1. Bot posts a hello comment
- [ ] 2. Basic review from the diff
- [ ] 3. Agent with tools and linters
- [ ] 4. Access control and controls
- [ ] 5. Sandbox proof
- [ ] 6. Fixes, chat, memory and risk notes
