"""Turns stored reviews into what the dashboard pages show."""

import re
from collections import Counter
from datetime import UTC, datetime, timedelta, tzinfo

from markupsafe import Markup, escape

STALE = 15 * 60  # a review "running" longer than this lost its server
RANGES = {7: "7 days", 30: "30 days", 90: "90 days"}
COST_TOPS = [round(m * 10**e, 6) for e in range(-3, 4) for m in (2, 4, 6, 10)]  # chart top lines
EVERY = {7: 1, 30: 5, 90: 3}  # the charts label every nth column

WHEN = {
    "push": ("Every push", "When the pull request opens, then again on each push."),
    "open": ("Once, when it opens", "Later pushes are reviewed only if someone asks."),
    "ask": ("Only when asked", "Waits for a comment, or for you to start it here."),
}
POST = {
    "nice_to_have": ("Everything", "Must fix, should fix and nice to have."),
    "should_fix": ("Real problems", "Must fix and should fix."),
    "must_fix": ("Blockers only", "Just what has to be fixed before merging."),
}
EFFORT = {
    "low": ("Quick", "Shorter thinking, lowest cost."),
    "medium": ("Balanced", "The usual choice."),
    "high": ("Deep", "Thinks longer. Costs more and takes longer."),
}
SEVERITY = {"must_fix": "Must fix", "should_fix": "Should fix", "nice_to_have": "Nice to have"}


def code(text: str) -> Markup:
    """The model writes `names` in backticks. Everything is escaped first."""
    return Markup(re.sub(r"`([^`\n]+)`", r"<code>\1</code>", str(escape(text))))


def money(usd: float) -> str:
    if 0 < usd < 0.0005:
        return "<$0.001"
    return f"${usd:,.2f}" if usd >= 0.1 or not usd else f"${usd:.3f}"


def took(seconds: float | None) -> str:
    if seconds is None:
        return ""
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes}m {rest}s" if minutes else f"{rest}s"


def ago(then: float, now: float) -> str:
    s = int(now - then)
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if s >= size:
            return f"{s // size}{unit} ago"
    return "just now"


def tidy(r: dict, now: float) -> dict:
    """One review, ready to show. Reviews saved before a field existed get a fair default."""
    total, must = r.get("findings", 0), r.get("must_fix", 0)
    should = r.get("should_fix", total - must)
    status = r.get("status", "done")
    if status == "running" and now - r["at"] > STALE:
        status = "failed"
    earlier = len(r.get("open", [])) - must
    if status != "done":
        verdict = "Reviewing now" if status == "running" else "Could not finish"
    elif must:
        verdict = f"{must} to fix before merging"
    elif earlier > 0:
        verdict = f"{earlier} still to fix from an earlier review"
    else:
        verdict = "Some improvements" if total else "Nothing to fix"
    return r | {
        "status": status,
        "verdict": verdict,
        "total": total,
        "counts": {"must_fix": must, "should_fix": should, "nice_to_have": total - must - should},
        "proven": r.get("proven", 0),
        "title": r.get("title") or f"Pull request #{r['number']}",
        "url": f"https://github.com/{r['repo']}/pull/{r['number']}",
        "ago": ago(r["at"], now),
        "took": took(r.get("seconds")),
        "cost": money(r["usd"]) if "usd" in r else "",
    }


def window(days: int, now: float, zone: tzinfo) -> tuple[datetime, datetime, int]:
    """Start of the period before, start of this period, and days per chart column."""
    step = 7 if days > 30 else 1
    span = timedelta(days=13 * 7 if step == 7 else days)
    today = datetime.fromtimestamp(now, zone).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today + timedelta(days=1) - span
    return start - span, start, step


def figures(reviews: list[dict]) -> dict:
    done = [r for r in reviews if r["status"] == "done"]
    timed = [r["seconds"] for r in done if "seconds" in r]
    return {
        "reviews": len(done),
        "findings": sum(r["total"] for r in done),
        "must": sum(r["counts"]["must_fix"] for r in done),
        "proven": sum(r["proven"] for r in done),
        "seconds": sum(timed) / len(timed) if timed else None,
        "usd": sum(r.get("usd", 0) for r in reviews),
    }


