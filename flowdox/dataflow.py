"""Data flow level: one row per step, one column per topic, and an arrow from each script to the ones that read its results.

Why:
    Imports say which script borrows a function, not where the data goes: two scripts are often connected only by a file
    that one saves and the other reads. The arrows therefore come from the part "Reads:" of the docstrings.
    The labels of the rows are the docstrings of the folders (their __init__.py, PEP 257: https://peps.python.org/pep-0257/).
    The lines are placed one after the other on a grid, each on the cheapest free way (C. Y. Lee 1961, An algorithm for
    path connections and its applications, https://doi.org/10.1109/TEC.1961.5219222), searched towards its end first (A*,
    Hart, Nilsson and Raphael 1968, https://doi.org/10.1109/TSSC.1968.300136). Two lines may cross but never share
    a stretch, so a dot, as in a circuit diagram, always means that one line splits.

Limits: an arrow is only as right as the docstring it comes from. arrows_in_code() compares it with the code.
"""
import ast
import copy
import heapq
import re
from fnmatch import fnmatch
from math import ceil
from pathlib import Path
from textwrap import wrap

from .layout import esc

G = 12                                                     # px per step of the grid
EMPTY = ["", "", "", ""]                                   # a hover text without title, sentence, state and link
SOURCE = "source:"                                         # start of the key of a box with raw data, before its name
READS = re.compile(r"^([ \t]*)Reads(?: \([^)\n]*\))?:")
SCRIPT = re.compile(r"[\w./-]*\w\.(?:py|c|h)\b")
NAMED = re.compile(r"(?P<by>written\s+by\s+)?(?P<script>[\w./-]*\w\.(?:py|c|h)\b)|(?P<file>[\w<>*./-]*[\w>*]\.[A-Za-z]\w{1,4}\b)")
OPENS = re.compile(r"(^|\.)(open|fopen|load|loadtxt|genfromtxt|loadmat|memmap|imread|reader|DictReader|read_\w+)$")


ROW = re.compile(r"^[ \t]*(?:[A-Z]\w*(?: \([^)\n]*\))?:[ \t]+)?(\S+(?: \S+)*\.[A-Za-z]\w{1,4})[ \t]{2,}(?!written\s+by)(\S.*?)[ \t]*$", re.M)


ITEM = re.compile(r"([A-Z][\w -]*):[ \t]+(\S.*)")            # "Events: door opens, light on" below the line of a file


def described(text) -> list:
    """List the lines "file  what it is" of a text as (file, one-liner), with the lists "Name: a, b" indented below it as a third part."""
    out, lines = [], text.split("\n")
    indent = lambda s: len(s) - len(s.lstrip())
    for i, s in enumerate(lines):
        if not (m := ROW.match(s)):
            continue
        items = []
        for below in lines[i + 1:]:
            if not below.strip() or indent(below) <= indent(s) or ROW.match(below):
                break
            if k := ITEM.fullmatch(below.strip()):
                items.append([k[1], k[2]])
            elif items:                                                # the list goes on in the next line
                items[-1][1] += " " + below.strip()
        out.append((m[1], m[2], items) if items else (m[1], m[2]))
    return out


def files(rows) -> list:
    """Shorten the names of files to what tells them apart, without repeats."""
    rows = [r for i, r in enumerate(rows) if r not in rows[:i]]
    last = [r[0].rpartition("/")[2] for r in rows]
    return [[k if last.count(k) == 1 else "/".join(n.split("/")[-2:]), *t] for k, (n, *t) in zip(last, rows)]


def plain(doc: str) -> str:
    """Take the signs of a C comment off and keep the spaces after them."""
    return re.sub(r"(?m)^[ \t]*(?:/\*+|\*+(?!/))|[ \t]*\*+/[ \t]*$", "", doc) if doc.lstrip().startswith("/*") else doc


def reads(doc: str) -> str:
    """Give the parts of a docstring that say what the script reads: "Reads:" and the lines indented below it."""
    out, depth = [], None
    for text in plain(doc).split("\n"):
        m = READS.match(text)
        if m:
            depth = len(m[1])
        elif depth is not None and text.strip() and len(text) - len(text.lstrip()) <= depth:
            depth = None
        if depth is not None:
            out.append(text)
    return "\n".join(out)


def says(text, name) -> bool:
    """Say whether a text has the name of a box with raw data in it, as whole words. A part in brackets at the end may be missing."""
    words = re.sub(r" \([^()]*\)$", "", name).lower().split()
    return bool(re.search(r"(?<!\w)" + r"\s+".join(map(re.escape, words)) + r"(?!\w)", text.lower()))


def borrowed(p, a, names) -> list:
    """List names of a script as functions, each with its one-liner, and constants."""
    own = p.functions(a)
    parts = [("Functions", [[q + "()", p.line(a, q)[0]] for q in sorted(names) if q in own]),
             ("Constants", [[", ".join(sorted(names - set(own))), ""]] if names - set(own) else [])]
    return [(t, rows) for t, rows in parts if rows]


