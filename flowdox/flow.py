"""Turns one function into a tree of steps, conditions and loops. Every statement goes into exactly one box.

Why: Python's syntax tree is already nested (if inside for inside with), so a top-down drawing can follow it directly.
Shapes after ISO 5807 (decision, preparation, predefined process, data, terminator, off-page connector).
"""
import ast
import io
import re
import textwrap
import tokenize
from dataclasses import dataclass, field

from .source import SCOPE

BOX_CHARS, IF_CHARS, MAX_LINES = 46, 28, 58
FILE_CALLS = {"open", "read_text", "write_text", "read_bytes", "write_bytes", "savefig", "savez", "savez_compressed",
              "loadtxt", "savetxt", "read_csv", "to_csv", "read_excel", "to_excel", "c3d"}
FILE_PAIRS = {(m, f) for m in ("pickle", "json") for f in ("load", "dump")} | {("np", "load"), ("np", "save")}


@dataclass
class Box:
    """One drawn box: its kind, text, source lines of its statements and an optional link."""
    kind: str
    text: list
    stmts: list = field(default_factory=list)
    link: str = ""
    names: dict = field(default_factory=dict)              # text in the box -> key of its hover text
    tip: str = ""                                          # hover text of the whole box
    to: int = 0                                            # line where a goto or a case without break goes on


@dataclass
class If:
    """A condition with its two branches."""
    test: Box
    yes: list
    no: list
    column: bool = False                                   # no branch below the condition instead of beside it
    switch: int = 0                                        # line of the C switch that this case belongs to, a break inside leaves it


@dataclass
class Loop:
    """A loop with its body. endless is True for while True."""
    head: Box
    body: list
    endless: bool = False
    leaves: bool = False


def without_comments(text: str) -> str:
    """Cut every comment from the source, line numbers and columns stay the same."""
    lines = text.splitlines()
    for t in tokenize.generate_tokens(io.StringIO(text).readline):
        if t.type == tokenize.COMMENT:
            lines[t.start[0] - 1] = lines[t.start[0] - 1][:t.start[1]].rstrip()
    return "\n".join(lines) + "\n"


def fold(line: str, width: int) -> list[str]:
    """Break a line after a space, comma or bracket so that it fits a box, continued lines are indented."""
    pad = line[:len(line) - len(line.lstrip())]
    out, cur = [], pad
    for part in re.findall(r"[^\s,(\[]*(?:[\s,(\[]+|$)", line.strip()):
        if len((cur + part).rstrip()) > width and cur.strip():
            out.append(cur.rstrip())
            cur = pad + "  "
        while len((cur + part).rstrip()) > width:                         # one word longer than the box
            k = width - len(cur)
            out.append(cur + part[:k])
            cur, part = pad + "  ", part[k:]
        cur += part
    return out + [cur.rstrip()] if cur.strip() else out


class Builder:
    """What the readers of all languages share when they make boxes."""

    @staticmethod
    def put(out, kind, text, line, link="", names=None):
        """Add a box. Simple steps in a row share one, a very long one is split."""
        last = out[-1] if out and isinstance(out[-1], Box) else None
        if kind == "step" and last and last.kind == "step" and len(last.text) + len(text) <= 12:
            last.text += text
            last.stmts.append(line)
            last.names |= names or {}
            return
        for i in range(0, len(text), MAX_LINES):
            more = i + MAX_LINES < len(text)                              # only the last part may end the flow
            out.append(Box("step" if more else kind, text[i:i + MAX_LINES], [] if i else [line], link, dict(names or {})))


