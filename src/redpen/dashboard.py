import time
from datetime import UTC, datetime
from html import escape

CSS = """
:root{--bg:#0f0f11;--card:#18181b;--line:rgba(255,255,255,.10);--ink:#fafafa;--muted:#a1a1aa;
--track:#27272a;--good:#0aac23;--warning:#fbb315;--critical:#dc3c3d;--accent:#f43f5e}
@media (prefers-color-scheme:light){:root{--bg:#fafafa;--card:#fff;--line:rgba(11,11,11,.10);
--ink:#0b0b0b;--muted:#52525b;--track:#e7e7e7}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
main{max-width:1040px;margin:0 auto;padding:40px 24px}
header{display:flex;align-items:center;justify-content:space-between;margin-bottom:28px}
.brand{font-weight:700;font-size:18px}.brand span{background:linear-gradient(90deg,#f43f5e,#fb923c);
-webkit-background-clip:text;background-clip:text;color:transparent}
.pill{border:1px solid var(--line);border-radius:999px;padding:4px 12px;font-size:12px;font-weight:600}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:20px 24px}
.hero{display:flex;gap:24px;align-items:flex-end;flex-wrap:wrap}
.hero .value{font-size:56px;font-weight:600;line-height:1}.label{color:var(--muted);font-size:13px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:16px;margin:16px 0}
.tile .value{font-size:28px;font-weight:600}
h2{font-size:15px;margin:28px 0 12px}
.meter{display:grid;grid-template-columns:160px 1fr 230px;gap:16px;align-items:center;padding:10px 0;
border-top:1px solid var(--line)}.meter:first-of-type{border-top:0}
.track{height:8px;border-radius:999px;background:var(--track);overflow:hidden}
.fill{height:100%;border-radius:999px}
.state{font-size:12px;color:var(--muted);text-align:right;font-variant-numeric:tabular-nums}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:10px 8px;border-top:1px solid var(--line)}
th{color:var(--muted);font-weight:500;font-size:12px;border-top:0}
td.num{text-align:right;font-variant-numeric:tabular-nums}th.num{text-align:right}
a{color:inherit;text-decoration:none}a:hover{text-decoration:underline}
.empty{color:var(--muted);padding:12px 0}
"""

STATUS = [
    (0.9, "critical", "⛔ At limit"),
    (0.7, "warning", "⚠️ Nearly used"),
    (0, "good", "✓ On track"),
]


def money(usd: float) -> str:
    return f"${usd:,.2f}" if usd >= 0.01 or usd == 0 else f"${usd:.4f}"


def ago(ts: float) -> str:
    s = int(time.time() - ts)
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if s >= size:
            return f"{s // size}{unit} ago"
    return "just now"


def meter(owner: str, spent: float, cap: float) -> str:
    share = spent / cap if cap > 0 else 1.0
    _, color, label = next(s for s in STATUS if share >= s[0])
    width = min(share, 1) * 100
    return (
        f'<div class="meter" title="{escape(owner)}: {money(spent)} of {money(cap)} ({share:.0%})">'
        f"<div>{escape(owner)}</div>"
        f'<div class="track" role="meter" aria-valuenow="{spent:.4f}" aria-valuemin="0" '
        f'aria-valuemax="{cap}" aria-label="{escape(owner)} monthly budget">'
        f'<div class="fill" style="width:{width:.1f}%;background:var(--{color})"></div></div>'
        f'<div class="state">{label} · {money(spent)} / {money(cap)}</div></div>'
    )


def render(config: dict, budgets: list[tuple[str, float, float]], reviews: list[dict]) -> str:
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    month = [r for r in reviews if r["at"] >= start]
    must = sum(r.get("must_fix", 0) for r in month)
    tiles = [
        ("Reviews this month", f"{len(month):,}"),
        ("Findings posted", f"{sum(r.get('findings', 0) for r in month):,}"),
        ("Proven by tests", f"{sum(r.get('proven', 0) for r in month):,}"),
        ("Spent this month", money(sum(r.get("usd", 0) for r in month))),
    ]
    state = "⏸ Paused" if config["paused"] else "● Live"
    rows = "".join(
        f'<tr><td><a href="https://github.com/{escape(r["repo"])}/pull/{int(r["number"])}">'
        f"{escape(r['repo'])}#{int(r['number'])}</a></td><td>@{escape(r.get('author', ''))}</td>"
        f"<td class=num>{int(r.get('findings', 0))}</td><td class=num>{int(r.get('must_fix', 0))}</td>"
        f"<td class=num>{int(r.get('proven', 0))}</td>"
        f"<td class=num>${r.get('usd', 0):.4f}</td><td class=num>{ago(r['at'])}</td></tr>"
        for r in reviews[:25]
    )
    table = (
        "<table><thead><tr><th>Pull request</th><th>Author</th><th class=num>Findings</th>"
        f"<th class=num>Must fix</th><th class=num>Proven</th><th class=num>Cost</th><th class=num>When</th></tr></thead>"
        f"<tbody>{rows}</tbody></table>"
        if rows
        else '<div class="empty">No reviews yet. Open a pull request in an allowed repo.</div>'
    )
    meters = "".join(meter(*b) for b in budgets) or '<div class="empty">Allowlist is empty.</div>'
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>redpen dashboard</title>
<style>{CSS}</style></head><body><main>
<header><div class="brand">✒️ <span>redpen</span></div><div class="pill">{state}</div></header>
<section class="card hero"><div><div class="value">{must:,}</div></div>
<div class="label">must-fix bugs caught before merge this month</div></section>
<section class="tiles">{"".join(f'<div class="card tile"><div class="label">{k}</div><div class="value">{v}</div></div>' for k, v in tiles)}</section>
<h2>Monthly budgets</h2><section class="card">{meters}</section>
<h2>Recent reviews</h2><section class="card">{table}</section>
</main></body></html>"""