class DataFlow:
    """The scripts of a project in rows and columns, with the arrows between them."""

    def __init__(self, p, c: dict):
        """Take the project and the part [dataflow] of its settings."""
        self.p, self.rows = p, [r.strip("/") for r in c.get("rows", ())]
        if not self.rows:
            raise SystemExit("the settings [dataflow] need rows, for example rows = [\"read\", \"draw\"]")
        self.texts, self.opens = c.get("texts", {}), set(c.get("opens", ()))
        names = c.get("source") or []
        self.sources = {SOURCE + n: n for n in ([names] if isinstance(names, str) else names)}      # key of a box -> its name
        self.group = {f: r.get("column") or r["group"] for f, r in p.review.items()}
        self.short = {r["group"]: r["group"].removeprefix(re.match("[A-Z]*", r["id"])[0] + " ") for r in p.review.values()}      # without the letter of the ID
        self.row = {f: k for f, r in p.review.items() if not r.get("helper") and (k := self.row_of(f)) is not None}
        self.helpers = [f for f in p.review if f not in self.row]
        self.topics = list(dict.fromkeys(self.group[f] for f in p.review if f in self.row))
        order = list(self.texts)                                       # columns stand in the order of their texts
        self.topics.sort(key=lambda t: order.index(t) if t in order else len(order))
        self.arrows, self.problems, self.hover = [], [], {}
        self.files = {}                                                # (writer, reader) -> the files between them
        for f in self.row:
            self.read(f)
        self.level = self.levels()
        self.key = ""                                                  # keeps the hover texts of two views apart

    def ends(self) -> list:
        """List the scripts whose results no other script reads."""
        return [f for f in self.row if f not in {a for a, _ in self.arrows}]

    def part(self, end, key, chain):
        """Give the same data flow with only what leads to one script. chain(script) collects what a script imports."""
        seen, todo = {end}, [end]
        while todo:
            f = todo.pop()
            new = {a for a, b in self.arrows if b == f} - seen
            seen |= new
            todo += new
        d = copy.copy(self)
        d.key, d.row = key, {f: k for f, k in self.row.items() if f in seen}
        d.level = {f: n for f, n in self.level.items() if f in seen}
        d.arrows = [(a, b) for a, b in self.arrows if b in seen]
        d.sources = {k: n for k, n in self.sources.items() if k in seen}
        d.topics = [t for t in self.topics if any(self.group[f] == t for f in d.row)]
        used = set().union(*(chain(f) for f in d.row))
        d.helpers = [f for f in self.helpers if f in used]
        return d

    def tip(self, f) -> list:
        """Give a script the hover text of its file and the list of what it saves."""
        doc = plain(self.p.reader[f].full_doc(f))
        out = [r for r in described(doc) if r not in described(reads(doc))] if f in self.row else []
        return [*self.p.tip(f), [("Saves", files(out))]] if out else []

    def link(self, f) -> str:
        """Give the address a box opens."""
        return self.p.link(f)

    def text(self) -> dict:
        """Give the lines of text of every box."""
        return name_boxes([*self.row, *self.helpers])

    def lends(self) -> list:
        """List what scripts take from the code of another step without an arrow, as (place, text)."""
        return [(f"{b}:1", f"{', '.join(sorted(n))} from {a}") for b in self.row for a, n in self.p.taken(b).items() if a in self.row and (a, b) not in self.arrows]

    def row_of(self, rel):
        """Find the row of a script: the one its folder ends with, the longest name first."""
        folder = "/" + rel.rpartition("/")[0]
        return next((self.rows.index(r) for r in sorted(self.rows, key=len, reverse=True) if folder.endswith("/" + r)), None)

    def find(self, name, rel):
        """Find the file a docstring names, the one closest to the script that names it."""
        hits = [f for f in self.p.reader if ("/" + f).endswith("/" + name.removeprefix("./"))]
        near = lambda f: next((i for i, (a, b) in enumerate(zip(f, rel)) if a != b), len(f))
        return max(sorted(hits), key=near, default=None)

    def read(self, rel):
        """Collect the arrows that end at one script."""
        text, found = reads(self.p.reader[rel].full_doc(rel)), []
        found += [k for k, n in self.sources.items() if says(text, n)]
        for name in dict.fromkeys(SCRIPT.findall(text)):
            f = self.find(name, rel)
            if f is None:
                self.problems.append((f"{rel}:1", f"reads from {name}, which is not in the project"))
            elif f in self.row and f != rel and f not in found:
                if self.row[f] > self.row[rel]:
                    self.problems.append((f"{rel}:1", f"reads from {name}, which is in a later row, this arrow is not drawn"))
                else:
                    found.append(f)
        names = []                                                     # the files named before "written by" belong to that script
        for m in NAMED.finditer(ROW.sub("", text)):
            if m["file"]:
                names.append(m["file"])
                continue
            if m["by"] and names and (f := self.find(m["script"], rel)) in found:
                self.files.setdefault((f, rel), []).extend(n for n in names if n not in self.files.get((f, rel), ()))
            names = []
        if not found:
            self.problems.append((f"{rel}:1", "does not say where its data comes from"))
        self.arrows += [(f, rel) for f in found]

    def levels(self) -> dict:
        """Give every script its height: inside a row, a script stands below the ones of its row and column that it reads from."""
        depth = dict.fromkeys(self.row, 0)
        same = [(a, b) for a, b in self.arrows if a not in self.sources and self.row[a] == self.row[b]]

        def after(f):
            """Collect the scripts of the same row that get their data from f, directly or through others."""
            seen, todo = set(), [f]
            while todo:
                new = {b for a, b in same if a == todo[-1]} - seen
                todo.pop()
                seen |= new
                todo += new
            return seen
        circle = [(a, b) for a, b in same if a in after(b)]
        self.problems += [(f"{b}:1", f"{a} and this script read from each other, not drawn") for a, b in circle]
        self.arrows = [x for x in self.arrows if x not in circle]
        same = [x for x in same if x not in circle]
        for _ in depth:
            for a, b in same:
                depth[b] = max(depth[b], depth[a] + (self.group[a] == self.group[b]))
        out, start = {}, 1
        for k in range(len(self.rows)):
            mine = [f for f in self.row if self.row[f] == k]
            out |= {f: start + depth[f] for f in mine}
            start += max((depth[f] for f in mine), default=0) + 1
        return out

    def saved(self, a) -> dict:
        """Map the files a script saves for others, by their longest names, to the scripts that read them."""
        out = {}
        ends = lambda x, y: ("/" + x).endswith("/" + y)                  # one may be written with more folders than the other
        for (w, b), names in self.files.items():
            for n in names if w == a and (w, b) in self.arrows else ():
                old = next((o for o in out if ends(o, n) or ends(n, o)), None)
                if old is None:
                    out[n] = [b]
                else:                                                  # keep the place in the list, take the longer name
                    out = {max(o, n, key=len) if o == old else o: [*bs, b] if o == old else bs for o, bs in out.items()}
        return out

    def about(self, a, name) -> list:
        """Give the one-liner of a saved file and its lists, from the line of the docstring of its script that starts with the name of the file."""
        return next((t for n, *t in described(plain(self.p.reader[a].full_doc(a))) if ("/" + n).endswith("/" + name) or ("/" + name).endswith("/" + n)), [""])

    def carries(self, a, targets) -> list:
        """List what a piece of a line carries to the scripts behind it: data, functions and constants, as (title, [name, one-liner])."""
        p = self.p
        if a in self.sources:
            data = [r for b in targets for r in described(reads(p.reader[b].full_doc(b)))]
            data = [r for r in data if says(str(r), self.sources[a])] or data      # with several boxes, only the files that name this one
        else:
            data = [(n, *self.about(a, n)) for n, bs in self.saved(a).items() if set(bs) & set(targets)]
        names = {n for b in targets for n in p.taken(b).get(a, ())}
        seen, todo = set(), [(f, q) for b in targets for f, qs in p.taken(b).items() if a not in self.sources and f != a for q in qs if q in p.functions(f)]
        while todo:                                                    # follow the calls of borrowed functions until they reach a
            f, q = todo.pop()
            if (f, q) in seen:
                continue
            seen.add((f, q))
            for g, k in p.reader[f].kids(f).get(q, ()):
                if g == a:
                    names.add(k)
                else:
                    todo.append((g, k))
        return ([("Data", files(data))] if data else []) + ([] if a in self.sources else borrowed(p, a, names))

    def label(self, k) -> tuple[str, str]:
        """Give the description of a row and its state: the text in the settings, else the docstring of its folder."""
        name = self.rows[k]
        if self.texts.get(name):
            return self.topic(name)
        for f, r in self.p.reader.items():
            if f.startswith(self.p.folders) and ("/" + f).endswith(f"/{name}/__init__.py") and r.doc(f)[0]:
                return r.doc(f)[0], "written"
        return self.topic(name)

    def topic(self, name) -> tuple[str, str]:
        """Give the text of a label from the settings and its state."""
        return (self.texts[name], "written") if self.texts.get(name) else ("", "missing")

    def tips(self) -> dict:
        """Give the hover texts of the labels: name, description, where it comes from."""
        out = {f"row:{r}": [r, *self.label(k)] for k, r in enumerate(self.rows)} | {f"column:{t}": [self.short.get(t, t), *self.topic(t)] for t in self.topics}
        out |= {k: [n, *self.topic(n)] for k, n in self.sources.items()}
        out["files"] = ["files", "What everything starts from.", "written"]
        out |= {f"shared:{t}": [self.short.get(t, t), *self.topic(t)] for t in dict.fromkeys(self.group[f] for f in self.helpers)}
        out["shared"] = ["shared code", "Helpers and tools that many scripts use. They are drawn without arrows.", "written"]
        return self.hover | {"label:" + k: [name, text or "no description", state, ""] for k, (name, text, state) in out.items()}

    def missing(self) -> list:
        """List the labels without a description, with the place where it belongs."""
        out = [(f"{r}/__init__.py:1", f"row {r}") for k, r in enumerate(self.rows) if self.label(k)[1] == "missing"]
        out += [("settings:1", f"column {t}, under [dataflow.texts]") for t in self.topics if self.topic(t)[1] == "missing"]
        out += [(f"{f}:1", f"saved file {n}") for f in self.row for n in self.saved(f) if not self.about(f, n)[0]]
        out += [(f"{b}:1", f"the files it opens from {self.sources[a]}") for a, b in self.arrows if a in self.sources and not self.carries(a, [b])]
        return out + [("settings:1", f"box {n}, under [dataflow.texts]") for n in self.sources.values() if self.topic(n)[1] == "missing"]


