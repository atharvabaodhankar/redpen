import logging
from collections import Counter
from typing import Any

import httpx
from langchain_core.language_models import BaseChatModel
from langgraph.errors import GraphRecursionError

from redpen.agent import agent_review
from redpen.code_index import changed_functions
from redpen.diff import FileDiff, parse_diff
from redpen.linters import lint
from redpen.prompts import SYSTEM, user_prompt
from redpen.render import (
    check_result,
    failed_body,
    fix_works,
    inline_comments,
    is_proven,
    keep,
    risk_level,
    summary_body,
    working_body,
)
from redpen.repo_config import RepoConfig
from redpen.schema import Finding, Review
from redpen.tools import make_tools
from redpen.workspace import Edit, TooLarge, Workspace

log = logging.getLogger(__name__)

MAX_PATCH_CHARS = 60_000  # shortcut: very large PRs are reviewed only up to this size; chunk later


def record(
    review: Review, findings: list[Finding], proofs: dict, note: int, still_open: list[dict]
) -> dict:
    """What the dashboard keeps about a finished review."""
    found = [
        f.model_dump(include={"path", "line", "severity", "title", "problem", "fix"})
        | {"proven": is_proven(f, proofs), "fix_tested": fix_works(f, proofs) is True}
        for f in findings
    ]
    return {
        "status": "done",
        "summary": review.summary,
        "risk": risk_level(review),
        "risks": [r.model_dump() for r in review.risks],
        "comment": note,
        "findings": len(found),
        "must_fix": sum(f["severity"] == "must_fix" for f in found),
        "should_fix": sum(f["severity"] == "should_fix" for f in found),
        "proven": sum(f["proven"] for f in found),
        "found": found,
        "open": [f for f in found if f["severity"] == "must_fix"] + still_open,
    }


def diff_text(files: list[FileDiff]) -> str:
    out, size = [], 0
    for f in files:
        chunk = f"### {f.path}\n{f.patch}"
        if size + len(chunk) > MAX_PATCH_CHARS:
            out.append(f"### {f.path}\n(skipped: PR too large)")
            continue
        out.append(chunk)
        size += len(chunk)
    return "\n".join(out)


async def new_changes(
    gh, repo: str, payload: dict, pr_files: list[FileDiff]
) -> tuple[list[FileDiff], set[str]]:
    """On a push, only what the push changed; GitHub only accepts comments on PR diff lines.
    Also the PR's other files, which this review does not read."""
    if payload["action"] != "synchronize" or not payload.get("before"):
        return pr_files, set()
    try:
        pushed = parse_diff(await gh.compare_diff(repo, payload["before"], payload["after"]))
    except httpx.HTTPStatusError:
        return pr_files, set()  # force-push: the old commit is gone, review everything
    by_path = {f.path: f for f in pr_files}
    for f in pushed:
        f.commentable &= by_path[f.path].commentable if f.path in by_path else set()
    unread = {f.path for f in pr_files if not f.deleted} - {f.path for f in pushed}
    return [f for f in pushed if f.path in by_path], unread


def prompt_for(pr: dict[str, Any], files: list[FileDiff], notes: str, context: str = "") -> str:
    return user_prompt(
        pr["title"], pr.get("body") or "", pr["user"]["login"], diff_text(files), notes, context
    )


async def repo_context(ws: Workspace, files: list[FileDiff]) -> str:
    """Changed functions and linter hints, so the agent knows where to look first."""
    funcs = [
        f"- {name} ({f.path}:{start}-{end})"
        for f in files
        for name, start, end in changed_functions(ws.resolve(f.path), f.added)
    ]
    hints = await lint(ws.root, [f.path for f in files])
    parts = []
    if funcs:
        parts.append("Changed functions (check their callers):\n" + "\n".join(funcs))
    if hints:
        parts.append("Linter hints:\n" + "\n".join(hints[:40]))
    return "\n\n".join(parts)


async def run_review(
    model: BaseChatModel, pr: dict[str, Any], files: list[FileDiff], notes: str, callbacks=()
) -> Review:
    """Diff-only review: one model call. Used when the repo cannot be checked out."""
    prompt = prompt_for(pr, files, notes)
    out = await model.with_structured_output(Review, include_raw=True).ainvoke(
        [("system", SYSTEM), ("user", prompt)], config={"callbacks": list(callbacks)}
    )
    if out["parsed"] is None:
        raise ValueError(f"model returned no valid review: {out.get('parsing_error')}")
    return out["parsed"]


