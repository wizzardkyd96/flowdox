"""Places boxes top down and cuts the drawing into A4 sheets. Box and text sizes never shrink.

Rules:
    The first step is on top. Yes / no branches go left and right and join again below. Only a loop has a line back up.
    A sheet that is full continues on the next one. A branch or loop body that does not fit gets a sheet of its own.
    Both ends of a cut are black connectors with the number of the other sheet (ISO 5807 off-page connector).
"""
import html
import re
from dataclasses import dataclass, replace

from .flow import Box, If, Loop

PAGE_W, PAGE_H, MARGIN, HEAD = 794, 1123, 28, 44           # A4 portrait at 96 dpi
W, H = PAGE_W - 2 * MARGIN, PAGE_H - 2 * MARGIN - HEAD
CH, LINE, GAP = 7.25, 15, 24                               # room for the widest usual font at 12 px: Menlo and DejaVu Sans Mono 7.22, Consolas 6.6
esc = html.escape


@dataclass
class Block:
    """A placed part: extent left and right of its axis, height, SVG, and whether the flow goes on below it."""
    l: float
    r: float
    h: float
    svg: str
    open: bool = True


def at(x, y, svg):
    """Shift SVG to x, y."""
    return f'<g transform="translate({x:.1f},{y:.1f})">{svg}</g>'


def line(d, arrow=True, cls="ln"):
    """Draw a connection."""
    return f'<path class="{cls}" d="{d}"{" marker-end=\"url(#a)\"" if arrow else ""}/>'


def label(x, y, t, anchor="start"):
    """Write a small label next to a line."""
    return f'<text class="lab" x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}">{esc(t)}</text>'


TEXT = r"""(?<![fF\w}])(?:[rRbBuU]{0,2})(?:"[^"]*"|'[^']*')"""          # not an f-string, its names in {} count


def marked(text: str, names: dict) -> str:
    """Escape a line of code and mark the functions and constants in it that have a hover text."""
    if not names:
        return esc(text)
    out, end = "", 0
    ends = lambda n: r"(?=\()" if "." not in n and not names[n].startswith("const:") else r"(?!\w)"
    for m in re.finditer("|".join([TEXT, *(rf"(?<![\w.]){re.escape(n)}" + ends(n) for n in sorted(names, key=len, reverse=True))]), text):
        if m[0] not in names:                                         # a text in quotes, names in it are only words
            continue
        out += esc(text[end:m.start()]) + f'<tspan class="fn" data-k="{esc(names[m[0]])}">{esc(m[0])}</tspan>'
        end = m.end()
    return out + esc(text[end:])


