from html import escape

INK = "#1b1b1b"
MUTED = "#6b6b6b"
RED = "#d1201c"  # proofreader's red
# The nib from docs/img/logo.svg, on the logo's own 1024 grid. Its tip is at 248,705.
NIB = (
    f'<path fill="{RED}" d="M240 698L380 364Q480 335 561 263L681 380Q620 455 587 564L257 712Z"/>'
    f'<path fill="{RED}" stroke="{RED}" stroke-width="22" stroke-linejoin="round" '
    'd="M580 212L733 359L720 373L567 226Z"/>'
    '<path stroke="#fff" stroke-width="20" d="M240 713L470 478"/>'
    '<circle cx="470" cy="478" r="32" fill="#fff"/>'
)
LOGO = (
    f'<g transform="translate(26 14) scale(.041)">{NIB}<path fill="none" stroke="{RED}" '
    'stroke-width="34" stroke-linecap="round" '
    'd="M237 745C237 800 300 812 360 812C480 812 560 775 675 775C720 775 760 782 788 793"/></g>'
)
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
    end = 34 + w
    # A clean review gets a tick; otherwise the underline ends in a loop, like a signature.
    flourish = (
        "l10 11l30 -40" if not must and not should else "c30 -3 30 -22 14 -20c-16 2 -6 26 34 16"
    )
    underline = f"M34 121C{34 + w * 0.3:.0f} 114 {34 + w * 0.65:.0f} 126 {end:.0f} 118{flourish}"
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
{LOGO}
<text x="64" y="46" font-size="15" font-weight="700" fill="{RED}">redpen</text>
<text x="126" y="46" font-size="14" fill="{MUTED}">review for @{author}</text>
<text x="640" y="46" font-size="13" font-weight="600" fill="{INK}" text-anchor="middle">{risk.capitalize()} risk</text>
{mark}
<text x="34" y="108" font-size="27" font-weight="600" fill="{INK}">{escape(verdict)}</text>
<path class="ink line" pathLength="1" d="{underline}"/>
<text x="34" y="160" font-size="14" xml:space="preserve">{_counts(must, should, nice, proven)}</text>
</svg>"""


LOOP = 10  # seconds
COLS = 40
STEP = 16.4  # pixels between bits


def _digits(sha: str) -> str:
    return "".join(c for c in sha.lower() if c in "0123456789abcdef")[:40].ljust(40, "0")


def _marks(digits: str) -> list[tuple[int, int, str]]:
    """One proofreader's mark per row, as (first bit, last bit, path). The commit picks where."""
    marks = []
    for row, length in enumerate((5, 11, 7)):
        first = 2 + int(digits[row], 16) * (COLS - length - 6) // 15
        a, b = 34 + first * STEP - 3, 34 + (first + length) * STEP - 6
        y = 131 + row * 29  # the middle of this row's bits
        mid, half = (a + b) / 2, (b - a) / 2
        if row == 0:  # circle it
            path = (
                f"M{mid + half * 0.4:.0f} {y - 14}C{mid - half * 1.5:.0f} {y - 18} "
                f"{mid - half * 1.7:.0f} {y + 15} {mid:.0f} {y + 13}"
                f"C{mid + half * 1.8:.0f} {y + 12} {mid + half * 1.5:.0f} {y - 16} "
                f"{mid - half * 0.4:.0f} {y - 12}"
            )
        elif row == 1:  # squiggle under it
            path = f"M{a:.0f} {y + 10}q5 -6 10 0" + "t10 0" * round((b - a) / 10 - 1)
        else:  # strike it out, ending in the "delete" loop
            path = (
                f"M{a - 5:.0f} {y + 2}C{mid - 20:.0f} {y - 4} {mid + 20:.0f} {y + 4} {b + 6:.0f} {y}"
                "c16 -3 20 -17 9 -17c-11 0 -8 20 14 18"
            )
        marks.append((first, first + length - 1, path))
    # Sign off: the logo's swoosh under the last row, then a tick.
    marks.append((0, -1, "M34 236C44 244 230 226 400 233C520 238 590 240 622 230l14 14l46 -58"))
    return marks