# --- compare the arrows with the code

def file_names(p, rel) -> set:
    """Collect the file names written in the code of a script, with * for the parts made while it runs."""
    out, tree = set(), getattr(p.reader[rel], "tree", {}).get(rel)
    if isinstance(tree, ast.Module):
        inner = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
        docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
        for n in ast.walk(tree):
            if isinstance(n, ast.JoinedStr):
                out.add("".join(v.value if isinstance(v, ast.Constant) else "*" for v in n.values))
            elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in inner | docs:
                out.add(n.value)
    else:
        text = (p.root / rel).read_text(encoding="utf-8", errors="replace")
        out = {re.sub(r"%\w+", "*", t) for t in re.findall(r'"([^"\n]*)"', text)}
    names = {t.replace("\\", "/").rpartition("/")[2] for t in out if "\n" not in t}
    return {t for t in names if re.fullmatch(r"[\w* -]*[A-Za-z0-9][\w* -]*\.[A-Za-z]\w{0,4}", t)}


def opens_to_read(p, rel, more=()) -> bool:
    """Say whether a script calls a library function that opens a file, other than open() for writing."""
    for f, q, it in p.every():
        if f != rel:
            continue
        hits = {t for t, full in p.reader[rel].library(rel, q).items() if OPENS.search(full) or full in more}
        if not isinstance(it.node, ast.AST):
            if hits:
                return True
            continue
        for n in ast.walk(it.node):
            if isinstance(n, ast.Call) and ast.unparse(n.func) in hits:
                mode = [*n.args[1:2], *(k.value for k in n.keywords if k.arg == "mode")]
                if not (mode and isinstance(mode[0], ast.Constant) and re.match("[wax]", str(mode[0].value))):
                    return True
    return False


