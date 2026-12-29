"""Checks the drawings against the code with other tools than the ones that drew them.

Every check gives a Part: how many places were the same, where the drawing is wrong, and which places no tool could check.
Those last ones are never hidden: the report lists them and the page asks the reader to compare them by eye.

    every statement is drawn once      Python: coverage.py (https://coverage.readthedocs.io), C: Clang
    yes and no are not swapped         Python: PythonTA, C: Clang
    order of the steps                 Python: PythonTA (https://www.cs.toronto.edu/~david/pyta/cfg/)
                                       C: the control flow graph of GCC (https://gcc.gnu.org/onlinedocs/gcc/Developer-Options.html)
    lines between files                Python: pyreverse (https://pylint.readthedocs.io), C: Clang (https://pypi.org/project/libclang/)
    calls between functions            Python: pyan (https://github.com/Technologicat/pyan), C: Clang
    functions and their decisions      C: lizard (https://github.com/terryyin/lizard)
    arrows of the data flow            from docstrings, compared with the file names and functions in the code
"""
import re
from collections import Counter
from dataclasses import dataclass, field

from .flow import Box, If, Loop
from .layout import H, W, Sheets

LOOK = "not verified, visual inspection required"
BY_HAND = ("Open the function on the page and its code next to it.",
           "Put the mouse on a box to see its lines in the code. Each statement of the function must be in exactly one box.",
           "The lines directly below an `if` must be on the side of \"yes\", the `else` on the side of \"no\".",
           "Follow the arrows: after each box comes the line that runs next.")


@dataclass
class Part:
    """The result of one check."""
    question: str
    tool: str
    same: int = 0
    wrong: list = field(default_factory=list)              # (file:line, what is wrong)
    look: list = field(default_factory=list)               # (file:line, why no tool could check it)
    notes: list = field(default_factory=list)              # (file, function, state, why), for the page of the function

    def note(self, p, rel, q, state, why="", line=0):
        """Keep one result: same, wrong or look, with the reason in words."""
        self.notes.append((rel, q, state, why or self.tool))
        if state == "same":
            self.same += 1
        else:
            (self.wrong if state == "wrong" else self.look).append((f"{rel}:{line or p.functions(rel)[q].line}", f"{q}: {why}"))


def drawn(p, rel, q) -> tuple[set, list]:
    """Read the lines of a function back from its finished SVG, and say what is wrong with the drawing itself."""
    blocks = Sheets(q).run(p.flow(rel, q))
    svg = "".join(b.svg for b in blocks)
    seen = Counter(int(x) for m in re.findall(r'data-l="([\d ]*)"', svg) for x in m.split())
    code = Counter(p.reader[rel].statements(rel, q))
    wide = [(round(b.l + b.r), round(b.h)) for b in blocks if b.l + b.r > W + 1 or b.h > H + 1]
    left = re.findall(r'sheet @\w+@|data-go="@@\w+@@"', svg)         # sheet numbers that were not filled in
    dead = [m for m in re.findall(r"(?:continues on|from|back to) sheet (\d+)", svg) if not 1 <= int(m) <= len(blocks)]
    say = [f"line {k} is missing in the drawing" for k in sorted(code - seen)] + [f"line {k} is drawn more than once" for k in sorted(seen - code)]
    say += ["a box is larger than its sheet"] * bool(wide) + ["a link between two sheets is broken"] * bool(left or dead)
    return set(seen), say


def conditions(elems):
    """Yield every condition below some steps."""
    for e in elems:
        if isinstance(e, If):
            yield e
            yield from conditions([*e.yes, *e.no])
        elif isinstance(e, Loop):
            yield from conditions(e.body)


def lines_of(elems) -> set:
    """Collect all source lines below some steps."""
    out = set()
    for e in elems:
        if isinstance(e, Box):
            out |= set(e.stmts)
        elif isinstance(e, Loop):
            out |= set(e.head.stmts) | lines_of(e.body)
        else:
            out |= set(e.test.stmts) | lines_of(e.yes) | lines_of(e.no)
    return out


