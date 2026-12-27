import logging
from dataclasses import dataclass
from typing import Any

import httpx
from langchain_core.language_models import BaseChatModel

from redpen.diff import FileDiff, parse_diff
from redpen.prompts import SYSTEM, user_prompt
from redpen.render import inline_comments, keep, summary_body
from redpen.repo_config import RepoConfig
from redpen.schema import Review

log = logging.getLogger(__name__)

MAX_PATCH_CHARS = 60_000  # shortcut: very large PRs are reviewed only up to this size; chunk later


@dataclass
class Outcome:
    findings: int = 0
    must_fix: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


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


async def new_changes(gh, repo: str, payload: dict, pr_files: list[FileDiff]) -> list[FileDiff]:
    """On a push, only what the push changed; GitHub only accepts comments on PR diff lines."""
    if payload["action"] != "synchronize" or not payload.get("before"):
        return pr_files
    try:
        pushed = parse_diff(await gh.compare_diff(repo, payload["before"], payload["after"]))
    except httpx.HTTPStatusError:
        return pr_files  # force-push: the old commit is gone, review everything
    by_path = {f.path: f for f in pr_files}
    for f in pushed:
        f.commentable &= by_path[f.path].commentable if f.path in by_path else set()
    return [f for f in pushed if f.path in by_path]


async def run_review(
    model: BaseChatModel, pr: dict[str, Any], files: list[FileDiff], notes: str
) -> tuple[Review, dict]:
    prompt = user_prompt(
        pr["title"], pr.get("body") or "", pr["user"]["login"], diff_text(files), notes
    )
    out = await model.with_structured_output(Review, include_raw=True).ainvoke(
        [("system", SYSTEM), ("user", prompt)]
    )
    if out["parsed"] is None:
        raise ValueError(f"model returned no valid review: {out.get('parsing_error')}")
    return out["parsed"], getattr(out["raw"], "usage_metadata", None) or {}


async def review_pull_request(
    gh, model: BaseChatModel, payload: dict[str, Any], cfg: RepoConfig, card_base: str
) -> Outcome:
    repo = payload["repository"]["full_name"]
    pr = payload["pull_request"]
    pr_files = parse_diff(await gh.pr_diff(repo, pr["number"]))
    files = await new_changes(gh, repo, payload, pr_files)
    files = [f for f in files if not f.deleted and not cfg.ignores(f.path)]
    if not files:
        return Outcome()
    review, usage = await run_review(model, pr, files, cfg.instructions)
    findings = keep(review)
    comments, outside = inline_comments(findings, files)
    body = summary_body(review, findings, outside, pr["user"]["login"], card_base)
    await gh.review(repo, pr["number"], pr["head"]["sha"], body, comments)
    return Outcome(
        findings=len(findings),
        must_fix=sum(f.severity == "must_fix" for f in findings),
        input_tokens=usage.get("input_tokens", 0),
        output_tokens=usage.get("output_tokens", 0),
    )
