from html import escape

RISK_COLORS = {"low": "#22c55e", "medium": "#f59e0b", "high": "#ef4444"}


def card_svg(author: str, must: int, should: int, nice: int, risk: str, proven: int) -> str:
    """Animated review header. GitHub shows SVG images in comments, and CSS animations run."""
    author = escape(author[:39])  # GitHub logins are at most 39 characters
    risk = risk if risk in RISK_COLORS else "low"
    color = RISK_COLORS[risk]
    if must:
        verdict = f"{must} thing{'s' * (must != 1)} to fix before merging"
    elif should:
        verdict = "Safe to merge, with a few improvements"
    else:
        verdict = "Looks good. Ready to ship"
    stats = [
        ("must fix", must, "#ef4444"),
        ("should fix", should, "#f59e0b"),
        ("nice to have", nice, "#60a5fa"),
        ("proven by tests", proven, "#34d399"),
    ]
    tiles = "".join(
        f'<g class="tile" style="animation-delay:{0.9 + i * 0.15:.2f}s" '
        f'transform="translate({40 + i * 165},126)">'
        f'<rect width="150" height="58" rx="12" fill="#ffffff0d" stroke="#ffffff1a"/>'
        f'<text x="16" y="30" class="num" fill="{c}">{n}</text>'
        f'<text x="16" y="47" class="lbl">{label}</text></g>'
        for i, (label, n, c) in enumerate(stats)
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="720" height="200" viewBox="0 0 720 200">
<defs>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="#18181b"/><stop offset="1" stop-color="#27141a"/></linearGradient>
<linearGradient id="ink" x1="0" x2="1"><stop offset="0" stop-color="#f43f5e"/>
<stop offset="1" stop-color="#fb923c"/></linearGradient>
</defs>
<style>
text{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}}
.brand{{font-size:15px;font-weight:700;fill:#fafafa;letter-spacing:.5px}}
.hi{{font-size:22px;font-weight:600;fill:#fafafa}}
.verdict{{font-size:14px;fill:#d4d4d8}}
.num{{font-size:22px;font-weight:700}}
.lbl{{font-size:11px;fill:#a1a1aa;text-transform:uppercase;letter-spacing:.8px}}
.pill{{font-size:11px;font-weight:700;fill:{color};letter-spacing:.8px}}
.stroke{{stroke-dasharray:260;stroke-dashoffset:260;animation:draw 1.1s .2s ease-out forwards}}
.fade{{opacity:0;animation:up .6s ease-out forwards}}
.tile{{opacity:0;animation:up .5s ease-out forwards}}
.pulse{{animation:pulse 2.4s 1.6s ease-in-out infinite;transform-origin:640px 40px}}
@keyframes draw{{to{{stroke-dashoffset:0}}}}
@keyframes up{{from{{opacity:0;transform:translateY(6px)}}to{{opacity:1}}}}
@keyframes pulse{{50%{{opacity:.55}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important;opacity:1!important;stroke-dashoffset:0!important}}}}
</style>
<rect width="720" height="200" rx="18" fill="url(#bg)"/>
<text x="40" y="44" class="brand">✒️ redpen</text>
<path class="stroke" d="M40 92 C 120 86, 220 98, 300 90" stroke="url(#ink)" stroke-width="3" fill="none" stroke-linecap="round"/>
<text x="40" y="80" class="hi fade" style="animation-delay:.3s">Review for @{author}</text>
<text x="40" y="110" class="verdict fade" style="animation-delay:.6s">{verdict}</text>
<g class="pulse"><rect x="590" y="26" width="100" height="26" rx="13" fill="{color}22" stroke="{color}"/>
<text x="640" y="43" text-anchor="middle" class="pill">{risk.upper()} RISK</text></g>
{tiles}
</svg>"""