class Flow(Builder):
    """Builds the steps of one Python function."""

    def __init__(self, text: str, targets, names=lambda node: {}):
        """Keep the source without comments, the lookup of project functions and the lookup of hover texts."""
        self.text, self.targets, self.names = without_comments(text), targets, names

    def code(self, *nodes, width=BOX_CHARS, before="", after="") -> list[str]:
        """Give the source text of nodes as box lines."""
        out = []
        for n in nodes:
            seg = ast.get_source_segment(self.text, n) or ast.unparse(n)
            first, *rest = seg.split("\n")
            rest = textwrap.dedent("\n".join(rest)).split("\n") if rest else []
            lines = [first] + ["  " + " " * min(len(r) - len(r.lstrip()), 12) + r.lstrip() for r in rest if r.strip()]
            lines[0] = before + lines[0]
            lines[-1] += after
            out += [p for x in lines for p in fold(x, width)]
        return out

    def kind(self, *nodes) -> tuple[str, str]:
        """Say whether nodes call a project function, touch a file, or neither, with the link of the first function."""
        hits = [t for n in nodes for t in self.targets(n)]
        if hits:
            return "call", hits[0]
        for n in nodes:
            for c in ast.walk(n):
                if isinstance(c, ast.Call):
                    f = c.func
                    name = f.id if isinstance(f, ast.Name) else getattr(f, "attr", "")
                    base = f.value.id if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) else ""
                    if name in FILE_CALLS or (base, name) in FILE_PAIRS:
                        return "file", ""
        return "step", ""

    def seq(self, body, loop="") -> list:
        """Turn a list of statements into boxes, conditions and loops. Simple steps in a row share a box."""
        out = []

        def put(kind, text, node, link="", src=None):
            """Add one box for a statement, with the functions it names."""
            names = {} if isinstance(node, SCOPE) or src == [] else self.names(*(src or [node]))
            self.put(out, kind, text, node.lineno, link, names)

        for n in body:
            if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                continue                                                 # docstring, shown in the start box
            if isinstance(n, SCOPE):
                kind = "class" if isinstance(n, ast.ClassDef) else "call"
                put(kind, [f"defines {n.name}" + ("" if kind == "class" else "()")], n, "def:" + n.name)
            elif isinstance(n, ast.If):
                out.append(If(self.test(n.test, n.lineno), self.seq(n.body, loop), self.seq(n.orelse, loop)))
            elif isinstance(n, (ast.For, ast.AsyncFor, ast.While)):
                endless = isinstance(n, ast.While) and isinstance(n.test, ast.Constant) and bool(n.test.value)
                if isinstance(n, ast.While):
                    head, src = self.code(n.test, width=40, before="while "), [n.test]
                else:
                    t, i = (ast.get_source_segment(self.text, x) for x in (n.target, n.iter))
                    head, src = [p for x in f"for {t} in {i}".split("\n") for p in fold(x.strip(), 40)], [n.iter]
                box = Box("loop", head, [n.lineno], self.kind(*src)[1], self.names(*src))
                leaves = any(isinstance(x, ast.Break) for x in own_level(n.body))
                out.append(Loop(box, self.seq(n.body, head[0]), endless, leaves))
                if n.orelse:
                    out.append(If(Box("if", ["loop ended without break?"]), self.seq(n.orelse, loop), []))
            elif isinstance(n, (ast.With, ast.AsyncWith)):
                src = [i.context_expr for i in n.items]
                kind, link = self.kind(*src)
                put(kind, [p for i in n.items for p in fold("with " + " ".join(ast.unparse(i).split()), BOX_CHARS)], n, link, src)
                out += self.seq(n.body, loop)
            elif isinstance(n, (ast.Try, getattr(ast, "TryStar", ast.Try))):
                put("step", ["try: errors are caught below"], n, src=[])
                out += self.seq(n.body, loop)
                no = self.seq(n.orelse, loop)
                for h in reversed(n.handlers):
                    what = ast.unparse(h.type) if h.type else "any error"
                    no = [If(Box("if", fold(f"error above: {what}?", IF_CHARS), [h.lineno]), self.seq(h.body, loop), no)]
                out += no + self.seq(n.finalbody, loop)
            elif isinstance(n, ast.Match):
                no = []
                for c in reversed(n.cases):
                    t = f"{ast.unparse(n.subject)} matches {ast.unparse(c.pattern)}" + \
                        (f" if {ast.unparse(c.guard)}" if c.guard else "") + "?"
                    no = [If(Box("if", fold(t, IF_CHARS), [n.lineno] if c is n.cases[0] else []), self.seq(c.body, loop), no)]
                out += no
            elif isinstance(n, ast.Return):
                put("end", self.code(n), n, self.kind(n)[1])
            elif isinstance(n, ast.Raise):
                put("error", self.code(n), n)
            elif isinstance(n, ast.Break):
                put("jump", fold(f"break: leaves '{loop}'", 40), n)
            elif isinstance(n, ast.Continue):
                put("jump", fold(f"continue: next round of '{loop}'", 40), n)
            else:
                kind, link = self.kind(n)
                put(kind, self.code(n), n, link)
        return out

    def test(self, node, line) -> Box:
        """Make the diamond of a condition."""
        return Box("if", self.code(node, width=IF_CHARS, after="?"), [line], self.kind(node)[1], self.names(node))


def own_level(body):
    """Yield the statements that belong to this loop, not those of loops or functions inside it."""
    for n in body:
        yield n
        if not isinstance(n, (*SCOPE, ast.For, ast.AsyncFor, ast.While)):
            for part in ("body", "orelse", "finalbody", "handlers", "cases"):
                yield from own_level(getattr(n, part, []))
