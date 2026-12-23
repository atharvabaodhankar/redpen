from urllib.parse import urlencode

from redpen.diff import FileDiff
from redpen.sandbox.client import Proof
from redpen.schema import Finding, Review

MIN_CONFIDENCE = 0.6  # below this a finding is noise, not signal

BADGE = {
    "must_fix": "Must fix",
    "should_fix": "Should fix",
    "nice_to_have": "Nice to have",
}
ORDER = {"must_fix": 0, "should_fix": 1, "nice_to_have": 2}


def proof_of(f: Finding, proofs: dict) -> Proof | None:
    """The sandbox run backing a finding, judged by what really ran, not by the model's claim."""
    return proofs.get(f.proof_test_path) if f.proof_test_path else None


def is_proven(f: Finding, proofs: dict) -> bool:
    p = proof_of(f, proofs)
    return p is not None and p.result.verdict == "proven"


def fix_works(f: Finding, proofs: dict) -> bool | None:
    """Whether the test passed with the suggestion applied. None: not tried, or no clear answer."""
    p = proof_of(f, proofs)
    if p is None or p.with_fix is None:
        return None
    return {"not_reproduced": True, "proven": False}.get(p.with_fix.verdict)


def label(severity: str, proven: bool, fix_tested: bool) -> str:
    return BADGE[severity] + ", proven" * proven + ", fix tested" * fix_tested


def keep(review: Review, proofs: dict | None = None, least: str = "nice_to_have") -> list[Finding]:
    """Confident findings, proven ones first within each severity. A passing proof drops one,
    and so does being less serious than `least`."""
    proofs = proofs or {}
    kept = []
    for f in review.findings:
        p = proof_of(f, proofs)
        if p is not None and p.result.verdict == "not_reproduced":
            continue
        if ORDER[f.severity] > ORDER[least]:
            continue
        if f.confidence >= MIN_CONFIDENCE or is_proven(f, proofs):
            kept.append(f)
    return sorted(kept, key=lambda f: (ORDER[f.severity], not is_proven(f, proofs), -f.confidence))


def risk_level(review: Review) -> str:
    levels = {r.level for r in review.risks}
    return next((lvl for lvl in ("high", "medium", "low") if lvl in levels), "low")


def _lower_first(text: str) -> str:
    """'This PR adds' -> 'this PR adds', but leave 'API' and 'PR' alone."""
    if len(text) > 1 and text[0].isupper() and not text[1].isupper():
        return text[0].lower() + text[1:]
    return text


def card_url(
    base: str,
    review: Review,
    findings: list[Finding],
    author: str,
    proven: int = 0,
    still_open: int = 0,
) -> str:
    must = sum(f.severity == "must_fix" for f in findings) + still_open
    query = {
        "author": author,
        "must": must,
        "should": sum(f.severity == "should_fix" for f in findings),
        "nice": sum(f.severity == "nice_to_have" for f in findings),
        "risk": risk_level(review),
        "proven": proven,
    }
    return f"{base.rstrip('/')}/card.svg?{urlencode(query)}"


def working_body(base: str, author: str, sha: str, files: list[FileDiff]) -> str:
    """The comment posted the moment a review starts; the summary replaces it."""
    alt = "redpen is reading this change. The review will replace this comment."
    if not base:
        return alt
    lines = sum(len(f.added) for f in files)
    query = urlencode({"author": author, "sha": sha, "files": len(files), "lines": lines})
    url = f"{base.rstrip('/')}/working.svg?{query}"
    return f'<p align="center"><img src="{url}" alt="{alt}" width="720"></p>'


def failed_body(prefix: str) -> str:
    return (
        "redpen could not finish this review. Nothing is wrong with your PR; "
        f"comment `{prefix} review` to try again."
    )


def _open_lines(still_open: list[dict]) -> str:
    return "\n".join(f"- **{f['title']}.** `{f['path']}:{f['line']}`" for f in still_open)


def check_result(done: dict, fail: bool) -> tuple[str, str, str]:
    """The PR check's conclusion, title and text for a finished review."""
    found, must = done["found"], done["must_fix"]
    still_open = [f for f in done["open"] if f not in found]
    if must:
        title = f"{must} to fix before merging"
        title += f", {len(still_open)} still open from before" if still_open else ""
    elif still_open:
        title = f"{len(still_open)} still to fix from an earlier review"
    elif found:
        n = len(found)
        title = f"Safe to merge, {n} improvement{'s' * (n != 1)} suggested"
    else:
        title = "Nothing to fix"
    text = [done["summary"]] if done["summary"] else []
    if found:
        text.append(
            "\n".join(
                f"- **{f['title']}.** {label(f['severity'], f['proven'], f['fix_tested'])}. "
                f"`{f['path']}:{f['line']}`"
                for f in found
            )
        )
    if still_open:
        text.append("Still open from an earlier review:\n\n" + _open_lines(still_open))
    conclusion = ("failure" if fail else "neutral") if must or still_open else "success"
    return conclusion, title, "\n\n".join(text) or title