def working_svg(author: str, sha: str, files: int, lines: int) -> str:
    """Shown while a review runs: the logo's nib proofreads the commit id, written in binary."""
    author = escape(author[:39])
    scope = (
        f"{files} file{'s' * (files != 1)}  ·  {lines} new line{'s' * (lines != 1)}  ·  "
        "the review will replace this card"
    )
    digits = _digits(sha)
    marks = _marks(digits)
    css, ink, bits = [], [], []
    for row, (_, _, path) in enumerate(marks):
        start = row * 21 + 6  # percent of the loop
        end = start + 13
        css.append(
            f"@keyframes m{row}{{0%,{start}%{{stroke-dashoffset:1;opacity:0}}"
            f"{start + 0.1}%{{stroke-dashoffset:1;opacity:1}}"
            f"{end}%,94%{{stroke-dashoffset:0;opacity:1}}99%,100%{{stroke-dashoffset:0;opacity:0}}}}"
            f"@keyframes n{row}{{0%,{start - 2}%{{offset-distance:0%;opacity:0}}"
            f"{start}%{{offset-distance:0%;opacity:1}}{end}%{{offset-distance:100%;opacity:1}}"
            f"{end + 2}%,100%{{offset-distance:100%;opacity:0}}}}"
            f"@keyframes h{row}{{0%,{start}%{{fill:#cfcfcf}}{end}%,94%{{fill:{RED}}}"
            "99%,100%{fill:#cfcfcf}}"
        )
        ink.append(
            f'<path class="m" pathLength="1" style="animation-name:m{row}" d="{path}"/>'
            f'<g class="n" style="offset-path:path(\'{path}\');animation-name:n{row}">'
            f'<g transform="scale(.085) translate(-248 -705)">{NIB}</g></g>'
        )
    for i, bit in enumerate("".join(f"{int(c, 16):04b}" for c in digits)):
        row, col = divmod(i, COLS)
        first, last, _ = marks[row]
        look = (
            f'class="b hit" style="animation-name:h{row}"'
            if first <= col <= last
            else f'class="b" style="animation-delay:{LOOP * (row * 0.21 + col / COLS * 0.18):.2f}s"'
        )
        bits.append(f'<text {look} x="{34 + col * STEP:.1f}" y="{136 + row * 29}">{bit}</text>')
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="720" height="262" viewBox="0 0 720 262" role="img" aria-label="redpen is reviewing the change by @{author}">
<style>
text{{font-family:{FONT}}}
.b{{font:600 13px ui-monospace,SFMono-Regular,Consolas,Menlo,monospace;fill:#cfcfcf;animation:bit {LOOP}s linear infinite}}
@keyframes bit{{0%{{fill:#cfcfcf}}2%,14%{{fill:{INK}}}40%,100%{{fill:#cfcfcf}}}}
.m{{fill:none;stroke:{RED};stroke-width:2.8;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:1;stroke-dashoffset:1;opacity:0;animation:{LOOP}s linear infinite}}
.n{{offset-rotate:0deg;opacity:0;animation:{LOOP}s linear infinite}}
{"".join(css)}
@supports not (offset-path:path("M0 0")){{.n{{display:none}}}}
@media (prefers-reduced-motion:reduce){{.b,.m,.n{{animation:none!important}}.b{{fill:{INK}}}.hit{{fill:{RED}}}.m{{stroke-dashoffset:0;opacity:1}}}}
</style>
<rect x=".5" y=".5" width="719" height="261" rx="10" fill="#fff" stroke="#e3e3e3"/>
{LOGO}
<text x="64" y="46" font-size="15" font-weight="700" fill="{RED}">redpen</text>
<text x="126" y="46" font-size="14" fill="{MUTED}">review for @{author}</text>
<text x="34" y="80" font-size="25" font-weight="600" fill="{INK}">Reading your code, bit by bit</text>
<text x="34" y="102" font-size="13" fill="{MUTED}" xml:space="preserve">{scope}</text>
{"".join(bits)}
{"".join(ink)}
</svg>"""
