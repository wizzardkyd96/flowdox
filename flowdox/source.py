"""Reads Python files as text: files, imports, functions, docstring one-liners and calls. Runs none of it.

Why:
    ast gives functions, parameters and docstrings: https://docs.python.org/3/library/ast.html
    symtable (the compiler's own tables) says which function a name refers to, so a local variable that has the name
    of a function is not taken for a call: https://docs.python.org/3/library/symtable.html
    One-line docstring summary, blank line, then the details: PEP 257, https://peps.python.org/pep-0257/

Limits: scripts started by name (subprocess), saved files and names built while the program runs are not seen.
"""
import ast
import symtable
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass
class Item:
    """One function or class: name in the file, short name, line, its first line of code, kind and syntax node."""
    q: str
    name: str
    line: int
    head: str
    is_class: bool
    node: object
    static: bool = False
    weak: bool = False

    @property
    def args(self) -> str:
        """Give the brackets with the inputs, and the declared return type of a Python function."""
        return "" if self.is_class else self.head[self.head.find("("):]


FUNC = (ast.FunctionDef, ast.AsyncFunctionDef)
SCOPE = (*FUNC, ast.ClassDef)
INLINE = {"lambda", "genexpr", "listcomp", "setcomp", "dictcomp"}      # scopes that belong to the function around them


class Repo:
    """The Python files of one git repository and the imports between them."""

    def __init__(self, root: Path, files: list):
        """Parse the given Python files."""
        self.root = root
        self.text, self.tree, self.problems = {}, {}, []
        for rel in files:
            text = (self.root / rel).read_text(encoding="utf-8-sig", errors="replace")
            try:
                self.tree[rel], self.text[rel] = ast.parse(text), text
            except (SyntaxError, ValueError) as e:
                self.problems.append((rel, getattr(e, "lineno", 1) or 1, f"not readable as Python: {e}"))
        self.uses = {rel: self.imports(rel) for rel in self.tree}

    @lru_cache(maxsize=None)
    def find(self, module: str, folder: str) -> str | None:
        """Find the file of a module: first upwards from the importing folder, then anywhere if only one fits."""
        name = module.replace(".", "/")
        tails = (f"{name}.py", f"{name}/__init__.py")
        parts = folder.split("/") if folder else []
        for k in range(len(parts), -1, -1):
            for tail in tails:
                rel = "/".join([*parts[:k], tail])
                if rel in self.tree:
                    return rel
        if module.split(".")[0] in sys.stdlib_module_names:
            return None
        hits = [r for r in self.tree if any(r.endswith("/" + t) for t in tails)]
        return hits[0] if len(hits) == 1 else None

    def imports(self, rel: str) -> dict:
        """Map each name imported from the project to (file, original name or None for a whole module)."""
        folder, out = rel.rpartition("/")[0], {}
        for n in ast.walk(self.tree[rel]):
            if isinstance(n, ast.Import):
                for a in n.names:
                    f = self.find(a.name, folder)
                    if f:
                        out[a.asname or a.name.split(".")[0]] = (f, None)
            elif isinstance(n, ast.ImportFrom):
                base = "/".join(folder.split("/")[:len(folder.split("/")) - n.level + 1]) if n.level else folder
                for a in n.names:
                    whole = ".".join(x for x in (n.module, a.name) if x)
                    f = self.find(whole, base)
                    if f and not f.endswith("__init__.py"):
                        out[a.asname or a.name] = (f, None)
                    elif n.module and (f := self.find(n.module, base)):
                        out[a.asname or a.name] = (f, a.name)
        return {k: v for k, v in out.items() if v[0] != rel}

    @lru_cache(maxsize=None)
    def taken(self, rel: str) -> dict[str, set]:
        """Map each project file that rel imports to the names rel takes from it."""
        out = {}
        for alias, (f, name) in self.uses[rel].items():
            names = {name} if name else {n.attr for n in ast.walk(self.tree[rel]) if isinstance(n, ast.Attribute)
                                         and isinstance(n.value, ast.Name) and n.value.id == alias}
            out.setdefault(f, set()).update(names)
        return out


def scope(nodes):
    """Yield the nodes of one scope, also inside if / try / with, but not inside functions or classes."""
    for n in nodes:
        yield n
        if not isinstance(n, SCOPE):
            yield from scope(ast.iter_child_nodes(n))


def items(body, prefix="", depth=0):
    """Yield (qualified name, node, depth) for every function and class in file order."""
    for n in scope(body):
        if isinstance(n, SCOPE):
            yield prefix + n.name, n, depth
            yield from items(n.body, f"{prefix}{n.name}.", depth + 1)


def one_liner(node) -> tuple[str, str]:
    """Give the one-line description and its state: written, too long or missing."""
    doc = ast.get_docstring(node)
    if doc and doc.strip():
        first = doc.strip().split("\n\n")[0].strip().split("\n")
        return first[0].strip(), "written" if len(first) == 1 else "written, first sentence not on one line"
    return "", "missing"


def calls(rel: str, text: str, tree: ast.Module, uses: dict) -> dict[str, dict]:
    """Find for every function the functions of this file and the imported project names it refers to."""
    nodes = list(items(tree.body))
    names = {q for q, _, _ in nodes}
    out = {q: {"own": set(), "ext": set()} for q in names}

    def add(q, name, target):
        """Note that function q uses another function of the same file."""
        if target in names and target != q:
            out[q]["own"].add(target)

    def refer(q, table, chain):
        """Find out what every name in a function stands for."""
        for s in table.get_symbols():
            if not s.is_referenced():
                continue
            name = s.get_name()
            if s.is_global():
                add(q, name, name)
                if name in uses:
                    out[q]["ext"].add(name)
            elif s.is_imported() and name in uses:
                out[q]["ext"].add(name)
            else:                                            # defined in this function or in one around it
                for parent in chain:
                    if f"{parent}.{name}" in names and (s.is_free() or parent == q):
                        add(q, name, f"{parent}.{name}")
                        break
        for child in table.get_children():
            if child.get_name() in INLINE:
                refer(q, child, chain)

    def visit(table, prefix):
        """Go through all functions of a file, also those inside others."""
        for child in table.get_children():
            if child.get_name() in INLINE:
                visit(child, prefix)
                continue
            q = prefix + child.get_name()
            if q in out:
                parts = q.split(".")
                refer(q, child, [".".join(parts[:k]) for k in range(len(parts), 0, -1)])
            visit(child, q + ".")

    visit(symtable.symtable(text, rel, "exec"), "")
    for q, n, _ in nodes:                                    # self.method inside a class
        cls = q.rpartition(".")[0]
        if isinstance(n, FUNC) and cls:
            for m in ast.walk(n):
                if isinstance(m, ast.Attribute) and isinstance(m.value, ast.Name) and m.value.id in ("self", "cls"):
                    add(q, m.attr, f"{cls}.{m.attr}")
    return out