def shape(b: Box, min_w=110) -> Block:
    """Draw one box in the shape of its kind."""
    n, tw = len(b.text), max(len(t) for t in b.text) * CH
    w, h, centre = max(min_w, tw + 24), n * LINE + 14, b.kind in ("if", "loop", "ref", "jump", "start")
    if b.kind == "if":
        half = n * LINE / 2
        hb = 2 * half + 8
        w, h = (tw + 8) / (1 - half / hb), 2 * hb
        path = f'M0 0L{w / 2:.1f} {hb}L0 {h}L{-w / 2:.1f} {hb}z'
    elif b.kind == "loop":
        w += 24
        path = f'M{-w / 2 + 16:.1f} 0H{w / 2 - 16:.1f}L{w / 2:.1f} {h / 2}L{w / 2 - 16:.1f} {h}H{-w / 2 + 16:.1f}L{-w / 2:.1f} {h / 2}z'
    elif b.kind == "file":
        w += 24
        path = f'M{-w / 2 + 14:.1f} 0H{w / 2:.1f}L{w / 2 - 14:.1f} {h}H{-w / 2:.1f}z'
    elif b.kind == "ref":
        h += 12
        path = f'M{-w / 2:.1f} 0H{w / 2:.1f}V{h - 14}L0 {h}L{-w / 2:.1f} {h - 14}z'
    else:
        rx = min(h / 2, 15) if b.kind in ("start", "end", "error", "jump") else 0
        path = None
    if path:
        body = f'<path class="sh" d="{path}"/>'
    else:
        body = f'<rect class="sh" x="{-w / 2:.1f}" y="0" width="{w:.1f}" height="{h}" rx="{rx}"/>'
    if b.kind == "call":
        w += 12
        body = f'<rect class="sh" x="{-w / 2:.1f}" y="0" width="{w:.1f}" height="{h}"/>' \
               f'<path class="ln" d="M{-w / 2 + 5:.1f} 0V{h}M{w / 2 - 5:.1f} 0V{h}"/>'
    top = h / 2 - n * LINE / 2 + 11 - (6 if b.kind == "ref" else 0)
    for i, t in enumerate(b.text):
        t, x = (t.strip(), 0) if centre else (t, -tw / 2)
        body += f'<text x="{x:.1f}" y="{top + i * LINE:.1f}"{" text-anchor=\"middle\"" if centre else ""}>{marked(t, b.names)}</text>'
    go = f' data-go="{esc(b.link)}"' if b.link else ""
    tip = f' data-k="{esc(b.tip)}"' if b.tip else ""
    out = f'<g class="k-{b.kind}" data-l="{" ".join(map(str, b.stmts))}"{go}{tip}>{body}</g>'
    return Block(w / 2, w / 2, h, out, b.kind not in ("end", "error", "jump"))


def stack(blocks) -> Block:
    """Put blocks under each other with an arrow between them."""
    y, svg, prev = 0, "", None
    for b in blocks:
        if prev is not None:
            if prev.open:
                svg += line(f"M0 {y}V{y + GAP - 2}")
            y += GAP
        svg += at(0, y, b.svg)
        y, prev = y + b.h, b
    return Block(max(b.l for b in blocks), max(b.r for b in blocks), y, svg, blocks[-1].open)


def place(e) -> Block:
    """Lay out one box, condition or loop."""
    return shape(e) if isinstance(e, Box) else loop(e) if isinstance(e, Loop) else branch(e)


def seq(elems) -> Block:
    """Lay out a list of steps."""
    return stack([place(e) for e in elems])


def branch(e: If) -> Block:
    """Lay out a condition."""
    d = shape(e.test)
    a, b, svg = d.l, d.h / 2, d.svg
    if e.no and not e.column and not (len(e.no) == 1 and isinstance(e.no[0], If)):        # if / else: yes left, no right
        lo, hi = seq(e.yes), seq(e.no)
        xl, xr, y0 = -max(lo.r + 12, a + 14), max(hi.l + 12, a + 14), 2 * b + 12
        svg += label(-a - 2, b - 5, "yes", "end") + label(a + 2, b - 5, "no")
        end = y0 + max(lo.h, hi.h) + 14
        for x, s in ((xl, lo), (xr, hi)):
            svg += line(f"M{-a if x < 0 else a} {b}H{x}V{y0 - 2}") + at(x, y0, s.svg)
            if s.open:
                svg += line(f"M{x} {y0 + s.h}V{end}H0", False)
        return Block(max(a, lo.l - xl), max(a, xr + hi.r), end, svg, lo.open or hi.open)
    right = seq(e.yes)                                                   # no else, or elif: yes right, no down
    xr, y0 = a + 22 + right.l, b + 20
    svg += label(a + 2, b - 5, "yes") + label(5, 2 * b + 12, "no") + line(f"M{a} {b}H{xr}V{y0 - 2}") + at(xr, y0, right.svg)
    if not e.no:
        end = max(2 * b + 16, y0 + right.h + 14 if right.open else y0 + right.h - 4)
        svg += line(f"M0 {2 * b}V{end}", False)
        if right.open:
            svg += line(f"M{xr} {y0 + right.h}V{end}H2")
        return Block(a, xr + right.r, end, svg)
    down = seq(e.no)
    y1 = max(2 * b + GAP, y0 + right.h + 16)
    svg += line(f"M0 {2 * b}V{y1 - 2}") + at(0, y1, down.svg)
    end, rail = y1 + down.h + 14, max(xr + right.r, down.r) + 12
    if right.open:
        svg += line(f"M{xr} {y0 + right.h}V{y0 + right.h + 8}H{rail}V{end}H2")
    if down.open:
        svg += line(f"M0 {y1 + down.h}V{end}", False)
    return Block(max(a, down.l), rail if right.open else max(xr + right.r, down.r), end, svg, right.open or down.open)


