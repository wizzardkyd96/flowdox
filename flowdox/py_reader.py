"""Reads Python files: functions, docstrings, calls, library functions and steps. Joins source.py and flow.py."""
import ast
import builtins
import io
import re
import tokenize
from functools import lru_cache
from pathlib import Path

from .flow import Box, Flow, fold
from .source import SCOPE, Item, Repo, calls, items, one_liner

CONSTANT = re.compile(r"_{0,2}[A-Z][A-Z0-9_]*")           # constants are written in capitals, PEP 8: https://peps.python.org/pep-0008/#constants


class PyReader(Repo):
    """The Python files of one repository."""

    name, suffixes = "Python", (".py",)

    def __init__(self, root: Path, files: list, vendor: tuple):
        """Read and parse the files."""
        super().__init__(root, files)
        self.vendor = vendor
        self.files = list(self.tree)

    @lru_cache(maxsize=None)
    def functions(self, rel) -> dict:
        """Map the name of every function and class of a script to its description."""
        out = {}
        for q, n, _ in items(self.tree[rel].body):
            is_class = isinstance(n, ast.ClassDef)
            gives = f" -> {ast.unparse(n.returns)}" if getattr(n, "returns", None) else ""
            out[q] = Item(q, n.name, n.lineno, n.name if is_class else f"{n.name}({ast.unparse(n.args)}){gives}", is_class, n)
        return out

    def doc(self, rel, q=None) -> tuple[str, str]:
        """Give the one-liner of a function or script and its state."""
        return one_liner(self.functions(rel)[q].node if q else self.tree[rel])

    def full_doc(self, rel, q=None) -> str:
        """Give the whole docstring."""
        return ast.get_docstring(self.functions(rel)[q].node if q else self.tree[rel]) or ""

    @lru_cache(maxsize=None)
    def calls(self, rel) -> dict:
        """Give the calls of every function of a script."""
        return calls(rel, self.text[rel], self.tree[rel], self.uses[rel])

    def targets(self, rel, q, node) -> list[tuple]:
        """List the project functions that a piece of code of function q refers to, as (file, function), in order."""
        use, imp, out = self.calls(rel)[q], self.uses[rel], []
        own = {t.split(".")[-1]: t for t in use["own"]}
        for n in ast.walk(node):
            hit = None
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                if n.id in own:
                    hit = (rel, own[n.id])
                elif n.id in use["ext"] and imp[n.id][1]:
                    hit = imp[n.id]
            elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
                if n.value.id in ("self", "cls") and n.attr in own:
                    hit = (rel, own[n.attr])
                elif n.value.id in use["ext"] and imp[n.value.id][1] is None:
                    hit = (imp[n.value.id][0], n.attr)
            if hit and hit not in out and hit[1] in self.functions(hit[0]):
                out.append(hit)
        return out

    def kids(self, rel) -> dict:
        """Map every function to the project functions it calls. Calls of a nested function belong to that one only."""
        funcs = self.functions(rel)
        kids = {q: [t for t in self.targets(rel, q, i.node) if t != (rel, q)] for q, i in funcs.items() if not i.is_class}
        for q in list(kids):
            inner = {t for k in kids if k.startswith(q + ".") for t in kids[k]}
            direct = {t for s in own_nodes(funcs[q].node) for t in self.targets(rel, q, s)}
            kids[q] = [t for t in kids[q] if t in direct or t not in inner]
        return kids

    @lru_cache(maxsize=None)
    def scope_of(self, rel, q) -> tuple[set, dict]:
        """List the names function q defines itself, and the library each imported name stands for."""
        funcs = self.functions(rel)
        outer = [funcs[k].node for k in (".".join(q.split(".")[:k]) for k in range(1, q.count(".") + 2)) if k in funcs]
        own = {x.id for f in outer for x in ast.walk(f) if isinstance(x, ast.Name) and not isinstance(x.ctx, ast.Load)}
        own |= {a.arg for f in outer for x in ast.walk(f) if isinstance(x, ast.arguments)
                for a in [*x.posonlyargs, *x.args, *x.kwonlyargs, x.vararg, x.kwarg] if a}
        own |= {t.split(".")[-1] for t in funcs if "." not in t or t.rpartition(".")[0] == q}
        return own, {**self.aliases(rel), **aliases(funcs[q].node)}       # an import inside the function counts last

    @lru_cache(maxsize=None)
    def aliases(self, rel) -> dict:
        """Map every imported name of a file to the full name of what it stands for."""
        return aliases(self.tree[rel])

    def library(self, rel, q, node=None) -> dict:
        """Map the text of every function that comes from outside the project (np.median) to its full name (numpy.median)."""
        own, alias = self.scope_of(rel, q)
        out = {}
        for n in ast.walk(node or self.functions(rel)[q].node):
            if not isinstance(n, (ast.Name, ast.Attribute)) or not isinstance(n.ctx, ast.Load):
                continue
            parts, x = [], n
            while isinstance(x, ast.Attribute):
                parts.insert(0, x.attr)
                x = x.value
            if not isinstance(x, ast.Name) or x.id in own or x.id in self.uses[rel]:
                continue
            if x.id in alias:
                out[".".join([x.id, *parts])] = ".".join([alias[x.id], *parts])
            elif not parts and hasattr(builtins, x.id):
                out[x.id] = f"builtins.{x.id}"
        return out

    @lru_cache(maxsize=None)
    def constants(self, rel) -> dict:
        """Map every constant of a file to (line, its value as node, comment): in capitals, and set once, at the top level."""
        tree, notes, found, again = self.tree[rel], comments(self.text[rel]), {}, set()
        for n in tree.body:
            value = getattr(n, "value", None)
            if not isinstance(n, (ast.Assign, ast.AnnAssign)) or value is None:
                continue
            for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                pairs = [(t, value)]
                if isinstance(t, ast.Tuple):                           # A, B = 1, 2
                    same = isinstance(value, ast.Tuple) and len(value.elts) == len(t.elts) and not any(isinstance(e, ast.Starred) for e in (*t.elts, *value.elts))
                    pairs = list(zip(t.elts, value.elts)) if same else []
                for name, v in pairs:
                    if isinstance(name, ast.Name) and CONSTANT.fullmatch(name.id):
                        found[name.id] = (n.lineno, v, notes(n.lineno, n.end_lineno))
        sets = [x.id for x in own_and_class_names(tree)]
        for n in ast.walk(tree):
            again |= set(n.names) if isinstance(n, ast.Global) else set()
        return {k: v for k, v in found.items() if sets.count(k) == 1 and k not in again}

    def constant(self, rel, name, seen=()) -> tuple | None:
        """Find the file where a name of this file is set as a constant, also through imports. None when it is no constant."""
        if rel not in self.tree or (rel, name) in seen:
            return None
        if name in self.constants(rel):
            return rel, name
        f, there = self.uses[rel].get(name, (None, None))
        return self.constant(f, there, (*seen, (rel, name))) if there else None

    def named_constants(self, rel, node, hidden=()) -> dict:
        """Map the constants in a piece of code, as they are written there, to (file, name)."""
        out = {}
        for n in ast.walk(node):
            hit = None
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in hidden:
                hit = self.constant(rel, n.id)
            elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id not in hidden:
                f, there = self.uses[rel].get(n.value.id, (None, None))
                hit = self.constant(f, n.attr) if f and there is None else None
            if hit:
                out[ast.unparse(n)] = hit
        return out

    def about_constant(self, rel, name) -> tuple:
        """Give the line of a constant, its value as in the code, its comment, and the constants in its value with theirs."""
        line, node, note = self.constants(rel)[name]
        value = lambda r, n: ast.unparse(self.constants(r)[n][1])
        return line, value(rel, name), note, [[text, value(*hit)] for text, hit in self.named_constants(rel, node).items()]

    def hover(self, rel, q, *nodes) -> dict:
        """Map the names in a piece of code to the keys of their hover texts, project functions first."""
        out, own = {}, self.scope_of(rel, q)[0]
        for node in nodes:
            out |= {text: f"const:{r}::{n}" for text, (r, n) in self.named_constants(rel, node, own).items()}
            out |= self.library(rel, q, node)
            for r, f in self.targets(rel, q, node):
                last = f.split(".")[-1]
                for n in ast.walk(node):
                    if (isinstance(n, ast.Attribute) and n.attr == last and isinstance(n.value, ast.Name)) or \
                            (isinstance(n, ast.Name) and (n.id == last or self.uses[rel].get(n.id) == (r, f))):
                        out[ast.unparse(n)] = f"{r}::{f}"
        return out

    def steps(self, rel, q, link, hover) -> list:
        """Build the steps of one function, the first box holds name, inputs and the declared return type."""
        it = self.functions(rel)[q]
        f = Flow(self.text[rel], lambda node: [link(*t) for t in self.targets(rel, q, node)], hover)
        steps = f.seq(it.node.body)
        for b in boxes(steps):
            if b.link.startswith("def:"):
                b.tip = f"{rel}::{q}.{b.link[4:]}"
                b.link = link(rel, f"{q}.{b.link[4:]}")
        inputs = {t: k for t, k in hover(it.node.args).items() if k.startswith("const:")}
        steps = [Box("start", fold(it.head, 60), tip=f"{rel}::{q}", names=inputs), *steps]
        if not isinstance(it.node.body[-1], (ast.Return, ast.Raise)):
            steps.append(Box("end", ["end of function"]))
        return steps

    def statements(self, rel, q) -> list:
        """List the line of every statement of a function."""
        return statements(self.functions(rel)[q].node)[1]