def arrows_in_code(p, part):
    """Look for every arrow in the code: a file name both scripts use, or a function one takes from the other.

    Both also count when they go through one other script, for example a function there that reads the file.

    An arrow without such a trace, and a trace without an arrow, are listed for a look by eye.
    """
    d = p.dataflow
    names = {f: file_names(p, f) for f in d.row}
    same = lambda xs, ys: sorted(x for x in xs for y in ys if fnmatch(x.replace("*", "x"), y) or fnmatch(y.replace("*", "x"), x))
    shared = lambda a, b: same(names[a], names[b])
    lends = lambda f, a: set(p.taken(f).get(a, ())) & set(p.functions(a))

    def trace(a, b):
        """Say whether the code of b shows that it gets something from a, directly or through one other script."""
        through = [f for f in p.taken(b) if f != a and lends(b, f)]
        return shared(a, b) or lends(b, a) or any(lends(f, a) or same(names[a], file_names(p, f)) for f in through)
    opens = {f: opens_to_read(p, f, d.opens) for f in d.row}
    for a, b in d.arrows:
        if opens[b] if a in d.sources else trace(a, b):
            part.same += 1
        elif a in d.sources:
            part.look.append((f"{b}:1", f"reads {d.sources[a]}: no line that opens a file was found in the code"))
        else:
            part.look.append((f"{b}:1", f"reads from {a}: no common file name and no common function was found in the code"))
    for a in d.row:
        for n in d.saved(a):
            plain = re.sub(r"<[^>]*>", "*", n.rpartition("/")[2])
            if re.search(r"\w", plain.rpartition(".")[0]) and not same([plain], names[a]):
                part.look.append((f"{a}:1", f"should save {n}, but this name was not found in its code"))
    for b in d.row:
        for a in d.row:
            if a != b and d.group[a] == d.group[b] and d.row[a] < d.row[b] and (a, b) not in d.arrows and shared(a, b):
                part.look.append((f"{b}:1", f"uses the same file name as {a} ({', '.join(shared(a, b))}), but its docstring does not say that it reads from there"))
        if opens[b] and d.row[b] and not any(a in d.sources or shared(a, b) for a, x in d.arrows if x == b):
            part.look.append((f"{b}:1", "opens a file, but no file name in the code fits what its docstring says it reads"))
    return part


