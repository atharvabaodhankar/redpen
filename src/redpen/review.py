import logging
from typing import Any

from langchain_core.language_models import BaseChatModel

from redpen.diff import FileDiff, parse_diff
from redpen.prompts import SYSTEM, user_prompt
from redpen.render import inline_comments, keep, summary_body
from redpen.schema import Review

log = logging.getLogger(__name__)

MAX_PATCH_CHARS = 60_000  # shortcut: very large PRs are reviewed only up to this size; chunk later


def diff_text(files: list[FileDiff]) -> str:
    out, size = [], 0
    for f in files:
        if f.deleted:
            continue
        chunk = f"### {f.path}\n{f.patch}"
        if size + len(chunk) > MAX_PATCH_CHARS:
            out.append(f"### {f.path}\n(skipped: PR too large)")
            continue
        out.append(chunk)
        size += len(chunk)
    return "\n".join(out)


async def run_review(model: BaseChatModel, pr: dict[str, Any], files: list[FileDiff]) -> Review:
    prompt = user_prompt(pr["title"], pr.get("body") or "", pr["user"]["login"], diff_text(files))
    structured = model.with_structured_output(Review)
    return await structured.ainvoke([("system", SYSTEM), ("user", prompt)])


async def review_pull_request(gh, model: BaseChatModel, payload: dict[str, Any], card_base: str):
    repo = payload["repository"]["full_name"]
    pr = payload["pull_request"]
    files = parse_diff(await gh.pr_diff(repo, pr["number"]))
    if not files:
        return
    review = await run_review(model, pr, files)
    findings = keep(review)
    comments, outside = inline_comments(findings, files)
    body = summary_body(review, findings, outside, pr["user"]["login"], card_base)
    await gh.review(repo, pr["number"], pr["head"]["sha"], body, comments)
    log.info("reviewed %s#%s: %d findings", repo, pr["number"], len(findings))