def aliases(tree) -> dict:
    """Map the names imported anywhere below a node to the full name of what they stand for."""
    out = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out |= {a.asname or a.name.split(".")[0]: a.name if a.asname else a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            out |= {a.asname or a.name: f"{n.module}.{a.name}" for a in n.names}
    return out


def own_and_class_names(tree):
    """Yield every name that is set at the top level of a file, also inside an if, a loop or a try."""
    todo = list(tree.body)
    while todo:
        n = todo.pop()
        if isinstance(n, (*SCOPE, ast.Lambda)):
            continue
        if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
            yield n
        todo += ast.iter_child_nodes(n)


def comments(text):
    """Give a function that finds the comment of a statement: behind its first or last line, else in the lines right above it."""
    rows, code = {}, text.split("\n")
    try:
        for t in tokenize.generate_tokens(io.StringIO(text).readline):
            if t.type == tokenize.COMMENT:
                rows[t.start[0]] = (t.string.strip("# ").strip(), not code[t.start[0] - 1][:t.start[1]].strip())      # text, alone on its line
    except (tokenize.TokenError, SyntaxError):
        pass

    def of(first, last) -> str:
        """Read the comment of the statement in these lines."""
        for k in (first, last):
            if k in rows and not rows[k][1]:
                return rows[k][0]
        out, k = [], first - 1
        while k in rows and rows[k][1]:
            out.insert(0, rows[k][0])
            k -= 1
        return "" if any(re.search(r"[-=]{4}", x) for x in out) else " ".join(out)           # a line of dashes is a heading
    return of


def statements(func) -> tuple[dict, list]:
    """Map every line inside a function to the first line of its statement, and list the first lines."""
    out, starts = {}, []

    def visit(body):
        """Go through a list of statements and those inside them."""
        for n in body:
            if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                continue
            starts.append(n.lineno)
            for k in range(n.lineno, n.end_lineno + 1):
                out[k] = n.lineno
            if not isinstance(n, SCOPE):
                for p in ("body", "orelse", "finalbody"):
                    visit(getattr(n, p, []))
                for h in getattr(n, "handlers", []):
                    starts.append(h.lineno)
                    visit(h.body)
                for c in getattr(n, "cases", []):
                    visit(c.body)
    visit(func.body)
    return out, starts


def own_nodes(func):
    """Yield the statements of a function without those of functions inside it."""
    todo = list(func.body)
    while todo:
        n = todo.pop(0)
        if isinstance(n, SCOPE):
            continue
        parts = list(ast.iter_child_nodes(n))
        if any(isinstance(c, (ast.stmt, ast.excepthandler, ast.match_case)) for c in parts):
            todo += parts
        else:
            yield n


def boxes(steps):
    """Yield every box of a step tree."""
    for e in steps:
        if isinstance(e, Box):
            yield e
        else:
            yield e.test if hasattr(e, "test") else e.head
            for p in ("body", "yes", "no"):
                yield from boxes(getattr(e, p, []))
