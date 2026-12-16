"""The animated hexagon backdrop, written inline into site/index.html.

A port of the "Backdrop" scene from the author's HUD theme for the Claude desktop app
(recoloured cyan): a dim hex grid on near-black, two soft glows, traces that walk the hexagon
edges (each carrying a slow travelling pulse) and lit cells that breathe, denser toward the
lower right. It is built once from a fixed seed, so it is the same on every build.

Only the shapes are generated here. Colours and animation live in style.css (under
.backdrop), which also hides the pulses and stops the breathing for readers who ask for
reduced motion. Classes and ids carry a bd- prefix so nothing leaks into the page.

    uv run python pipeline/build_backdrop.py
"""
from __future__ import annotations

import math
import re

from common import SITE

VBW, VBH = 1600, 1000
S = 24                      # hexagon radius
W = S * math.sqrt(3)        # hexagon width
SEED = 7
# start x, start y, heading (degrees, screen coordinates), length in edges
TRACES = [
    (1580, 980, 205, 34), (1560, 760, 190, 30), (1420, 990, 245, 26), (1200, 980, 215, 28),
    (1590, 520, 175, 24), (40, 60, 20, 30), (20, 380, -10, 26), (420, 20, 60, 22),
    (960, 30, 120, 24), (60, 900, -35, 26), (820, 980, -70, 20),
]
START, END = "<!-- backdrop:start -->", "<!-- backdrop:end -->"


def seeded(seed: int):
    """The same linear congruential generator as the original, so the scene matches it."""
    s = seed & 0xFFFFFFFF

    def rand() -> float:
        nonlocal s
        s = (s * 1664525 + 1013904223) & 0xFFFFFFFF
        return s / 4294967296
    return rand


def js_round(v: float) -> int:
    return math.floor(v + 0.5)


def f(n: float) -> str:
    return f"{n:.1f}"


def grid():
    """Hexagon vertices (insertion-ordered, like the original's Map), their edges, and centres."""
    pos: dict[str, tuple[float, float]] = {}
    adj: dict[str, dict[str, None]] = {}     # dict as an ordered set
    centers: list[tuple[float, float]] = []

    def vertex(x: float, y: float) -> str:
        k = f"{js_round(x * 2)},{js_round(y * 2)}"
        if k not in pos:
            pos[k] = (x, y)
            adj[k] = {}
        return k

    for r in range(-1, math.ceil(VBH / (1.5 * S)) + 2):
        cy = S + 1.5 * S * r
        odd = r % 2 == 1
        for c in range(-1, math.ceil(VBW / W) + 2):
            cx = (0 if odd else W / 2) + c * W
            centers.append((cx, cy))
            ids = [vertex(cx + S * math.cos(math.radians(60 * j + 30)),
                          cy + S * math.sin(math.radians(60 * j + 30))) for j in range(6)]
            for j in range(6):
                a, b = ids[j], ids[(j + 1) % 6]
                adj[a][b] = None
                adj[b][a] = None
    return pos, adj, centers