def _top(peak: int) -> int:
    """The chart's top line: an even number, so the middle line is whole too."""
    return next(t for m in (1, 10, 100, 1000) for t in (2 * m, 4 * m, 6 * m, 10 * m) if t >= peak)


def _columns(reviews: list[dict], start: datetime, step: int, days: int):
    """The chart's columns, each with the reviews that fall inside it."""
    for i in range(13 if step == 7 else days):
        day = start + timedelta(days=i * step)
        end = day + timedelta(days=step)
        last = end - timedelta(days=1)
        short = f"{day.day} {day:%b}"
        inside = [r for r in reviews if day.timestamp() <= r["at"] < end.timestamp()]
        name = f"{short} to {last.day} {last:%b}" if step == 7 else short
        yield {"name": name, "short": short, "reviews": len(inside)}, inside


def overview(reviews: list[dict], days: int, now: float, zone: tzinfo) -> dict:
    """The numbers, the chart and the per-repo bars for one period."""
    before, start, step = window(days, now, zone)
    cut = start.timestamp()
    current = [r for r in reviews if r["at"] >= cut]
    previous = [r for r in reviews if before.timestamp() <= r["at"] < cut]
    columns = []
    for column, inside in _columns(current, start, step, days):
        counts = {k: sum(r["counts"][k] for r in inside) for k in SEVERITY}
        columns.append(column | {"counts": counts, "total": sum(counts.values())})
    by_repo, by_file = Counter(), Counter()
    for r in current:
        by_repo[r["repo"]] += r["total"]
        by_file.update((r["repo"], f["path"]) for f in r.get("found", []))
    return {
        "now": figures(current),
        "before": figures(previous) if previous else None,
        "repos": [(repo, n) for repo, n in by_repo.most_common(5) if n],
        "files": by_file.most_common(5),
        "columns": columns,
        "top": _top(max(c["total"] for c in columns)),
        "every": EVERY[days],
    }


def costs(
    spend: dict[tuple[str, str], float], reviews: list[dict], days: int, now: float, zone: tzinfo
) -> dict:
    """What the models cost: in total from the spending record, in detail from the reviews."""
    months: Counter = Counter()
    for (_, when), usd in spend.items():
        months[when] += usd
    this = datetime.fromtimestamp(now, UTC).strftime("%Y-%m")  # spending is kept in UTC months
    _, start, step = window(days, now, zone)
    priced = [r for r in reviews if "usd" in r]
    current = [r for r in priced if r["at"] >= start.timestamp()]
    by_repo, by_model = Counter(), Counter()
    for r in current:
        by_repo[r["repo"]] += r["usd"]
        by_model[r.get("model", "")] += r["usd"]
    columns = [
        c | {"usd": sum(r["usd"] for r in inside)}
        for c, inside in _columns(current, start, step, days)
    ]
    total, on_reviews = sum(spend.values()), sum(r["usd"] for r in priced)
    peak = max(c["usd"] for c in columns)
    return {
        "total": total,
        "month": months[this],
        "months": [
            (f"{datetime.strptime(when, '%Y-%m'):%B %Y}", usd)
            for when, usd in sorted(months.items(), reverse=True)[:12]
            if usd
        ],
        "average": on_reviews / len(priced) if priced else 0,
        "reviews": len(priced),
        "other": max(total - on_reviews, 0),
        "tokens": sum(r.get("tokens", 0) for r in priced),
        "period": sum(c["usd"] for c in columns),
        "repos": by_repo.most_common(5),
        "models": by_model.most_common(),
        "dearest": sorted(current, key=lambda r: -r["usd"])[:5],
        "columns": columns,
        "top": next(t for t in COST_TOPS if t >= peak),
        "every": EVERY[days],
    }
