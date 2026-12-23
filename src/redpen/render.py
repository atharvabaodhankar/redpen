from urllib.parse import urlencode

from redpen.diff import FileDiff
from redpen.schema import Finding, Review

MIN_CONFIDENCE = 0.6  # below this a finding is noise, not signal

BADGE = {
    "must_fix": "🔴 Must fix",
    "should_fix": "🟠 Should fix",
    "nice_to_have": "🔵 Nice to have",
}
RISK_ICON = {"high": "🔴", "medium": "🟠", "low": "🟢"}
ORDER = {"must_fix": 0, "should_fix": 1, "nice_to_have": 2}


def keep(review: Review) -> list[Finding]:
    """Confident findings, most severe first."""
    kept = [f for f in review.findings if f.confidence >= MIN_CONFIDENCE]
    return sorted(kept, key=lambda f: (ORDER[f.severity], -f.confidence))


def risk_level(review: Review) -> str:
    levels = {r.level for r in review.risks}
    return next((lvl for lvl in ("high", "medium", "low") if lvl in levels), "low")


def card_url(base: str, review: Review, findings: list[Finding], author: str) -> str:
    must = sum(f.severity == "must_fix" for f in findings)
    query = {
        "author": author,
        "must": must,
        "should": sum(f.severity == "should_fix" for f in findings),
        "nice": sum(f.severity == "nice_to_have" for f in findings),
        "risk": risk_level(review),
        "files": len(review.walkthrough),
    }
    return f"{base.rstrip('/')}/card.svg?{urlencode(query)}"


def comment_body(f: Finding) -> str:
    body = (
        f"**{BADGE[f.severity]} · {f.title}**\n\n"
        f"**Problem:** {f.problem}\n\n**Fix:** {f.fix}\n\n**If we skip it:** {f.if_skipped}"
    )
    if f.suggestion is not None:
        body += f"\n\n```suggestion\n{f.suggestion.rstrip()}\n```"
    return body


def inline_comments(
    findings: list[Finding], files: list[FileDiff]
) -> tuple[list[dict], list[Finding]]:
    """Review comments GitHub will accept, plus findings that fall outside the diff."""
    by_path = {f.path: f for f in files}
    comments, outside = [], []
    for f in findings:
        fd = by_path.get(f.path)
        end = f.end_line or f.line
        span = set(range(f.line, end + 1))
        if fd is None or f.line > end or not span <= fd.commentable:
            outside.append(f)
            continue
        c = {"path": f.path, "line": end, "side": "RIGHT", "body": comment_body(f)}
        if end != f.line:
            c |= {"start_line": f.line, "start_side": "RIGHT"}
        comments.append(c)
    return comments, outside


def summary_body(
    review: Review, findings: list[Finding], outside: list[Finding], author: str, card_base: str
) -> str:
    out = []
    if card_base:
        alt = f"redpen review: {len(findings)} findings, {risk_level(review)} risk"
        url = card_url(card_base, review, findings, author)
        out.append(f'<p align="center"><img src="{url}" alt="{alt}" width="720"></p>\n')
    out.append(f"Hey @{author} 👋 {review.summary.strip()}\n")

    if review.risks:
        out.append("### ⚠️ What this could break\n")
        out.append("| Risk | Area | Why |\n|:-:|---|---|")
        for r in review.risks:
            out.append(f"| {RISK_ICON[r.level]} {r.level} | {r.area} | {r.why} |")
        out.append("")

    if findings:
        out.append("### 🔍 Findings\n")
        for i, f in enumerate(findings, 1):
            out.append(f"{i}. {BADGE[f.severity]}: **{f.title}** `{f.path}:{f.line}`")
        out.append("")
    else:
        out.append(
            "### ✅ Nothing to fix\n\nI read every changed line and found no real problems.\n"
        )

    if outside:
        out.append("<details><summary>📌 Findings on lines outside this diff</summary>\n")
        for f in outside:
            out.append(f"#### `{f.path}:{f.line}`\n\n{comment_body(f)}\n")
        out.append("</details>\n")

    if review.walkthrough:
        n = len(review.walkthrough)
        out.append(f"<details><summary>📂 Walkthrough · {n} file{'s' * (n != 1)}</summary>\n")
        out.append("| File | What changed |\n|---|---|")
        out.extend(f"| `{w.path}` | {w.change} |" for w in review.walkthrough)
        out.append("\n</details>\n")

    if review.diagram:
        out.append("<details><summary>🗺️ How the change flows</summary>\n")
        out.append(f"```mermaid\n{review.diagram.strip()}\n```\n\n</details>\n")

    out.append(
        "<sub>✒️ redpen · reply with a question to chat · "
        "`@redpen pause` stops reviews on this PR</sub>"
    )
    return "\n".join(out)
