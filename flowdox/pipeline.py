"""Pipeline level: which script leads to which, in the same style for every view.

Why:
    With the settings [dataflow] a view is the data flow, whole or only what leads to one end script (dataflow.py).
    Else it is made here from the imports: shared code on top, the end script at the bottom, at most some scripts per row,
    so boxes keep their size (list scheduling with a width limit, the idea of Coffman and Graham 1972,
    https://doi.org/10.1007/BF00288685). In a circle of imports, some lines have to go
    up again, few of them (greedy order of Eades, Lin and Smyth 1993, https://doi.org/10.1016/0020-0190(93)90079-O).
    A line that only repeats a longer way (A to C next to A to B to C) is left out of the drawing and named in the
    hover text of C as "Also uses" (transitive reduction).
    A C file and its header are one box, the usual unit of a C program (a component in J. Lakos, Large-Scale C++ Software
    Design, 1996). A large project starts with one box per folder, like the directory graphs of Doxygen
    (https://www.doxygen.nl/manual/diagrams.html).
"""
from math import ceil, sqrt
from pathlib import Path

from .dataflow import borrowed, name_boxes

# Which view a project starts with, see start_view(). The numbers are our choice, by eye, not from a source
MAX_FILES = 40                                             # up to this many boxes, every file is drawn. max_files in the settings changes it
MIN_PER_FOLDER = 2                                         # folders need more boxes than this on average, else they would not simplify anything
ROWS = 14                                                  # lines in a hover text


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
    """Give every script a row below the scripts it needs, at most width scripts per row.

    In a circle of imports one of them has to stand above what it needs: the one that more others use than it uses itself.
    """
    circles = {frozenset({n} | {g for g in below[n] if n in below[g]}) for n in needs}
    row, count = {}, {}
    for c in sorted(circles, key=lambda c: (len(below[min(c)] | c), sorted(c))):      # what a script needs has less below it, so it comes first
        left = set(c)
        while left:
            waits = {n: len(needs[n] & left) for n in left}
            n = min(left, key=lambda n: (waits[n] > 0, waits[n] - sum(n in needs[m] for m in left), n))
            left.remove(n)
            r = max((row[g] + 1 for g in needs[n] if g in row), default=1)
            while count.get(r, 0) >= width:
                r += 1
            row[n], count[r] = r, count.get(r, 0) + 1
    return row


def pairs(p, files) -> dict:
    """Map every box to its files: a C file takes its header along, every other file stands alone."""
    out = {}
    for f in sorted(files):
        out.setdefault(p.partner(f) or f, []).append(f)
    return {k: sorted({*fs, *([k] if k in p.reader else [])}, key=lambda f: (f != k, f)) for k, fs in out.items()}


def folder(f) -> str:
    """Give the folder of a file."""
    return f.rpartition("/")[0] or "."


def by_folder(boxes) -> dict:
    """Put the boxes of one folder into one."""
    out = {}
    for k, fs in boxes.items():
        out.setdefault("dir:" + folder(k), []).extend(fs)
    return out


def start_view(p, boxes) -> str:
    """Choose the full view of a project: "dataflow", "files" or "folders".

    1. dataflow: the settings have a part [dataflow], for any number of files. It is never guessed, because the code does not
       say in which order the steps come.
    2. files: at most max_files boxes (a C file and its header are one box), or folders would not make it simpler.
    3. folders: more than max_files boxes, in at least 2 folders with more than MIN_PER_FOLDER boxes each on average.
    """
    if p.dataflow:
        return "dataflow"
    n = len({folder(k) for k in boxes})
    return "folders" if len(boxes) > p.max_files and n > 1 and len(boxes) > MIN_PER_FOLDER * n else "files"


def inside(p, boxes, name) -> dict:
    """Show one folder: its files, above them the folders it uses, below them the folders that use it."""
    own = {k: fs for k, fs in boxes.items() if folder(k) == name}
    mine = {f for fs in own.values() for f in fs}
    takes = {g for f in mine for g in p.taken(f)} - mine
    above, below = {}, {}
    for k, fs in boxes.items():
        if k not in own:
            if takes & set(fs):
                above.setdefault("from:" + folder(k), []).extend(fs)
            if any(g in mine for f in fs for g in p.taken(f)):
                below.setdefault("to:" + folder(k), []).extend(fs)
    return above | own | below


