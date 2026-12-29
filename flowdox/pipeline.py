"""Pipeline level: which script leads to which, in the same style for every view.

Why:
    With the settings [dataflow] a view is the data flow, whole or only what leads to one end script (dataflow.py).
    Else it is made here from the imports: shared code on top, the end script at the bottom, at most some scripts per row,
    so boxes keep their size (list scheduling with a width limit, the idea of Coffman and Graham 1972,
    https://doi.org/10.1007/BF00288685). Scripts that import each other stand side by side.
    A line that only repeats a longer way (A to C next to A to B to C) is left out of the drawing and named in the
    hover text of C as "Also uses" (transitive reduction).
"""
from math import ceil, sqrt
from pathlib import Path

from .dataflow import borrowed


def chain(repo, rel) -> set:
    """Collect a script and everything it needs, directly or through others."""
    seen, todo = {rel}, [rel]
    while todo:
        for g in repo.taken(todo.pop()):
            if g not in seen:
                seen.add(g)
                todo.append(g)
    return seen


def reduced(needs, below) -> dict:
    """Map each script to the direct imports that get a line: those that no other import of it already leads to."""
    longer = lambda n, g, o: o != g and g in below[o] and n not in below[o] and o not in below[g]
    return {n: {g for g in gs if not any(longer(n, g, o) for o in gs)} for n, gs in needs.items()}


def rows(needs, below, width) -> dict:
    """Give every script a row below all scripts it needs, at most width scripts per row. A circle of imports shares one row."""
    circles = {frozenset({n} | {g for g in below[n] if n in below[g]}) for n in needs}
    row, count = {}, {}
    for c in sorted(circles, key=lambda c: (len(below[min(c)] | c), sorted(c))):      # what a script needs has less below it, so it comes first
        r = max((row[g] + 1 for n in c for g in needs[n] - c), default=1)
        while count.get(r, 0) and count[r] + len(c) > width:
            r += 1
        row |= dict.fromkeys(c, r)
        count[r] = count.get(r, 0) + len(c)
    return row


class Imports:
    """Scripts and their imports, in the form that dataflow_sheet() draws."""

    source, rows, texts, short, files, helpers, topics = "", [""], {}, {}, {}, [], [""]

    def __init__(self, p, nodes, key):
        """Take the project, the scripts to draw, and a key that keeps the hover texts of two views apart."""
        self.p, self.key, self.hover = p, key, {}
        needs = {n: {g for g in p.taken(n) if g in nodes and g != n} for n in sorted(nodes)}
        below = {n: self.under(needs, n) for n in needs}
        draw = reduced(needs, below)
        self.also = {n: needs[n] - draw[n] for n in needs}
        self.level = rows(needs, below, max(6, ceil(sqrt(len(needs)) * 1.3)))
        self.row, self.group = dict.fromkeys(needs, 0), dict.fromkeys(needs, "")
        self.arrows = [(g, n) for n in needs for g in sorted(draw[n])]

    @staticmethod
    def under(needs, n) -> set:
        """Collect what a script needs, directly or through others. The script itself is in it when it is part of a circle."""
        seen, todo = set(), [n]
        while todo:
            new = needs[todo.pop()] - seen
            seen |= new
            todo += new
        return seen

    def saved(self, _a) -> dict:
        """Imports save nothing."""
        return {}

    def carries(self, a, targets) -> list:
        """List what the scripts behind a piece of a line import from the one at its start."""
        return borrowed(self.p, a, {n for b in targets for n in self.p.taken(b).get(a, ())}) or [("File", [["", "the file itself, no single name of it"]])]

    def more(self, f) -> list:
        """Name the imports of a script that have no line."""
        return [("Also uses", [[", ".join(sorted(Path(g).name for g in self.also[f])), ""]])] if self.also[f] else []
