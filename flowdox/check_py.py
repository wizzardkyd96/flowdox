"""Checks of Python drawings: statements with coverage.py, order of steps and yes/no with PythonTA, imports with pyreverse, calls with pyan."""
import ast
import logging
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from .check import Part, conditions, differences, drawn, follow
from .py_reader import SCOPE
from .py_reader import statements as own_statements

MISSING = 'is not installed, run pip install -e ".[check]"'


def python_files(p) -> list:
    """List the reviewed Python files."""
    return [f for f in p.review if p.reader[f].name == "Python"]


def statements(p) -> Part:
    """Compare the lines in the finished drawing with the statements that coverage.py finds."""
    part = Part("Every statement is drawn once, Python", "coverage.py")
    try:
        from coverage.parser import PythonParser
    except ImportError:
        PythonParser = None
    for rel in python_files(p):
        theirs, why = None, f"coverage.py {MISSING}"
        if PythonParser:
            try:
                parser = PythonParser(text=p.reader[rel].text[rel])
                parser.parse_source()
                theirs = parser.statements
            except Exception as e:                                     # the check must not stop the report
                why = f"coverage.py could not read the file ({type(e).__name__})"
        for q, it in p.functions(rel).items():
            if it.is_class:
                continue
            ours, say = drawn(p, rel, q)
            if say or theirs is None:
                part.note(p, rel, q, "wrong" if say else "look", ", ".join(say) or why)
                continue
            inside = set(range(it.node.body[0].lineno, it.node.end_lineno + 1))
            for n in ast.walk(it.node):
                if isinstance(n, SCOPE) and n is not it.node:          # a function inside has its own drawing, only its first line is here
                    inside -= set(range(min([n.lineno, *(d.lineno for d in n.decorator_list)]), n.end_lineno + 1)) - {n.lineno}
                elif isinstance(n, ast.match_case):                    # a case is a condition in the drawing, not a statement
                    inside -= {n.pattern.lineno}
                elif isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                    inside -= {n.lineno}                               # a text between the code does nothing and is not drawn
            missing, more = theirs & inside - ours, ours - theirs
            if missing:
                part.note(p, rel, q, "wrong", f"line {', '.join(map(str, sorted(missing)))} is a statement for coverage.py, but not drawn")
            elif more:
                part.note(p, rel, q, "look", f"line {', '.join(map(str, sorted(more)))} is drawn, but coverage.py does not count it (such as global)")
            else:
                part.note(p, rel, q, "same")
    return part


def order(p) -> list[Part]:
    """Compare the yes and no of every condition, and which line can follow which line, with PythonTA."""
    sides, part = Part("Yes and no are not swapped, Python", "PythonTA"), Part("Order of the steps, Python", "PythonTA")
    try:
        import astroid
        from python_ta.cfg import CFGVisitor
    except ImportError:
        astroid = None
    for rel in python_files(p):
        graphs, why = {}, f"PythonTA {MISSING}"
        if astroid:
            try:
                v, tree = CFGVisitor(), astroid.parse(p.reader[rel].text[rel])
                tree.accept(v)
                graphs = {k.fromlineno: g for k, g in v.cfgs.items() if isinstance(k, astroid.nodes.FunctionDef)}
                why = "PythonTA does not know this kind of function"
            except Exception as e:                                     # the check must not stop the report
                why = f"PythonTA could not read the file ({type(e).__name__})"
        for q, it in p.functions(rel).items():
            if it.is_class:
                continue
            graph = graphs.get(it.node.lineno)
            other = any(isinstance(x, (ast.Try, ast.TryStar, ast.Match)) for x in ast.walk(it.node))
            for line, state in yes_no(p, rel, q, it.node, graph, astroid):
                state = "look" if state == "wrong" and other else state
                sides.note(p, rel, q, state, "" if state == "same" else f"yes and no are the other way round for PythonTA in line {line}" if state == "wrong"
                           else f"PythonTA could not confirm yes and no in line {line}" if graph else why, line)
            if graph is None:
                part.note(p, rel, q, "look", why)
            elif other:
                part.note(p, rel, q, "look", "it uses try or match, which PythonTA links differently")
            else:
                say = compare(p, rel, q, it.node, graph, astroid)
                part.note(p, rel, q, "wrong" if say else "same", ", ".join(say))
    return [sides, part]


def reach(node, graph, astroid) -> tuple:
    """Make two functions for a PythonTA graph: the lines of a block, and the first lines that are reached from a block."""
    line, _ = own_statements(node)
    rows = lambda b: [line[s.fromlineno] for s in b.statements if s.fromlineno in line and not isinstance(s, astroid.nodes.Arguments)]

    def first(b, seen=()):
        """Give the first lines that are reached from a block."""
        if b.id in seen:
            return set()
        if b.id == graph.end.id:
            return {0}
        return {rows(b)[0]} if rows(b) else set().union(*(first(e.target, (*seen, b.id)) for e in b.successors)) if b.successors else {0}
    return rows, first


def yes_no(p, rel, q, node, graph, astroid):
    """Yield the line of every if with same, wrong or look: PythonTA notes on its edges whether the condition holds."""
    theirs, ifs = {}, {n.lineno for n in ast.walk(node) if isinstance(n, ast.If)}
    if graph:
        _, first = reach(node, graph, astroid)
        for b in graph.get_blocks():
            for e in b.successors:
                if e.condition is not None and e.negate is not None and isinstance(e.condition.parent, astroid.nodes.If):
                    theirs.setdefault(e.condition.parent.fromlineno, {})[not e.negate] = first(e.target)
    for e in conditions(p.flow(rel, q)):
        line = e.test.stmts[0] if e.test.stmts else 0
        if line not in ifs:                                            # a case
            continue
        yes, no = (follow(x, {-1}, {-1}, {-1}, {}) for x in (e.yes, e.no))
        got = theirs.get(line, {})
        if True not in got or False not in got:
            yield line, "look"
        else:
            yield line, "same" if yes == got[True] and (no == {-1} or no == got[False]) else "wrong"