def follow(elems, after, stop, again, out, built=None, unseen=None):
    """Collect which line can follow which line in our steps. Gives the first lines of elems.

    after, stop and again are the lines that come next, after a break and after a continue. built holds the lines that a
    C compiler saw: of an #if only the part that was compiled is followed, the lines of the other part go into unseen.
    """
    more = (out, built, unseen)
    for e in reversed(elems):
        if isinstance(e, Loop):
            head = e.head.stmts[0]
            first = follow(e.body, {head}, after, {head}, *more)
            out.setdefault(head, set()).update(first | (set() if e.endless else after))
            after = first if e.head.text[0].startswith("do (") else {head}       # a do loop starts with its body
        elif isinstance(e, If):
            leave, test = after if e.switch else stop, set(e.test.stmts[:1])
            if e.switch:                                               # all cases are chosen at the line of the switch
                test &= {e.switch}
            if built is not None and e.test.text[0].startswith("compiled"):
                if not lines_of(e.yes) & built:
                    unseen |= lines_of(e.yes)
                    first = follow(e.no, after, leave, again, *more)
                    test &= built
                elif not test & built and not e.switch:
                    unseen |= lines_of(e.no)
                    first = follow(e.yes, after, leave, again, *more)
                else:
                    first = follow(e.yes, after, leave, again, *more) | follow(e.no, after, leave, again, *more)
            else:
                first = follow(e.yes, after, leave, again, *more) | follow(e.no, after, leave, again, *more)
            for k in test:
                out.setdefault(k, set()).update(first)
            after = test or first
        else:
            nxt = {0} if e.kind in ("end", "error") else {e.to} if e.to else after
            if e.kind == "jump" and not e.to:
                nxt = stop if e.text[0].startswith("break") else again
            for s in reversed(e.stmts):
                out.setdefault(s, set()).update(nxt)
                nxt = {s}
            after = nxt if e.stmts or e.to else after
    return set(after)


def only(graph: dict, keep: set) -> dict:
    """Shorten a graph to some of its lines: a line leads to the next kept lines, whatever lies between."""
    out = {}
    for k in graph.keys() & keep:
        todo, seen = list(graph[k]), set()
        while todo:
            x = todo.pop()
            if x in seen:
                continue
            seen.add(x)
            if x not in keep:
                todo += graph.get(x, ())
        out[k] = (seen & keep) - {k}
    return out


def differences(ours: dict, theirs: dict, tool: str) -> list:
    """Say in words where two graphs differ, line 0 is the end and line -1 the start of the function."""
    name = lambda ls: " or ".join("the end" if x == 0 else f"line {x}" for x in sorted(ls)) or "nothing"
    return [f"after {'the start' if k == -1 else f'line {k}'} comes {name(ours.get(k, ()))} in the drawing, {name(theirs.get(k, ()))} for {tool}"
            for k in sorted(ours.keys() | theirs.keys()) if ours.get(k, set()) != theirs.get(k, set())]


def run(p) -> list[Part]:
    """Run all checks that fit the languages of the project, and note for every function how its steps were checked."""
    from . import check_c, check_py
    from .dataflow import arrows_in_code
    parts = []
    names = {p.reader[f].name for f in p.review}
    if "Python" in names:
        parts += [check_py.statements(p), *check_py.order(p), check_py.imports(p), check_py.calls(p)]
    if "C" in names:
        parts += [*check_c.clang(p), check_c.order(p), check_c.decisions(p)]
    if p.dataflow:
        parts.append(arrows_in_code(p, Part("Arrows of the data flow", "file names and functions in the code")))
    found = {}
    for x in parts:
        for rel, q, state, why in x.notes:
            found.setdefault((rel, q), {}).setdefault(state, []).append(why)
    worst = lambda states: next(s for s in ("wrong", "look", "same") if s in states)
    p.verdict = {k: (worst(v), (" and " if worst(v) == "same" else ", ").join(dict.fromkeys(v[worst(v)]))) for k, v in found.items()}
    return parts


def terminal(parts) -> str:
    """Write the results of the checks as a table for the terminal."""
    if not parts:
        return f"Drawings: {LOOK}. Add --check to compare them with other tools."
    wide = max(len(f"{x.question} ({x.tool})") for x in parts)
    out = [f"{'Checks':{wide + 6}}{'same':>8}{'wrong':>8}{'look yourself':>16}"]
    out += [f"      {f'{x.question} ({x.tool})':{wide}}{x.same:>8}{len(x.wrong):>8}{len(x.look):>16}" for x in parts]
    if any(x.look for x in parts):
        out.append(f"      look yourself = {LOOK}. The places, and how to compare by hand, are in report.md.")
    return "\n".join(out)


def markdown(parts) -> list[str]:
    """Write the results of the checks for report.md."""
    if not parts:
        return ["## Checks", "", f"The drawings were {LOOK}. Run with `--check` to compare them with other tools.", ""]
    out = ["## Checks", "", "Drawing and code were compared with other tools.", "", "| Question | Compared with | Same | Wrong | Look yourself |", "|---|---|---|---|---|",
           *(f"| {x.question} | {x.tool} | {x.same} | {len(x.wrong)} | {len(x.look)} |" for x in parts), ""]
    if any(x.look for x in parts):
        out += [f"### {LOOK[0].upper()}{LOOK[1:]}", "", "No tool could check these places. That does not mean they are wrong: compare them by hand.", "",
                *(f"{i}. {x}" for i, x in enumerate(BY_HAND, 1)), ""]
        for x in parts:
            if x.look:
                out += [f"**{x.question}** ({x.tool})", "", *(f"- `{place}` {text}" for place, text in x.look), ""]
    return out