class Imports:
    """Boxes of files and what they take from each other, in the form that dataflow_sheet() draws."""

    sources, rows, texts, short, files, helpers, topics = {}, [""], {}, {}, {}, [], [""]

    def __init__(self, p, boxes, key, folders=()):
        """Take the project, the boxes with their files, a key that keeps the hover texts of two views apart, and the folders that have a view."""
        self.p, self.boxes, self.key, self.folders, self.hover = p, boxes, key, folders, {}
        takes = {k: {g for f in fs for g in p.taken(f)} for k, fs in boxes.items()}
        side = lambda k: k.partition(":")[0] if ":" in k else ""       # folders around a folder have no lines among themselves
        joined = lambda a, b: a != b and side(a) != "to" and side(b) != "from" and (side(a), side(b)) != ("from", "to")
        needs = {b: {a for a in boxes if joined(a, b) and takes[b] & set(boxes[a])} for b in sorted(boxes)}
        below = {n: self.under(needs, n) for n in needs}
        draw = reduced(needs, below)
        self.also = {n: needs[n] - draw[n] for n in needs}
        self.level = rows(needs, below, max(6, ceil(sqrt(len(needs)) * 1.3)))
        self.row, self.group = dict.fromkeys(needs, 0), dict.fromkeys(needs, "")
        self.arrows = [(g, n) for n in needs for g in sorted(draw[n])]

    @staticmethod
    def under(needs, n) -> set:
        """Collect what a box needs, directly or through others. The box itself is in it when it is part of a circle."""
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
        """List what a piece of a line carries: functions and constants, or the files when one end is a folder."""
        takes = {}
        for b in targets:
            for f in self.boxes[b]:
                for g, names in self.p.taken(f).items():
                    if g in self.boxes[a]:
                        takes.setdefault(g, set()).update(names)
        if any(":" in k for k in (a, *targets)):
            rows = [[Path(g).name, self.p.line(g)[0]] for g in sorted(takes)]
            return [("Files", rows[:ROWS] + ([["", f"and {len(rows) - ROWS} more"]] if len(rows) > ROWS else []))]
        parts = {}
        for g in sorted(takes):
            for title, rows in borrowed(self.p, g, takes[g]):
                parts.setdefault(title, []).extend(rows)
        return list(parts.items()) or [("File", [["", "the file itself, no single name of it"]])]

    def link(self, k) -> str:
        """Give the address a box opens: its folder, or the first of its files that has a page."""
        name = k.partition(":")[2]
        if name:
            return f"#dir:{name}" if name in self.folders else ""
        return next((x for f in self.boxes[k] if (x := self.p.link(f))), "")

    def inner(self, name) -> str:
        """Leave out the start of a folder name that all of them share, when only one folder is drawn."""
        top = self.p.folders[0].strip("/") if len(self.p.folders) == 1 else ""
        return name.removeprefix(top + "/") if top and name != top else top.rpartition("/")[2] or name

    def text(self) -> dict:
        """Give the lines of text of every box."""
        out = name_boxes([k for k in self.row if ":" not in k])
        for k, fs in self.boxes.items():
            if ":" in k:
                *up, last = self.inner(k.partition(":")[2]).split("/")
                over = "/".join(up)
                while len(over) > 18 and len(up) > 1:                  # leave out whole folders from the left
                    over, up = chr(8230) + "/" + "/".join(up[1:]), up[1:]
                n = len(pairs(self.p, fs))
                out[k] = [x if len(x) < 21 else x[:19] + chr(8230) for x in (over and over + "/", last + "/") if x] + [f"({n} file{'s' * (n > 1)})"]
            elif len(fs) > 1:
                out[k] = [out[k][0], *out[k][1:-1], out[k][-1] + " + .h"] if len(out[k]) > 1 and not out[k][-1].startswith("(") else [out[k][0] + " + .h", *out[k][1:]]
        return out

    def tip(self, k) -> list:
        """Give the hover text of a box when it is more than the one of its file."""
        fs, parts = self.boxes[k], []
        if ":" in k:
            names = sorted(pairs(self.p, fs))
            rows = [[Path(f).name, self.p.line(f)[0]] for f in names]
            return [k.partition(":")[2] + "/", "", "", self.link(k), [("Files", rows[:ROWS] + ([["", f"and {len(rows) - ROWS} more"]] if len(rows) > ROWS else []))]]
        if len(fs) > 1:
            parts.append(("In the same box", [[Path(f).name, self.p.line(f)[0]] for f in fs[1:]]))
        if self.also[k]:
            parts.append(("Also uses", [[", ".join(sorted(Path(g.partition(":")[2] or g).name for g in self.also[k])), ""]]))
        if not parts:
            return []
        name, text, state, _ = self.p.tip(k)
        return [name, text, state if not self.link(k) else state.partition(",")[0], self.link(k), parts]