async def files_to_review(
    gh, payload: dict[str, Any], cfg: RepoConfig
) -> tuple[list[FileDiff], set[str]]:
    repo = payload["repository"]["full_name"]
    pr_files = parse_diff(await gh.pr_diff(repo, payload["pull_request"]["number"]))
    files, unread = await new_changes(gh, repo, payload, pr_files)
    return [f for f in files if not f.deleted and not cfg.ignores(f.path)], unread


async def review_pull_request(
    gh,
    model: BaseChatModel,
    payload: dict[str, Any],
    files: list[FileDiff],
    cfg: RepoConfig,
    card_base: str,
    sandbox=None,
    callbacks=(),
    prefix: str = "@redpen",
    still_open: list[dict] | None = None,
) -> dict:
    """Review and post. Returns what the dashboard keeps. Callbacks see every model call, so
    spend is counted even if this fails midway."""
    repo = payload["repository"]["full_name"]
    pr = payload["pull_request"]
    author, sha = pr["user"]["login"], pr["head"]["sha"]
    still_open = still_open or []
    note = await gh.comment(repo, pr["number"], working_body(card_base, author, sha, files))
    link = f"https://github.com/{repo}/pull/{pr['number']}#issuecomment-{note}"
    check = await gh.start_check(repo, sha, link)
    try:
        done = await _review(
            gh, model, repo, pr, files, note, cfg, card_base, sandbox, callbacks, prefix, still_open
        )
    except Exception:  # never leave the card or the check running for good
        await gh.finish_check(repo, check, "neutral", "Could not finish", failed_body(prefix))
        await gh.edit_comment(repo, note, failed_body(prefix))
        raise
    await gh.finish_check(repo, check, *check_result(done, cfg.fail_check))
    return done


async def try_fixes(sandbox, tarball: bytes, findings: list[Finding], proofs: dict) -> None:
    """Run each proof again with the suggested change applied. No model calls."""
    backs = Counter(f.proof_test_path for f in findings)
    for f in findings:
        # A test that backs two findings needs both fixes, so it cannot judge one alone.
        if f.suggestion is None or not is_proven(f, proofs) or backs[f.proof_test_path] > 1:
            continue
        proof = proofs[f.proof_test_path]
        fix = Edit(f.path, f.line, f.end_line or f.line, f.suggestion)
        proof.with_fix = await sandbox.prove(tarball, f.proof_test_path, proof.code, fix)


async def _review(
    gh, model, repo, pr, files, note, cfg, card_base, sandbox, callbacks, prefix, still_open
) -> dict:
    """Review the files, post inline comments, then turn comment `note` into the summary."""
    proofs: dict = {}
    tarball = b""
    try:
        tarball = await gh.tarball(repo, pr["head"]["sha"])
        with Workspace(tarball) as ws:
            prompt = prompt_for(pr, files, cfg.instructions, await repo_context(ws, files))
            tools = make_tools(ws, sandbox if cfg.proofs else None, tarball, proofs)
            review = await agent_review(model, tools, prompt, callbacks)
    except (TooLarge, httpx.HTTPError, GraphRecursionError) as e:
        log.warning("agent review unavailable for %s (%r), using the diff only", repo, e)
        review = await run_review(model, pr, files, cfg.instructions, callbacks)
    findings = keep(review, proofs, cfg.post)
    await try_fixes(sandbox, tarball, findings, proofs)
    still_open = [  # unless this review found it again
        old
        for old in still_open
        if not any(f.path == old["path"] and abs(f.line - old["line"]) <= 3 for f in findings)
    ]
    comments, outside = inline_comments(findings, files, proofs)
    author = pr["user"]["login"]
    body = summary_body(review, findings, outside, author, card_base, proofs, prefix, still_open)
    if comments:
        n = len(comments)
        link = f"https://github.com/{repo}/pull/{pr['number']}#issuecomment-{note}"
        intro = f"{n} comment{'s' * (n != 1)} on this change. [Read the summary]({link})."
        await gh.review(repo, pr["number"], pr["head"]["sha"], intro, comments)
    await gh.edit_comment(repo, note, body)
    return record(review, findings, proofs, note, still_open)