def compare(p, rel, q, node, graph, astroid) -> list:
    """Compare one function with its PythonTA graph, gives the differences in words."""
    ours, theirs = {}, {}
    follow(p.flow(rel, q), {0}, set(), set(), ours)
    rows, first = reach(node, graph, astroid)
    for b in graph.get_blocks():
        ls = rows(b)
        for x, y in zip(ls, ls[1:]):
            theirs.setdefault(x, set()).add(y)
        if ls:
            for e in b.successors:
                theirs.setdefault(ls[-1], set()).update(first(e.target))
    a, b = ({k: s - {k} for k, s in d.items() if s - {k}} for d in (ours, theirs))
    for x in ast.walk(node):                                           # PythonTA lets every while True end by itself
        if isinstance(x, ast.While) and isinstance(x.test, ast.Constant) and x.test.value and a.get(x.lineno, set()) < b.get(x.lineno, set()):
            b[x.lineno] = a[x.lineno]
    return differences(a, b, "PythonTA")


def imports(p) -> Part:
    """Compare the imports between files with pyreverse, one folder of the settings at a time."""
    part = Part("Lines between files, Python", "pyreverse")
    for folder in p.folders:
        root = p.root / folder
        files = [s for s in p.scripts if s.startswith(folder) and s.endswith(".py")]
        name = lambda f: f[len(folder):-3].replace("/", ".")
        ours = {(name(s), name(g)): (s, g) for s in files for g in p.taken(s) if g in files}
        if not files:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([sys.executable, "-m", "pylint.pyreverse.main", "-o", "dot", "-p", "x", "-d", tmp, "--source-roots", str(root),
                                *[str(p.root / f) for f in files]], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=root)
            f = Path(tmp) / "packages_x.dot"
            if not f.exists():
                why = f"pyreverse {MISSING}" if "No module named" in r.stderr else "pyreverse gave no result"
                if ours:
                    part.look.append((folder or ".", f"{len(ours)} imports: {why}"))
                continue
            theirs = set(re.findall(r'"([\w.]+)" -> "([\w.]+)"', f.read_text(encoding="utf-8")))
        known = {name(f): f for f in files}
        theirs = {(a.removesuffix(".__init__"), b.removesuffix(".__init__")) for a, b in theirs if a in known and b in known}
        mine = {(a.removesuffix(".__init__"), b.removesuffix(".__init__")): v for (a, b), v in ours.items()}
        part.same += len(mine.keys() & theirs)
        part.look += [(mine[k][0], f"uses {mine[k][1]}: drawn, but pyreverse does not see it") for k in sorted(mine.keys() - theirs)]
        part.wrong += [(known.get(a, a), f"uses {b}: seen by pyreverse, but not drawn") for a, b in sorted(theirs - mine.keys())]
    return part


def calls(p) -> Part:
    """Compare which function refers to which with pyan. pyan guesses more than we do, so a difference is only a hint."""
    part = Part("Calls between functions, Python", "pyan")
    files = python_files(p)
    ours = {(f, q, *t) for f in files for q, ts in p.reader[f].kids(f).items() for t in ts if t[0] in files}
    line = lambda f, q: f"{f}:{p.functions(f)[q].line}"
    try:
        from pyan.analyzer import CallGraphVisitor
    except ImportError:
        part.look += [(".", f"{len(ours)} calls: pyan {MISSING}")] if ours else []
        return part
    log = logging.getLogger("flowdox.pyan")
    log.setLevel(logging.CRITICAL)
    try:
        v = CallGraphVisitor([str(p.root / f) for f in files], root=str(p.root / p.folders[0]), logger=log)
    except Exception as e:                                             # the check must not stop the report
        part.look.append((".", f"{len(ours)} calls: pyan stopped with {type(e).__name__}"))
        return part
    at = {(str((p.root / f).resolve()), it.node.lineno): (f, q) for f in files for q, it in p.functions(f).items()}
    key = {}
    for n in (n for ns in v.nodes.values() for n in ns):
        if n.filename and hasattr(n.ast_node, "lineno") and isinstance(n.ast_node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            hit = at.get((str(Path(n.filename).resolve()), n.ast_node.lineno))
            if hit:
                key[n] = hit
    theirs = {(*key[a], *key[b]) for a, bs in v.uses_edges.items() for b in bs if a in key and b in key and key[a] != key[b]}
    part.same = len(ours & theirs)
    part.look += [(line(f, q), f"{q} uses {t} of {g}: drawn, but pyan does not see it") for f, q, g, t in sorted(ours - theirs)]
    for f, q, g, t in sorted(theirs - ours):
        inner = any(x[0] == f and x[1].startswith(q + ".") and x[2:] == (g, t) for x in ours)          # belongs to a function inside q
        if not inner and not p.functions(f)[q].is_class and not p.functions(g)[t].is_class and not t.endswith("__init__") and not t.startswith(q + "."):
            part.look.append((line(f, q), f"{q} may use {t} of {g}: seen by pyan, but not drawn"))
    return part
