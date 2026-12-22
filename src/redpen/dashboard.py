import time
from datetime import UTC, datetime
from html import escape

CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#121212);--ink:light-dark(#1b1b1b,#ececec);
--muted:light-dark(#6b6b6b,#9a9a9a);--rule:light-dark(#e6e6e6,#2a2a2a);--track:light-dark(#efefef,#242424);
--red:light-dark(#d1201c,#ff5a4f)}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Inter,-apple-system,"Segoe UI",Helvetica,Arial,sans-serif;overflow-x:clip}
main{max-width:1040px;margin:0 auto;padding:clamp(24px,5vw,56px) max(5vw,16px)}
header{display:flex;justify-content:space-between;align-items:baseline;gap:16px;margin-bottom:clamp(28px,5vw,56px)}
.mark{color:var(--red);font-weight:700;font-size:18px}
.state{font-size:14px;color:var(--muted)}.state b{color:var(--ink);font-weight:600}
h1{font:600 clamp(32px,5vw,52px)/1.05 "Inter Tight",Inter,-apple-system,"Segoe UI",sans-serif;margin:0 0 6px;letter-spacing:-.01em;max-width:16ch}
h1 .u{position:relative;white-space:nowrap}
h1 svg{position:absolute;left:-2%;bottom:-.18em;width:104%;height:.35em;overflow:visible}
h1 path{fill:none;stroke:var(--red);stroke-width:3;stroke-linecap:round;stroke-dasharray:1;stroke-dashoffset:1;animation:draw .9s .3s cubic-bezier(.3,.6,.3,1) forwards}
@keyframes draw{to{stroke-dashoffset:0}}
.sub{color:var(--muted);margin:14px 0 0}
.figs{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin:clamp(28px,5vw,48px) 0;border-top:1px solid var(--rule)}
.figs div{padding:18px 20px 0 0}
.figs b{display:block;font-size:34px;font-weight:600;line-height:1.1}
.figs span{font-size:14px;color:var(--muted)}
.figs .red b{color:var(--red)}
h2{font-size:18px;font-weight:600;margin:clamp(32px,5vw,56px) 0 8px}
.row{display:grid;grid-template-columns:minmax(0,10em) minmax(0,1fr) minmax(0,15em);gap:16px;align-items:center;padding:12px 0;border-top:1px solid var(--rule);font-size:15px}
.bar{height:6px;background:var(--track);border-radius:3px;overflow:hidden}
.bar i{display:block;height:100%;background:var(--ink);border-radius:3px}
.row.limit .bar i{background:var(--red)}
.row small{font-size:14px;color:var(--muted);text-align:right;font-variant-numeric:tabular-nums}
.row.limit small b{color:var(--red)}.row small b{color:var(--ink);font-weight:600}
.row{grid-template-columns:minmax(0,10em) minmax(0,1fr) minmax(0,15em) auto}
form{display:inline-flex;gap:8px;align-items:center;margin:0}
.acts{display:flex;gap:8px;justify-content:flex-end}
input{font:inherit;font-size:14px;color:var(--ink);background:var(--bg);border:1px solid var(--rule);border-radius:6px;padding:6px 8px;width:13em}
input[type=number]{width:5.5em}
button{font:inherit;font-size:14px;color:var(--ink);background:var(--track);border:0;border-radius:6px;padding:7px 12px;cursor:pointer}
button:hover{filter:brightness(.94)}button.go{background:var(--red);color:light-dark(#fff,#121212);font-weight:600}
input:focus-visible,button:focus-visible{outline:2px solid var(--red);outline-offset:2px}
label{font-size:14px;color:var(--muted);display:inline-flex;gap:6px;align-items:center}
.power{display:flex;gap:14px;align-items:center;flex-wrap:wrap;justify-content:flex-end}
.add{display:flex;gap:12px 28px;flex-wrap:wrap;padding:16px 0;border-top:1px solid var(--rule)}
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:15px}
th,td{text-align:left;padding:11px 12px 11px 0;border-top:1px solid var(--rule)}
th{font-size:13px;font-weight:500;color:var(--muted);border-top:0}
.n{text-align:right;font-variant-numeric:tabular-nums}
td.hot{color:var(--red);font-weight:600}
a{color:inherit;text-decoration-color:var(--rule);text-underline-offset:3px}a:hover{text-decoration-color:currentColor}
.empty{color:var(--muted);padding:14px 0;border-top:1px solid var(--rule)}
@media(max-width:600px){.row{grid-template-columns:1fr;gap:6px}.row small{text-align:left}.acts{justify-content:flex-start;flex-wrap:wrap}
table{font-size:13px}.stack thead{display:none}.stack tr{display:grid;padding-block:10px;border-top:1px solid var(--rule)}
.stack td{display:flow-root;border:0;padding:3px 0;padding-inline-start:8em;text-align:start}
.stack td::before{content:attr(data-l);float:inline-start;width:7.5em;margin-inline-start:-8em;color:var(--muted);font-weight:400}}
@media(prefers-reduced-motion:reduce){h1 path{animation:none;stroke-dashoffset:0}}
"""


REMOVE = """ onsubmit="return confirm('Stop reviewing pull requests for this account?')\""""


def money(usd: float) -> str:
    return f"${usd:,.2f}"


def ago(ts: float) -> str:
    s = int(time.time() - ts)
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if s >= size:
            return f"{s // size}{unit} ago"
    return "just now"


def action(do: str, label: str, owner: str = "", fields: str = "", attrs: str = "") -> str:
    """A one-button form that posts back to /dashboard."""
    hidden = f'<input type="hidden" name="owner" value="{escape(owner)}">' if owner else ""
    return (
        f'<form method="post"{attrs}>{hidden}{fields}'
        f'<button name="do" value="{do}"{" class=go" if do == "resume" else ""}>{label}</button></form>'
    )


def cap_field(cap: float, label: str) -> str:
    return (
        f'<label>{label}<input type="number" name="usd" value="{cap:.2f}" '
        'min="0" max="100" step="0.01" required></label>'
    )


def budget_row(owner: str, spent: float, cap: float) -> str:
    share = spent / cap if cap > 0 else 1.0
    status = "At limit" if share >= 0.9 else "Nearly used" if share >= 0.7 else "On track"
    cls = "row limit" if share >= 0.9 else "row"
    return (
        f'<div class="{cls}"><div>{escape(owner)}</div>'
        f'<div class="bar" role="meter" aria-label="{escape(owner)} monthly budget" '
        f'aria-valuenow="{spent:.4f}" aria-valuemin="0" aria-valuemax="{cap}">'
        f'<i style="width:{min(share, 1) * 100:.1f}%"></i></div>'
        f"<small><b>{status}</b>, {money(spent)} of {money(cap)}</small>"
        f'<div class="acts">{action("cap", "Save", owner, cap_field(cap, "Cap $"))}'
        f"{action('disallow', 'Remove', owner, attrs=REMOVE)}</div></div>"
    )


def review_row(r: dict) -> str:
    repo, number = escape(r["repo"]), int(r["number"])
    proven = int(r.get("proven", 0))
    return (
        f'<tr><td><a href="https://github.com/{repo}/pull/{number}">{repo}#{number}</a></td>'
        f"<td>@{escape(r.get('author', ''))}</td>"
        f"<td class=n>{int(r.get('findings', 0))}</td><td class=n>{int(r.get('must_fix', 0))}</td>"
        f"<td class='n{' hot' if proven else ''}'>{proven}</td>"
        f"<td class=n>${r.get('usd', 0):.4f}</td><td class=n>{ago(r['at'])}</td></tr>"
    )


def render(config: dict, budgets: list[tuple[str, float, float]], reviews: list[dict]) -> str:
    now = datetime.now(UTC)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    month = [r for r in reviews if r["at"] >= start]
    must = sum(r.get("must_fix", 0) for r in month)
    spent = sum(r.get("usd", 0) for r in month)
    figs = [
        ("reviews", f"{len(month):,}", ""),
        ("findings posted", f"{sum(r.get('findings', 0) for r in month):,}", ""),
        ("proven by a failing test", f"{sum(r.get('proven', 0) for r in month):,}", "red"),
        ("spent", money(spent), ""),
    ]
    bug = "bug" if must == 1 else "bugs"
    state = "<b>Paused</b>, no reviews run" if config["paused"] else "<b>Reviewing</b>"
    power = action("resume", "Resume reviews") if config["paused"] else action("pause", "Pause all")
    owner = '<label>GitHub account<input name="owner" maxlength="39" required></label>'
    add = action("allow", "Allow", fields=owner) + action(
        "cap", "Save", "default", cap_field(config["default_cap_usd"], "Cap for new accounts $")
    )
    rows = "".join(review_row(r) for r in reviews[:25])
    table = (
        '<div class="scroll"><table class="stack"><thead><tr><th>Pull request</th><th>Author</th>'
        "<th class=n>Findings</th><th class=n>Must fix</th><th class=n>Proven</th>"
        f"<th class=n>Cost</th><th class=n>When</th></tr></thead><tbody>{rows}</tbody></table></div>"
        if rows
        else '<div class="empty">No reviews yet. Open a pull request in an allowed repo.</div>'
    )
    meters = "".join(budget_row(*b) for b in budgets) or (
        '<div class="empty">No one is allowed yet. Add a GitHub account below.</div>'
    )
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>redpen dashboard</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Inter+Tight:wght@600&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body><main>
<header><div class="mark">redpen</div><div class="power"><div class="state">{state}</div>{power}</div></header>
<h1>{must:,} {bug} <span class="u">caught<svg viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><path pathLength="1" d="M1 6 C 25 2, 60 9, 99 4"/></svg></span> before merge in {now:%B}</h1>
<p class="sub">Must-fix findings this month, across every allowed repo.</p>
<section class="figs">{"".join(f'<div class="{c}"><b>{v}</b><span>{k}</span></div>' for k, v, c in figs)}</section>
<h2>Accounts and monthly budgets</h2>{meters}
<div class="add">{add}</div>
<h2>Recent reviews</h2>{table}
</main>
<script>{{for(const c of document.querySelectorAll('.stack td')){{let i=0,p=c;while(p=p.previousElementSibling)i+=p.colSpan;c.dataset.l=c.closest('table').rows[0].cells[i]?.textContent||''}}}}</script>
</body></html>"""