# --- place the boxes and the lines

def slots(d) -> tuple[dict, dict]:
    """Give every script a place inside its column, near the scripts it is connected to. Gives the width of the columns too."""
    out, width = {}, {}
    near = {f: [a if b == f else b for a, b in d.arrows if f in (a, b)] for f in d.row}
    for t in d.topics:
        lines = {}
        for f in d.row:
            if d.group[f] == t:
                lines.setdefault(d.level[f], []).append(f)
        widest = max(lines, key=lambda k: (len(lines[k]), k))
        width[t] = n = len(lines[widest])
        out |= {f: i for i, f in enumerate(lines[widest])}
        for k in sorted(lines.keys() - {widest}, key=lambda k: (abs(k - widest), -k)):
            want = {f: sum(v) / len(v) if (v := [out[g] for g in near[f] if g in out and d.group[g] == t]) else (n - 1) / 2 for f in lines[k]}
            free = set(range(n))
            for f in sorted(lines[k], key=lambda f: want[f]):
                out[f] = min(free, key=lambda s: (abs(s - want[f]), s))
                free.remove(out[f])
    return out, width


class Wires:
    """Places the lines on the grid. A line belongs to a net: all arrows of the same script and colour."""

    def __init__(self, boxes: dict, lanes: set):
        """Take the boxes as (left, top, right, bottom) and the heights where a line may run sideways."""
        self.boxes, self.lanes = boxes, lanes
        self.sides = min(b[0] for b in boxes.values()) - 2, max(b[2] for b in boxes.values()) + 2      # no line runs further out
        self.wall = {(x, y) for a, b, c, e in boxes.values() for x in range(a, c + 1) for y in range(b, e + 1)}
        self.used = {}                                     # point -> (net, "H", "V" or "X" when nothing may cross there)
        self.links = {}                                    # net -> set of (point, next point)
        self.paths, self.wide = [], ""                      # wide: the key of the only box with raw data

    def add(self, net, a, b, start, up) -> bool:
        """Find the cheapest way for one arrow and keep it. Say whether there was one.

        The line leaves the box named start: the script itself, or the files it saves. up: the script at the
        end is not lower, so the line goes down, sideways and up into the box from below.
        """
        (l, _, r, bottom), (tl, top, tr, low) = self.boxes[start], self.boxes[b]
        mid, goal, heap, cost, back = (l + r) / 2, (tl + tr) / 2, [], {}, {}
        end = low if up else top
        lane = min((y for y in self.lanes if y > bottom), default=bottom)
        deep = next(y for y in range(lane + 1, 10 ** 6) if y not in self.lanes) if up else top
        high = min(bottom, end)                            # no line goes further up
        moves = (("D", 0, 1), ("L", -1, 0), ("R", 1, 0), *([("U", 0, -1)] if up else []))
        wide = self.wide == a                              # one box over the whole width: every arrow starts above its end

        def push(c, state, old):
            """Keep a state when it is cheaper than before."""
            if c < cost.get(state, 1e9):
                cost[state], back[state] = c, old
                heapq.heappush(heap, (c + abs(end - state[1]) + max(0, tl + 1 - state[0], state[0] - tr + 1), c, state))
        tree = {q for link in self.links.get(net, ()) for q in link}
        for x, y in tree:
            if self.used[x, y] != (net, "X") and (end + 1 if up else bottom) < y < (deep if up else top - 1):
                push(1, (x, y, "*"), None)
        if not tree or wide:
            for x in range(l + 1, r):
                if (x, bottom) not in self.used:
                    push(0 if wide else abs(x - mid) * .4, (x, bottom, "D"), None)
        while heap:
            _, c, state = heapq.heappop(heap)
            x, y, way = state
            if c > cost[state]:
                continue
            if y == end and tl < x < tr and (way == "U" or not up):
                return self.keep(net, a, b, state, back)
            other = self.used.get((x, y))
            crossing = other and other[0] != net
            for new, dx, dy in moves:
                if {way, new} in ({"L", "R"}, {"U", "D"}) or crossing and new != way:
                    continue
                q = (x + dx, y + dy)
                if dx and (y not in self.lanes or up and y == end + 1) or not high <= q[1] <= deep or not self.sides[0] <= q[0] <= self.sides[1] or q in tree or q in self.wall and not (q[1] == end and tl < q[0] < tr):
                    continue
                there = self.used.get(q)
                if there and (there[1] != ("H" if new in "DU" else "V") or q[1] == end):
                    continue
                push(c + 1 + 3 * (way not in ("*", new)) + 4 * bool(there) + (abs(q[0] - goal) * .4 if q[1] == end else 0), (*q, new), state)
        return False

    def keep(self, net, a, b, state, back) -> bool:
        """Remember the way that was found."""
        way = []
        while state:
            way.append(state)
            state = back[state]
        way.reverse()
        pts = [(x, y) for x, y, _ in way]
        for i, q in enumerate(pts):
            come, go = way[i][2], way[min(i + 1, len(way) - 1)][2]
            free = q not in self.used and come == go and 0 < i < len(way) - 1
            self.used[q] = (net, ("V" if come in "DU" else "H") if free else "X")
        self.links.setdefault(net, set()).update(zip(pts, pts[1:]))
        self.paths.append((net, a, b, pts))
        return True

    def pieces(self) -> list:
        """Cut the lines where they split. Gives (net, script, the scripts behind this piece, points)."""
        back = {(net, q): p for net, links in self.links.items() for p, q in links}
        routes, behind, out = [], {}, {}
        for net, a, b, pts in self.paths:
            q, route = pts[-1], []
            while (net, q) in back:
                route.append((back[net, q], q))
                q = back[net, q]
            routes.append((net, a, route[::-1]))
            for link in route:
                behind.setdefault((net, link), set()).add(b)
        for net, a, route in routes:
            for link in route:
                key = (net, a, tuple(sorted(behind[net, link])))
                pts = out.setdefault(key, [link[0]])
                if link[1] not in pts:
                    pts.append(link[1])
        return [(*key, pts) for key, pts in out.items()]

    def dots(self) -> list:
        """List the points where a line splits: three or more pieces of the same net meet."""
        out = []
        for net, links in self.links.items():
            ends = [q for link in links for q in link]
            out += [(net, q) for q in sorted(set(ends)) if ends.count(q) > 2]
        return out


