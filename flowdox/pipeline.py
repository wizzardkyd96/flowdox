"""Pipeline level: scripts and their imports, shared code on top, the end script at the bottom.

Why:
    A row holds a fixed number of scripts, so boxes keep their size (list scheduling with a width limit, the idea of
    Coffman and Graham 1972, https://doi.org/10.1007/BF00288685). Graphviz dot draws the lines: https://graphviz.org/docs/layouts/dot/
    A line that only repeats a longer way (A to C next to A to B to C) is left out of the drawing and named in the box
    of C as "also uses" (transitive reduction).
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .flow import fold
from .layout import CH, H, HEAD, LINE, MARGIN, PAGE_H, PAGE_W, at, esc, line, sheet

NAME, LAND_W = 24, 1123                                    # characters per box line, width of A4 landscape


def chain(repo, rel) -> set:
    """Collect a script and everything it needs, directly or through others."""
    seen, todo = {rel}, [rel]
    while todo:
        for g in repo.taken(todo.pop()):
            if g not in seen:
                seen.add(g)
                todo.append(g)
    return seen


def reduced(nodes, needs):
    """Split the direct imports into drawn lines and those already given by a longer way."""
    below = {}

    def reach(n, path=()):
        """Collect every file that a file needs, directly or through others."""
        if n not in below:
            below[n] = set()
            for g in needs[n]:
                if g not in path:
                    below[n] |= {g} | reach(g, (*path, n))
        return below[n]
    for n in nodes:
        reach(n)
    draw = {n: {g for g in needs[n] if not any(g in below[o] for o in needs[n] if o != g)} for n in nodes}
    return draw, {n: needs[n] - draw[n] for n in nodes}


def circle(left, needs, row):
    """Pick one script of an import circle that waits for nothing outside its circle."""
    def reach(n):
        """Collect the files a file needs that have no row yet."""
        seen, todo = set(), [n]
        while todo:
            for g in needs[todo.pop()]:
                if g not in row and g not in seen:
                    seen.add(g)
                    todo.append(g)
        return seen
    return [next(n for n in left if all(n in reach(g) for g in reach(n)))]


def name_lines(name):
    """Break a file name after an underscore so that it fits a box."""
    out = [""]
    for part in re.findall(r"[^_]*_|[^_]+$", name):
        if len(out[-1] + part) > NAME:
            out.append("")
        out[-1] += part
    return out


def rows(nodes, needs, width):
    """Give every script a row below all scripts it needs, at most width scripts per row."""
    row, count, left = {}, {}, sorted(nodes)
    while left:
        ready = [n for n in left if all(g in row for g in needs[n])] or circle(left, needs, row)
        for n in ready:
            r = max([row[g] + 1 for g in needs[n] if g in row], default=0)
            while count.get(r, 0) >= width:
                r += 1
            row[n], count[r] = r, count.get(r, 0) + 1
            left.remove(n)
    return row


def graphviz(dot: str) -> dict:
    """Let Graphviz place the boxes: the npm version when it is installed here, else the dot program."""
    here = Path(__file__).resolve().parent / "viz"
    if (here / "node_modules").exists() and shutil.which("node"):
        cmd = ["node", str(here / "viz.mjs")]
    elif shutil.which("dot"):
        cmd = ["dot", "-Tjson"]
    else:
        sys.exit(f"Graphviz is missing. Install it (https://graphviz.org/download/) or run 'npm install' in {here}")
    return json.loads(subprocess.run(cmd, input=dot, capture_output=True, text=True, encoding="utf-8", check=True, cwd=here).stdout)


def pipeline_sheets(*args, **kw) -> list[str]:
    """Draw the scripts with 4 per row, with 3 or 2 when lines make the drawing wider than A4, narrowest if none fits."""
    best = None
    for width in (4, 3, 2):
        w, sheets = draw_rows(*args, **kw, width=width)
        if best is None or w < best[0]:
            best = (w, sheets)
        if w <= PAGE_W:
            break
    return best[1]


def draw_rows(repo, nodes, title, names, link, ends=(), width=4) -> tuple[int, list[str]]:
    """Draw the scripts and cut the drawing between two rows when a sheet is full. Gives the sheet width too."""
    nodes = sorted(nodes)
    needs = {n: {g for g in repo.taken(n) if g in nodes} for n in nodes}
    draw, also = reduced(nodes, needs)
    row = rows(nodes, needs, width)
    text = {}
    for n in nodes:
        extra = fold("also uses: " + ", ".join(sorted(Path(names[g]).stem for g in also[n])), NAME) if also[n] else []
        text[n] = [(t, "b") for t in name_lines(n.split("/")[-1])] + [(folder(names[n]), "dim")] + [(t, "") for t in extra]
    size = {n: (NAME * CH + 14, len(text[n]) * LINE + 12) for n in nodes}
    dot = ["digraph{rankdir=TB;nodesep=0.12;ranksep=0.55;splines=true;node[shape=box,fixedsize=true,label=\"\"];edge[arrowhead=none]"]
    for i, n in enumerate(nodes):
        dot.append(f"n{i}[width={size[n][0] / 72:.3f},height={size[n][1] / 72:.3f}]")
    for r in sorted(set(row.values())):
        dot.append(f"r{r}[style=invis,width=0.01,height=0.01];{{rank=same;r{r};" + ";".join(f"n{nodes.index(n)}" for n in nodes if row[n] == r) + "}")
        if r:
            dot.append(f"r{r - 1}->r{r}[style=invis]")
    dot += [f"n{nodes.index(g)}->n{nodes.index(n)}" for n in nodes for g in sorted(draw[n])] + ["}"]
    g = graphviz("\n".join(dot))
    gw, gh = (float(v) for v in g["bb"].split(",")[2:])
    pos = {o["name"]: [float(v) for v in o["pos"].split(",")] for o in g["objects"] if "pos" in o}
    place = {n: (pos[f"n{i}"][0], gh - pos[f"n{i}"][1]) for i, n in enumerate(nodes)}
    lines = []
    ids = {o["_gvid"]: o["name"] for o in g["objects"]}
    for e in g.get("edges", []):
        a, b = ids[e["tail"]], ids[e["head"]]
        if a[0] == "n" and "pos" in e:
            p = [tuple(float(v) for v in q.split(",")) for q in e["pos"].split() if q[0] not in "es"]
            lines.append((nodes[int(a[1:])], nodes[int(b[1:])], [(x, gh - y) for x, y in p]))
    # cut between rows
    span = {}
    for n in nodes:
        t, b = place[n][1] - size[n][1] / 2, place[n][1] + size[n][1] / 2
        lo, hi = span.get(row[n], (t, b))
        span[row[n]] = (min(lo, t), max(hi, b))
    page_w = PAGE_W if gw + 2 * MARGIN <= PAGE_W else max(LAND_W, int(gw) + 2 * MARGIN)
    page_h = PAGE_W if page_w == LAND_W else PAGE_H         # a little too wide: A4 landscape
    order, cuts, top = sorted(span), [0.0], 0.0
    for r0, r1 in zip(order, order[1:]):
        if span[r1][1] - top > page_h - PAGE_H + H - 30:
            top = (span[r0][1] + span[r1][0]) / 2
            cuts.append(top)
    cuts.append(gh)
    out, conn, taken = [], {}, []
    for i, (y0, y1) in enumerate(zip(cuts, cuts[1:])):
        svg = ""
        for a, b, p in lines:
            ya, yb = p[0][1], p[-1][1]
            if yb < y0 or ya > y1:
                continue
            d = f"M{p[0][0]:.1f} {p[0][1]:.1f}C" + " ".join(f"{x:.1f} {y:.1f}" for x, y in p[1:])
            svg += f'<g class="edge" data-e="{esc(b)}&gt;{esc(a)}">{line(d, y0 <= yb <= y1, "ln" if ya < yb else "ln up")}</g>'
            for yc, there, mine in ((y1, i + 2, ya < y1 < yb), (y0, i, ya < y0 < yb)):
                if mine and 0 < yc < gh:
                    num = conn.setdefault((a, b, yc), len(conn) + 1)
                    y = yc - 9 if yc == y1 else yc + 9
                    x = cross(p, y)
                    while any(abs(x - u) < 19 and abs(y - v) < 19 for u, v in taken):       # keep circles apart
                        y += -20 if yc == y1 else 20
                        x = cross(p, y)
                    taken.append((x, y))
                    svg += f'<g class="k-ref"><title>{esc(names[a])} to {esc(names[b])}, sheet {there}</title>' \
                           f'<circle class="sh" cx="{x:.1f}" cy="{y:.1f}" r="9"/><text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="middle">{num}</text></g>'
        for n in nodes:
            x, y = place[n]
            if y0 <= y <= y1:
                w, h = size[n]
                box = f'<rect class="sh" x="{x - w / 2:.1f}" y="{y - h / 2:.1f}" width="{w:.1f}" height="{h}"/>'
                for k, (t, c) in enumerate(text[n]):
                    box += f'<text class="{c}" x="{x - w / 2 + 8:.1f}" y="{y - h / 2 + 17 + k * LINE:.1f}">{esc(t)}</text>'
                box = f'<g class="k-script{" k-last" if n in ends else ""}" data-s="{esc(n)}" data-k="{esc(n)}"' + (f' data-go="{link(n)}"' if link(n) else "") + f'>{box}</g>'
                svg += box
        clip = f'<clipPath id="c{abs(hash_(title))}_{i}"><rect x="-20" y="{y0:.1f}" width="{gw + 40:.0f}" height="{y1 - y0:.1f}"/></clipPath>'
        svg = clip + f'<g clip-path="url(#c{abs(hash_(title))}_{i})">{svg}</g>'
        out.append(at((page_w - gw) / 2, MARGIN + HEAD - y0 + 4, svg))
    return page_w, [sheet(s, title, i, len(out), page_w, page_h) for i, s in enumerate(out, 1)]


def folder(name):
    """Shorten the folder of a script to the width of a box."""
    f = name.rpartition("/")[0] or "(main folder)"
    return f if len(f) <= NAME else "..." + f[-NAME + 3:]


def hash_(t):
    """Give the same number for the same text on every run."""
    return sum(ord(c) * (i + 1) for i, c in enumerate(t))


def cross(p, y):
    """Find x where a curve passes height y."""
    best = (1e9, 0)
    for k in range(0, len(p) - 3, 3):
        for s in range(41):
            t = s / 40
            c = [(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3]
            x, v = (sum(ci * q[j] for ci, q in zip(c, p[k:k + 4])) for j in (0, 1))
            best = min(best, (abs(v - y), x))
    return best[1]