def fence(text: str, lang: str = "") -> str:
    ticks = "````" if "```" in text else "```"
    return f"{ticks}{lang}\n{text.rstrip()}\n{ticks}"


def comment_body(f: Finding, proofs: dict | None = None) -> str:
    proofs = proofs or {}
    proven, works = is_proven(f, proofs), fix_works(f, proofs)
    body = (
        f"**{label(f.severity, proven, works is True)} · {f.title}**\n\n"
        f"**Problem:** {f.problem}\n\n**Fix:** {f.fix}\n\n**If we skip it:** {f.if_skipped}"
    )
    if works is False:
        body += (
            "\n\nI had an exact change to suggest, but the test below still failed with it, "
            "so I left it out."
        )
    elif f.suggestion is not None:
        body += "\n\n" + fence(f.suggestion, "suggestion")
        if works:
            body += "\n\nI tested this change: the test below fails now, and passes with it."
    if proven:
        proof = proofs[f.proof_test_path]
        lang = "python" if f.proof_test_path.endswith(".py") else "js"
        body += (
            "\n\n<details><summary>Proof: a test that fails while this bug "
            f"exists</summary>\n\n`{f.proof_test_path}`\n\n{fence(proof.code, lang)}\n\n"
            f"Output:\n\n{fence(proof.result.output[-1200:])}\n\n"
        )
        if works:
            body += f"Output with the change:\n\n{fence(proof.with_fix.output[-400:])}\n\n"
        body += "</details>"
    return body


def inline_comments(
    findings: list[Finding], files: list[FileDiff], proofs: dict | None = None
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
        c = {"path": f.path, "line": end, "side": "RIGHT", "body": comment_body(f, proofs)}
        if end != f.line:
            c |= {"start_line": f.line, "start_side": "RIGHT"}
        comments.append(c)
    return comments, outside


def summary_body(
    review: Review,
    findings: list[Finding],
    outside: list[Finding],
    author: str,
    card_base: str,
    proofs: dict | None = None,
    prefix: str = "@redpen",
    still_open: list[dict] | None = None,
) -> str:
    """still_open: must-fix findings from earlier reviews, in files this push left alone."""
    proofs, still_open = proofs or {}, still_open or []
    proven = sum(is_proven(f, proofs) for f in findings)
    out = []
    if card_base:
        alt = f"redpen review: {len(findings)} findings, {risk_level(review)} risk"
        url = card_url(card_base, review, findings, author, proven, len(still_open))
        out.append(f'<p align="center"><img src="{url}" alt="{alt}" width="720"></p>\n')
    out.append(f"@{author}, {_lower_first(review.summary.strip())}\n")

    if review.risks:
        out.append("### What this could break\n")
        out.append("| Risk | Area | Why |\n|---|---|---|")
        for r in sorted(review.risks, key=lambda r: ("high", "medium", "low").index(r.level)):
            out.append(f"| {r.level.capitalize()} | {r.area} | {r.why} |")
        out.append("")

    if findings:
        out.append("### Findings\n")
        for i, f in enumerate(findings, 1):
            kind = label(f.severity, is_proven(f, proofs), fix_works(f, proofs) is True)
            out.append(f"{i}. **{f.title}.** {kind}. `{f.path}:{f.line}`")
        if proven:
            tested = any(fix_works(f, proofs) for f in findings)
            out.append(
                "\nProven means I wrote a test for the finding, ran it in an isolated sandbox, "
                "and the test failed."
                + " Fix tested means the same test passed with my suggested change."
                * tested
            )
        out.append("")
    else:
        new = " new" if still_open else ""
        out.append(
            f"### Nothing{new} to fix\n\nI read every changed line and found no{new or ' real'} "
            "problems.\n"
        )

    if still_open:
        out.append(f"### Still to fix from an earlier review\n\n{_open_lines(still_open)}\n")

    if outside:
        out.append("<details><summary>Findings on lines outside this diff</summary>\n")
        for f in outside:
            out.append(f"#### `{f.path}:{f.line}`\n\n{comment_body(f, proofs)}\n")
        out.append("</details>\n")

    if review.walkthrough:
        n = len(review.walkthrough)
        out.append(f"<details><summary>Walkthrough of {n} file{'s' * (n != 1)}</summary>\n")
        out.append("| File | What changed |\n|---|---|")
        out.extend(f"| `{w.path}` | {w.change} |" for w in review.walkthrough)
        out.append("\n</details>\n")

    if review.diagram:
        out.append("<details><summary>How the change flows</summary>\n")
        out.append(f"```mermaid\n{review.diagram.strip()}\n```\n\n</details>\n")

    out.append(
        "<sub>redpen. Reply to any comment to discuss it; "
        f"`{prefix} pause` stops reviews on this PR.</sub>"
    )
    return "\n".join(out)
