"""Script level: every function of a script on top, what it calls below it, and who uses it above it."""
from dataclasses import dataclass, field

from .flow import fold
from .layout import GAP, H, HEAD, MARGIN, W, at, esc, line, sheet, Block, LINE, CH

NOTE = 27                                                  # characters per line in a function box


@dataclass
class Node:
    """One function in the call tree."""
    key: str
    kind: str                                              # call (this script), other (another script), again (drawn elsewhere)
    title: str
    note: list                                             # lines in the box, the one-liner is the hover text
    state: str = "written"
    link: str = ""
    kids: list = field(default_factory=list)


def card(n: Node) -> Block:
    """Draw one function box: its name, dashed border when the one-liner is not written in the code."""
    name = [p for p in fold(n.title, NOTE)] or [n.title]
    rows = [(t, "b") for t in name] + [(t, "") for t in n.note]
    w, h = max(NOTE, *(len(t) for t, _ in rows)) * CH + 22, len(rows) * LINE + 14
    body = f'<rect class="sh{"" if n.state.startswith("written") else " gap"}" x="{-w / 2:.1f}" width="{w:.1f}" height="{h}"/>'
    if n.kind in ("call", "again"):
        body += f'<path class="ln" d="M{-w / 2 + 5:.1f} 0V{h}M{w / 2 - 5:.1f} 0V{h}"/>'
    for i, (t, c) in enumerate(rows):
        body += f'<text class="{c}" x="{-w / 2 + 11:.1f}" y="{18 + i * LINE}">{esc(t)}</text>'
    tip = "" if n.kind == "users" else f' data-k="{esc(n.key)}"'
    go = f' data-go="{esc(n.link)}"' if n.link else ""
    return Block(w / 2, w / 2, h, f'<g class="k-{n.kind}" data-q="{esc(n.key)}"{tip}{go}>{body}</g>')


def grow(n: Node) -> Block:
    """Draw a function with its calls below it: side by side when they fit, otherwise as a list under it."""
    top = card(n)
    if not n.kids:
        return top
    kids = [grow(k) for k in n.kids]
    total = sum(k.l + k.r for k in kids) + 18 * (len(kids) - 1)
    calls = lambda k: f'<g class="edge" data-e="{esc(n.key)}&gt;{esc(k.key)}"/>'
    if total <= W:
        x, y, svg, xs = -total / 2, top.h + 2 * GAP - 8, top.svg, []
        for k, b in zip(n.kids, kids):
            xs.append(x + b.l)
            svg += line(f"M{x + b.l:.1f} {top.h + 16}V{y - 2}") + at(x + b.l, y, b.svg) + calls(k)
            x += b.l + b.r + 18
        svg += line(f"M0 {top.h}V{top.h + 16}M{min(xs + [0]):.1f} {top.h + 16}H{max(xs + [0]):.1f}", False)
        return Block(max(top.l, total / 2), max(top.r, total / 2), y + max(b.h for b in kids), svg)
    rail, y, svg, right = -top.l + 14, top.h + 14, top.svg, top.r
    for k, b in zip(n.kids, kids):
        x = rail + 26 + b.l
        svg += line(f"M{rail:.1f} {y + 14}H{x - card(k).l - 2:.1f}") + at(x, y, b.svg) + calls(k)
        right, last, y = max(right, x + b.r), y + 14, y + b.h + 12
    return Block(top.l, right, y - 12, svg + line(f"M{rail:.1f} {top.h}V{last}", False))


def size(n):
    """Count the boxes of a tree."""
    return 1 + sum(size(k) for k in n.kids)


def script_sheets(roots, title) -> list[str]:
    """Pack the trees of a script on sheets, largest text size kept, a tree that is too tall is split."""
    done, queue = [], list(roots)
    while queue:
        r = queue.pop(0)
        b = grow(r)
        while b.h > H or b.l + b.r > W:
            main = r.kids[0] if r.kind == "users" else r
            big = max(main.kids, key=size, default=None)
            if big is None:
                break
            if size(big) > 1:                              # its own tree, a reference stays here
                queue.insert(0, Node(big.key, big.kind, big.title, big.note, big.state, big.link, big.kids))
                main.kids[main.kids.index(big)] = Node(big.key, "again", big.title, ["(own tree on this page)"], link=big.link)
            else:                                          # only single boxes: cut the list in two
                half = len(main.kids) // 2
                queue.insert(0, Node(main.key, "again", main.title, ["(continued)"], link=main.link, kids=main.kids[half:]))
                main.kids = main.kids[:half]
            b = grow(r)
        done.append(b)
    pages, x, y, row, svg = [], 0, 0, 0, ""
    for b in done:
        w = b.l + b.r
        if x and x + w > W:
            x, y, row = 0, y + row + 34, 0
        if y and y + b.h > H:
            pages.append(svg)
            x = y = row = 0
            svg = ""
        svg += at(MARGIN + x + b.l, MARGIN + HEAD + y, b.svg)
        x, row = x + w + 26, max(row, b.h)
    pages.append(svg)
    return [sheet(p, title, i, len(pages)) for i, p in enumerate(pages, 1)]