def corners(pts) -> list:
    """Leave out the points of a line where it does not turn."""
    return [q for i, q in enumerate(pts) if i in (0, len(pts) - 1) or
            (pts[i - 1][0] - q[0], pts[i - 1][1] - q[1]) != (q[0] - pts[i + 1][0], q[1] - pts[i + 1][1])]


def tag(d, k) -> str:
    """Give the label of a row: its number and the first part of its name."""
    return f"{k + 1} {d.rows[k].split('/')[0].upper()}"


def short(rel, size=20) -> list:
    """Break the name of a script after an underscore so that it fits a box, without .py."""
    out = [""]
    for part in re.findall(r"[^_]*_|[^_]+$", Path(rel).name.removesuffix(".py")):
        if out[-1] and len(out[-1] + part) > size:
            out.append("")
        out[-1] += part
    return out


def saved_name(saved) -> list:
    """Give the lines of text of a box with saved files: the name of the first file, and how many more there are."""
    first = next(iter(saved)).rpartition("/")[2]
    out = short(first + ".py")                                         # broken after an underscore, like a script
    return [x if len(x) < 24 else x[:22] + chr(8230) for x in out[:-1] + [out[-1] + (f" + {len(saved) - 1}" if len(saved) > 1 else "")]]


def name_boxes(files) -> dict:
    """Give the text of every box. Scripts of the same name also show the first folder that tells them apart."""
    out = {f: short(f) for f in files}
    for f in out:
        twins = [g.split("/") for g in out if g != f and Path(g).name == Path(f).name]
        if twins:
            own = f.split("/")[:-1]
            differs = next((x for i, x in enumerate(own) if all(g[i:i + 1] != [x] for g in twins)), own[-1] if own else "main folder")
            out[f] = [*out[f], f"({differs if len(differs) < 21 else differs[:19] + chr(8230)})"]
    return out