def loop(e: Loop) -> Block:
    """Lay out a loop: body below the head, line back up on the left, way out on the right."""
    d, body = shape(e.head), seq(e.body)
    a, b, y0 = d.l, d.h / 2, d.h + GAP
    left, right = -max(a, body.l) - 16, max(a, body.r) + 16
    svg = d.svg + line(f"M0 {d.h}V{y0 - 2}") + at(0, y0, body.svg) + label(5, d.h + 13, "each round")
    end = y0 + body.h + 26
    if body.open:
        svg += line(f"M0 {y0 + body.h}V{y0 + body.h + 12}H{left}V{b}H{-a - 2}", cls="ln back")
    if not e.endless:
        svg += line(f"M{a} {b}H{right}V{end}H0", False) + label(a + 3, b - 5, "done")
    elif e.leaves:
        svg += label(5, end, "after break")
    return Block(-left, right, end, svg, not e.endless or e.leaves)


def narrow(e):
    """Put the no branch of every condition inside e below it, which needs less width."""
    if isinstance(e, Loop):
        return replace(e, body=[narrow(x) for x in e.body])
    if isinstance(e, If):
        return replace(e, column=True, yes=[narrow(x) for x in e.yes], no=[narrow(x) for x in e.no])
    return e


class Sheets:
    """Cuts the steps of one function into sheets."""

    def __init__(self, title: str):
        """Start with no sheets."""
        self.title, self.pages, self.todo, self.n = title, [], [], 0

    def ref(self, text, key) -> Box:
        """Make a connector whose sheet number is filled in at the end."""
        return Box("ref", [f"{text} @{key}@"], [], f"@@{key}@@")

    def subs(self, e, single=False):
        """Yield every branch and loop body inside e with a function that swaps it for something else."""
        parts = ("body",) if isinstance(e, Loop) else ("yes", "no") if isinstance(e, If) else ()
        for p in parts:
            inner = getattr(e, p)
            if not inner:
                continue
            chain = p == "no" and len(inner) == 1 and isinstance(inner[0], If)
            if chain:                                                     # the rest of a long if / elif / else or switch
                yield inner, lambda new, p=p: replace(e, **{p: new})
            elif (single or len(inner) > 1 or not isinstance(inner[0], Box)) and getattr(inner[0], "kind", "") != "ref":
                yield inner, lambda new, p=p: replace(e, **{p: new})
            for i, x in enumerate(inner):
                for sub, swap in self.subs(x, single):
                    yield sub, lambda new, p=p, i=i, swap=swap, inner=inner: replace(
                        e, **{p: [*inner[:i], swap(new), *inner[i + 1:]]})

    def fit(self, e, h):
        """Move branches or bodies of e to their own sheets until e fits one sheet."""
        while True:
            b = place(e)
            wide = max(b.l, 90) + max(b.r, 90) > W                        # 90: half a connector above or below it
            if not wide and b.h <= h:
                return b
            if wide and narrow(e) != e:                          # first put the no branches below
                e = narrow(e)
                continue
            options = []
            for sub, swap in [*self.subs(e)] or self.subs(e, single=True):
                new = swap([Box("ref", ["continues on sheet 00"])])
                t, s = place(new), seq(sub)
                over = max(0, max(t.l, 90) + max(t.r, 90) - W) + max(0, t.h - h)
                options.append((over, s.h * (s.l + s.r), len(options), sub, swap))
            if not options:
                return b                                                 # reported by the check, never shrunk
            _, _, _, sub, swap = min(options, key=lambda o: o[:3])
            self.n += 1
            key = f"s{self.n}"
            e = swap([replace(self.ref("continues on sheet", key), stmts=[])])
            self.todo.append((key, sub, seq(sub).open))

    def chain(self, elems, key=None, back=False):
        """Fill sheets with steps from top to bottom."""
        room = H - 2 * (42 + GAP)
        cur = [shape(self.ref("from sheet", "b" + key))] if key else []
        used = sum(b.h + GAP for b in cur)

        def flush(more):
            """Finish the current sheet and keep it."""
            self.pages.append((key if not flush.done else None, stack(cur + more)))
            flush.done = True
        flush.done = False
        todo = list(elems)
        while todo:
            e = todo.pop(0)
            free = int((H - used - 42 - GAP - 14) // LINE)                # text lines that still fit on this sheet
            if isinstance(e, Box) and len(e.text) > max(free, 8) and free >= 8:
                todo.insert(0, replace(e, text=e.text[free:], stmts=[]))
                e = replace(e, text=e.text[:free], kind="step" if e.kind in ("end", "error") else e.kind)
            before = self.n, len(self.todo)
            b = self.fit(e, room)
            tail = 42 + GAP if todo or back else 0
            wide = lambda b: max(x.l for x in [*cur, b]) + max(x.r for x in [*cur, b]) > W
            if cur and wide(b) and narrow(e) != e:                        # fits alone, but not under the others
                self.n = before[0]                                       # forget the sheets of the first try
                del self.todo[before[1]:]
                b = self.fit(narrow(e), room)
            if cur and (used + b.h + tail > H or wide(b)):
                self.n += 1
                k = f"c{self.n}"
                go = cur[-1].open
                flush([shape(self.ref("continues on sheet", k))] if go else [])
                key, flush.done = k, False
                cur = [shape(self.ref("from sheet", "b" + k))] if go else []
                used = sum(x.h + GAP for x in cur)
            cur.append(b)
            used += b.h + GAP
        flush([shape(self.ref("back to sheet", "b" + self.origin))] if back else [])

    def run(self, elems) -> list[Block]:
        """Lay out everything and fill in the sheet numbers."""
        self.chain(elems)
        while self.todo:
            key, sub, back = self.todo.pop(0)
            self.origin = key
            self.chain(sub, key, back)
        num = {}
        for i, (key, b) in enumerate(self.pages, 1):
            if key:
                num[key] = i
        for i, (_, b) in enumerate(self.pages, 1):
            for key in [k for k in num if f"sheet @{k}@" in b.svg]:
                num.setdefault("b" + key, i)
        out = []
        for _, b in self.pages:
            for k, v in num.items():
                b.svg = b.svg.replace(f"@@{k}@@", f"sheet:{v}").replace(f"@{k}@", str(v))
            out.append(b)
        return out


def sheet(svg: str, title: str, i: int, n: int, w=PAGE_W, h=PAGE_H) -> str:
    """Wrap a drawing as one numbered page."""
    head = f'<text class="ttl" x="{MARGIN}" y="{MARGIN + 12}">{esc(title)}</text>' \
           f'<text class="ttl" x="{w - MARGIN}" y="{MARGIN + 12}" text-anchor="end">Sheet {i} of {n}</text>' \
           f'<path class="ln" d="M{MARGIN} {MARGIN + 20}H{w - MARGIN}"/>'
    return f'<svg class="sheet{" land" if w > PAGE_W else ""}" data-n="{i}" width="{w}" height="{h}" viewBox="0 0 {w} {h}">{head}{svg}</svg>'


def function_sheets(elems, title) -> list[str]:
    """Draw one function on as many sheets as it needs."""
    pages = Sheets(title).run(elems)
    return [sheet(at(MARGIN + (W - b.l - b.r) / 2 + b.l, MARGIN + HEAD, b.svg), title, i, len(pages))
            for i, b in enumerate(pages, 1)]