def build_scene() -> str:
    pos, adj, centers = grid()
    rand = seeded(SEED)
    taken: set[str] = set()

    def nearest(x: float, y: float) -> str:
        best, bd = "", math.inf
        for k, (qx, qy) in pos.items():
            d = (qx - x) ** 2 + (qy - y) ** 2
            if d < bd:
                best, bd = k, d
        return best

    def walk(x: float, y: float, deg: float, steps: int) -> list[tuple[float, float]]:
        dx, dy = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        cur = nearest(x, y)
        out = [pos[cur]]
        taken.add(cur)
        for _ in range(steps):
            hx, hy = pos[cur]
            best, score = "", -math.inf
            for nb in adj[cur]:
                if nb in taken:
                    continue
                qx, qy = pos[nb]
                if qx < -30 or qx > VBW + 30 or qy < -30 or qy > VBH + 30:
                    continue
                s = ((qx - hx) * dx + (qy - hy) * dy) / S + rand() * 1.5
                if s > score:
                    best, score = nb, s
            if not best:
                break
            taken.add(best)
            cur = best
            out.append(pos[cur])
        return out

    paths = []
    for i, (x, y, deg, n) in enumerate(TRACES):
        pts = walk(x, y, deg, n)
        if len(pts) < 4:
            continue
        d = "".join(f"{'M' if j == 0 else 'L'}{f(px)} {f(py)}" for j, (px, py) in enumerate(pts))
        speed = f"bd-s{i % 4}"
        paths += [f'<path class="bd-trace" d="{d}"/>',
                  f'<path class="bd-glow {speed}" pathLength="100" d="{d}"/>',
                  f'<path class="bd-pulse {speed}" pathLength="100" d="{d}"/>',
                  f'<circle class="bd-tip" cx="{f(pts[-1][0])}" cy="{f(pts[-1][1])}" r="2.6"/>']

    cells = []   # lit cells, more of them toward the lower right
    for cx, cy in centers:
        if cx < 0 or cx > VBW or cy < 0 or cy > VBH:
            continue
        bias = 0.25 + 0.75 * (cx / VBW) * (cy / VBH)
        if rand() > 0.09 * bias:
            continue
        pts = " ".join(f"{f(cx + (S - 3) * math.cos(math.radians(60 * j + 30)))},"
                       f"{f(cy + (S - 3) * math.sin(math.radians(60 * j + 30)))}" for j in range(6))
        cells.append(f'<polygon class="bd-cell bd-b{len(cells) % 3}" points="{pts}"/>')

    tile = (f"M{f(W / 2)} 0L{f(W)} {S // 2}L{f(W)} {S * 3 // 2}L{f(W / 2)} {S * 2}L0 {S * 3 // 2}"
            f"L0 {S // 2}Z M{f(W / 2)} {S * 2}L{f(W / 2)} {S * 3}")
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {VBW} {VBH}" preserveAspectRatio="xMidYMid slice" focusable="false">',
        "<defs>",
        f'<pattern id="bd-hex" patternUnits="userSpaceOnUse" width="{f(W)}" height="{S * 3}"><path class="bd-grid" d="{tile}"/></pattern>',
        '<radialGradient id="bd-ember" cx="0.92" cy="0.95" r="0.75"><stop offset="0" class="bd-ember-in"/><stop offset="1" class="bd-ember-out"/></radialGradient>',
        '<radialGradient id="bd-ember2" cx="0.05" cy="0.05" r="0.6"><stop offset="0" class="bd-ember2-in"/><stop offset="1" class="bd-ember2-out"/></radialGradient>',
        "</defs>",
        f'<rect class="bd-base" width="{VBW}" height="{VBH}"/>',
        f'<rect width="{VBW}" height="{VBH}" fill="url(#bd-ember)"/>',
        f'<rect width="{VBW}" height="{VBH}" fill="url(#bd-ember2)"/>',
        f'<rect width="{VBW}" height="{VBH}" fill="url(#bd-hex)"/>',
        *cells,
        *paths,
        "</svg>",
    ])


def write_backdrop() -> int:
    """Replace the markup between the backdrop markers in index.html; returns its size."""
    page = SITE / "index.html"
    html = page.read_text(encoding="utf-8")
    block = f'{START}\n<div class="backdrop" aria-hidden="true">\n{build_scene()}\n</div>\n{END}'
    pattern = re.compile(re.escape(START) + ".*?" + re.escape(END), re.S)
    if pattern.search(html):
        html = pattern.sub(lambda _: block, html)
    else:
        html = html.replace("<body>\n", f"<body>\n{block}\n", 1)
    page.write_text(html, encoding="utf-8", newline="\n")
    return len(block)


if __name__ == "__main__":
    print(f"wrote the backdrop into index.html ({write_backdrop() / 1024:.0f} kB)")