def place(d, room, gap):
    """Place all boxes and lines with some room between the rows and gap between the boxes. Gives None when a line finds no way."""
    names = d.text()
    enter = max((len({a for a, x in d.arrows if x == b}) for b in d.row), default=0)
    bw = max(12, enter + 2, ceil((max(len(t) for v in names.values() for t in v) * 6.9 + 14) / G))
    saves = {f: saved_name(v) for f in d.row if (v := d.saved(f))}
    bw = max(bw, 5 + ceil(max((len(t) for v in saves.values() for t in v), default=0) * 5.6 / G))      # room for the names of saved files
    bh = max(3, ceil((max(len(v) for v in names.values()) * 15 + 8) / G))
    slot, width = slots(d)
    named = any(d.rows)
    start = 3 if not named else ceil(max(len(t) for t in ("SHARED CODE", *(tag(d, k) for k in range(len(d.rows))))) * 9 / G) + 3
    left, x = {}, start
    for t in d.topics:
        left[t] = x
        x += width[t] * (bw + gap) + 1
    right = x
    title = {t: wrap(d.short.get(t, t), max(8, int((width[t] * (bw + gap) - gap) * G / 8.8))) for t in d.topics}
    rule = 15 + 17 * max(map(len, title.values()))
    y = ceil(rule / G) + 2 if named else 2
    tops, bands, last = {}, [], max(d.level.values())
    thick = max(2, ceil(max(map(len, saves.values()), default=1) * 12 / G) + 1)            # height of the boxes with saved files
    extra = {n: (thick + 2) * any(d.level[f] == n for f in saves) for n in range(last + 1)}          # room for the boxes with saved files
    if d.sources:
        tops[0] = y
        bands.append(("FILES", "label:files", y, y + bh))
        y += bh + room
    for k, name in enumerate(d.rows):
        mine = sorted({d.level[f] for f in d.row if d.row[f] == k})
        if not mine:
            continue
        first = y
        for n in mine:
            tops[n] = y
            y += bh + extra[n] + room
        side = any(d.level[b] <= d.level[a] == mine[-1] for a, b in d.arrows if a in d.level)      # the last height needs room for lines below it
        bands.append((tag(d, k), f"label:row:{name}", first, tops[mine[-1]] + bh))
        y += room * (side and k == d.row[max(d.level, key=d.level.get)])
    boxes = {f: (l := left[d.group[f]] + slot[f] * (bw + gap), tops[d.level[f]], l + bw, tops[d.level[f]] + bh) for f in d.row}
    each = (right - gap - 1 - start + gap) / max(1, len(d.sources))      # the boxes with raw data share the whole width
    for i, k in enumerate(d.sources):
        boxes[k] = (start + round(i * each), tops[0], start + round((i + 1) * each) - gap, tops[0] + bh)
    for f in saves:
        l, _, r, b = boxes[f]
        boxes["saved:" + f] = (l + 2, b + 2, r - 2, b + 2 + thick)                # narrower, so that a line can pass beside it
    order = sorted(tops)
    lanes = {v for n, m in zip(order, order[1:]) for v in range(tops[n] + bh + extra[n] + 1, tops[m] - 1)} | set(range(tops[last] + bh + extra[last] + 1, y - room))
    w = Wires(boxes, lanes)
    w.wide = next(iter(d.sources)) if len(d.sources) == 1 else ""
    for f in saves:
        w.used |= {((boxes[f][0] + boxes[f][2]) // 2, boxes[f][3] + i): (("saved", f), "X") for i in range(3)}
    far = lambda e: (abs(d.level[e[1]] - d.level.get(e[0], 0)), abs(sum(boxes[e[0]][::2]) - sum(boxes[e[1]][::2])) if e[0] in d.level else 0)
    for a, b in sorted(d.arrows, key=lambda e: (*far(e), e)):
        box = "saved:" + a if d.files.get((a, b)) else a
        if not w.add((a, box), a, b, box, d.level.get(a, 0) >= d.level[b]):
            return None
    return w, names, left, width, title, rule, bands, y - room, start, right, bw, bh, gap


def arrange(d):
    """Place everything, with more room each time a line finds no way."""
    for more in range(14):
        extra = more if more < 6 else round(6 * 1.5 ** (more - 5))      # a little at first, then fast, for large projects
        out = place(d, 5 + extra, 3 + extra // 2)
        if out:
            return out
    raise SystemExit("the pipeline has too many arrows to draw them without overlap")


def text_at(x, y, t, cls, anchor="start"):
    """Write one line of text."""
    return f'<text class="{cls}" x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}">{esc(t)}</text>'


def dataflow_sheet(d) -> str:
    """Draw the data flow as one SVG."""
    w, names, left, width, title, rule, bands, bottom, start, right, bw, bh, gap = arrange(d)
    svg, total = "", right * G

    def label(key, x, y, w, h, *texts):
        """Make an area with a label that shows its description when the mouse is on it."""
        return f'<g class="lbl" data-k="{esc(key)}"><rect x="{x}" y="{y}" width="{w}" height="{h}" fill="transparent"/>{"".join(texts)}</g>'
    named = any(d.rows)
    for name, key, y0, y1 in bands if named else ():
        svg += f'<rect class="band" x="{G / 2}" y="{(y0 - 1) * G}" width="{total - G}" height="{(y1 - y0 + 2) * G}"/>'
        svg += label(key, G / 2, (y0 - 1) * G, (start - 1) * G, (y1 - y0 + 2) * G, text_at(G * 1.5, y0 * G + bh * G / 2 + 4.5, name, "row"))
    for t in d.topics if named else ():
        a, b = left[t] * G, (left[t] + width[t] * (bw + gap) - gap) * G
        svg += label(f"label:column:{t}", a, 0, b - a, rule, *(text_at((a + b) / 2, rule - 8 - 17 * (len(title[t]) - 1 - i), x, "topic", "middle") for i, x in enumerate(title[t])))
        svg += f'<path class="ln" d="M{a} {rule}H{b}"/>'
    number, ends = {arrow: i for i, arrow in enumerate(d.arrows)}, {pts[-1] for *_, pts in w.paths}

    def piece(key, tip, arrows, pts, head=False):
        """Draw a piece of a line, with a wider invisible one that is easier to hit with the mouse."""
        key = d.key + key if tip else ""
        if tip:
            d.hover[key] = tip
        way = "L".join(f"{x * G} {y * G}" for x, y in corners(pts))
        return f'<g class="flow" data-k="{esc(key)}" data-r="{" ".join(str(number[x]) for x in arrows)}"><path class="ln" d="M{way}"' \
               f'{f" marker-end={chr(34)}url(#a){chr(34)}" if head else ""}/><path class="hit" d="M{way}"/></g>'
    for _, a, bs, pts in w.pieces():
        svg += piece("arrow:" + " ".join(str(number[a, b]) for b in bs), [*EMPTY, d.carries(a, bs) or [("Nothing found", [["", "neither in the docstring nor in the code"]])]],
                     [(a, b) for b in bs], pts, pts[-1] in ends)
    svg += "".join(f'<circle class="dot" cx="{x * G}" cy="{y * G}" r="4"/>' for _, (x, y) in w.dots())

    def box(f, x, y, cls):
        """Draw one script."""
        go = f' data-go="{esc(d.link(f))}"' if d.link(f) else ""
        lines = names[f]
        t = "".join(text_at((x + bw / 2) * G, y * G + bh * G / 2 + 4.5 + (i - (len(lines) - 1) / 2) * 15, s, "name", "middle") for i, s in enumerate(lines))
        tip = f
        if own := d.tip(f):
            tip = f"{d.key}box:{f}"
            d.hover[tip] = own
        return f'<g class="{cls}" data-s="{esc(f)}" data-k="{esc(tip)}"{go}><rect class="sh" x="{x * G}" y="{y * G}" width="{bw * G}" height="{bh * G}" rx="3"/>{t}</g>'
    for k, n in d.sources.items():
        a, y, b, _ = w.boxes[k]
        lines = re.split(r" (?=\([^()]*\)$)", n) if b - a < len(n) * 7 / G + 1 else [n]      # a part in brackets goes below when there is no room
        svg += f'<g class="k-file lbl" data-k="{esc("label:" + k)}"><rect class="sh" x="{a * G}" y="{y * G}" width="{(b - a) * G}" height="{bh * G}" rx="3"/>' \
               f'{"".join(text_at((a + b) / 2 * G, y * G + bh * G / 2 + 4.5 + (i - (len(lines) - 1) / 2) * 15, s, "name", "middle") for i, s in enumerate(lines))}</g>'
    for f in d.row:
        if saved := d.saved(f):
            l, y, r, b = w.boxes["saved:" + f]
            lines = saved_name(saved)
            tip = [*EMPTY, [("Data", files([(n, *d.about(f, n)) for n in saved]))]]
            mine = [(a, b) for a, b in d.arrows if a == f and d.files.get((a, b))]
            svg += piece("", None, mine, [((w.boxes[f][0] + w.boxes[f][2]) // 2, y - 2 + i) for i in range(3)], head=True)
            d.hover[d.key + "saved:" + f] = tip
            svg += f'<g class="k-file lbl" data-k="{esc(d.key + "saved:" + f)}" data-r="{" ".join(str(number[x]) for x in mine)}"><rect class="sh" x="{l * G}" y="{y * G}" width="{(r - l) * G}" height="{(b - y) * G}" rx="8"/>' \
                   f'{"".join(text_at((l + r) / 2 * G, (y + b) / 2 * G + 3.5 + (i - (len(lines) - 1) / 2) * 12, t, "saved", "middle") for i, t in enumerate(lines))}</g>'
    svg += "".join(box(f, w.boxes[f][0], w.boxes[f][1], "k-call" if d.link(f) else "k-other") for f in d.row)
    y = bottom + 5
    if d.helpers:
        per = max(1, (right - start) // (bw + gap))
        groups = {}
        for f in d.helpers:
            groups.setdefault(d.group[f] if named else "", []).append(f)
        head = 2 * (len(groups) > 1)                                   # one group needs no title
        high = sum(ceil(len(fs) / per) * (bh + 1) + head for fs in groups.values())
        svg += f'<rect class="band tool" x="{G / 2}" y="{(y - 1) * G}" width="{total - G}" height="{(high + 1) * G}"/>'
        svg += label("label:shared", G / 2, (y - 1) * G, (start - 1) * G, (high + 1) * G, text_at(G * 1.5, y * G + bh * G / 2 + 4.5, "SHARED CODE", "row"))
        for t, fs in groups.items():
            if head:
                svg += label(f"label:shared:{t}", start * G, y * G, total - (start + 1) * G, head * G, text_at(start * G, y * G + 14, d.short.get(t, t), "topic"))
            svg += "".join(box(f, start + i % per * (bw + gap), y + head + i // per * (bh + 1), "k-other") for i, f in enumerate(fs))
            y += ceil(len(fs) / per) * (bh + 1) + head
        y += 1
    return f'<svg class="sheet fit{" land" if total > y * G else ""}" data-n="1" width="{total}" height="{y * G}" viewBox="0 0 {total} {y * G}" style="max-width:{total}px;min-width:{min(total, 1500)}px">{svg}</svg>'
