from html import escape

INK = "#1b1b1b"
MUTED = "#6b6b6b"
RED = "#d1201c"  # proofreader's red
FONT = '-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif'


def _verdict(must: int, should: int) -> str:
    if must:
        return f"{must} thing{'s' * (must != 1)} to fix before merging"
    if should:
        return "Safe to merge, with a few improvements"
    return "Looks good. Ready to merge"


def _counts(must: int, should: int, nice: int, proven: int) -> str:
    parts = [(must, "must fix"), (should, "should fix"), (nice, "nice to have")]
    spans = []
    for n, label in parts:
        color = INK if n else MUTED
        spans.append(
            f'<tspan font-weight="600" fill="{color}">{n}</tspan>'
            f'<tspan fill="{MUTED}"> {label}</tspan>'
        )
    if proven:
        spans.append(
            f'<tspan font-weight="600" fill="{RED}">{proven}</tspan>'
            f'<tspan fill="{RED}"> proven by a failing test</tspan>'
        )
    return '<tspan fill="#c4c4c4">   ·   </tspan>'.join(spans)


def card_svg(author: str, must: int, should: int, nice: int, risk: str, proven: int) -> str:
    """The review header: a white sheet with red pen marks drawn on as it loads.

    GitHub shows SVG images in comments and runs their CSS animations.
    """
    author = escape(author[:39])  # GitHub logins are at most 39 characters
    risk = risk if risk in {"low", "medium", "high"} else "low"
    verdict = _verdict(must, should)
    w = min(len(verdict) * 14.2, 600)  # underline spans the verdict, roughly
    underline = f"M34 120 C {34 + w * 0.3:.0f} 115, {34 + w * 0.65:.0f} 124, {34 + w:.0f} 116"
    mark = {
        "high": '<path class="ink ring" pathLength="1" d="M598 30 C 618 20, 684 22, 690 40 '
        'C 695 57, 640 63, 606 56 C 583 51, 584 33, 616 27"/>',
        "medium": '<path class="ink ring" pathLength="1" d="M604 54 C 625 50, 655 56, 678 51"/>',
        "low": "",
    }[risk]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="720" height="190" viewBox="0 0 720 190" role="img" aria-label="redpen review for @{author}: {verdict}, {risk} risk">
<style>
text{{font-family:{FONT}}}
.ink{{fill:none;stroke:{RED};stroke-width:2.6;stroke-linecap:round;stroke-dasharray:1;stroke-dashoffset:1}}
.line{{animation:draw .8s .2s cubic-bezier(.3,.6,.3,1) forwards}}
.ring{{animation:draw .7s 1s cubic-bezier(.3,.6,.3,1) forwards}}
@keyframes draw{{to{{stroke-dashoffset:0}}}}
@media (prefers-reduced-motion:reduce){{.ink{{animation:none;stroke-dashoffset:0}}}}
</style>
<rect x=".5" y=".5" width="719" height="189" rx="10" fill="#fff" stroke="#e3e3e3"/>
<text x="34" y="46" font-size="15" font-weight="700" fill="{RED}">redpen</text>
<text x="96" y="46" font-size="14" fill="{MUTED}">review for @{author}</text>
<text x="640" y="46" font-size="13" font-weight="600" fill="{INK}" text-anchor="middle">{risk.capitalize()} risk</text>
{mark}
<text x="34" y="108" font-size="27" font-weight="600" fill="{INK}">{escape(verdict)}</text>
<path class="ink line" pathLength="1" d="{underline}"/>
<text x="34" y="160" font-size="14" xml:space="preserve">{_counts(must, should, nice, proven)}</text>
</svg>"""
