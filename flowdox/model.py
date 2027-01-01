"""Joins the levels: reads the settings, picks the reader of each language, and finds the end scripts."""
import functools
import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from urllib.parse import quote

from .c_reader import CReader, available
from .dataflow import DataFlow
from .flow import fold
from .library import lookup
from .pipeline import MAX_FILES
from .py_reader import PyReader
from .tree import NOTE, Node

MAX_VALUE = 400                                            # longest value of a constant in a hover text, in characters


def is_gcc(name: str) -> bool:
    """Say whether a compiler is really GCC. On a Mac, the command gcc starts Apple's Clang, which can not write the graph."""
    try:
        r = subprocess.run([name, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return not r.returncode and "clang" not in (r.stdout + r.stderr).lower()


def tracked(root: Path) -> list:
    """List the files git knows or would add, sorted, without virtual environments.

    A folder with a pyvenv.cfg is a virtual environment (https://docs.python.org/3/library/venv.html). Python writes a
    .gitignore into it only from 3.13 on, so with 3.12 git would list every installed package as a file of the project.
    """
    r = subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=off", "ls-files", "-co", "--exclude-standard"],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise SystemExit(f"{root} is not in a git repository ({r.stderr.strip()})")
    names = [f for f in r.stdout.split("\n") if f]
    venvs = tuple(f.removesuffix("pyvenv.cfg") for f in names if f.endswith("/pyvenv.cfg"))
    return sorted({f for f in names if not f.startswith(venvs) and (root / f).is_file()})


def letters(n: int) -> str:
    """Count A, B, ... Z, AA, AB."""
    out = ""
    while n >= 0:
        out, n = chr(65 + n % 26) + out, n // 26 - 1
    return out


class Project:
    """One repository with its settings."""

    def __init__(self, config, **more):
        """Take a settings file or a dict of settings, and read the repository."""
        c = dict(config) if isinstance(config, dict) else tomllib.loads(Path(config).read_text(encoding="utf-8"))
        c |= more
        base = Path.cwd() if isinstance(config, dict) else Path(config).resolve().parent
        self.root = (base / c["root"]).resolve()                       # an absolute root stays as it is
        self.folders, self.vendor = tuple(c.get("folders") or [""]), tuple(c.get("vendor", ()))
        self.not_users = tuple(c.get("not_users", ()))
        editor = c.get("editor") or {}                                 # links to a line of the code, with {path} or {file}, and {line}
        self.editors = {"editor": editor} if isinstance(editor, str) else dict(editor)      # name -> link, the first one opens with a click on a box
        self.editor = next(iter(self.editors.values()), "")
        self.max_files = c.get("max_files", MAX_FILES)
        if type(self.max_files) is not int or self.max_files < 1:
            raise SystemExit("max_files in the settings has to be a whole number from 1 on")
        files, self.readers, self.reader, self.problems = tracked(self.root), [], {}, []
        for cls in (PyReader, CReader):
            mine = [f for f in files if f.endswith(cls.suffixes)]
            if not mine or (cls is CReader and not any(f.startswith(self.folders) for f in mine)):
                continue
            if cls is CReader and not available():
                self.problems.append((next(f for f in mine if f.startswith(self.folders)), 1, f"{len(mine)} C files not read, install the parser: pip install tree-sitter tree-sitter-c"))
                continue
            r = cls(self.root, [f for f in mine if cls is CReader or not f.startswith(self.vendor or ("\0",))], self.vendor)
            self.readers.append(r)
            self.reader |= {f: r for f in (r.items if cls is CReader else r.tree)}
            self.problems += r.problems
        self.all = [f for r in self.readers for f in r.files]
        inside = [f for f in self.all if f.startswith(self.folders)]
        self.scripts = [f for f in inside if not f.endswith("__init__.py")]
        self.listed = bool(c.get("script"))                             # else every file with functions gets a page by itself
        self.review = {r["path"]: dict(r) for r in c["script"]} if c.get("script") else self.auto(inside)
        gone = [f for f in self.review if f not in self.reader]
        if gone:
            raise SystemExit("in the settings but not readable or not in the repository: " + ", ".join(gone))
        self.names = {s: next((s[len(p):] for p in self.folders if p and s.startswith(p)), s) for s in self.reader}
        f = None if isinstance(config, dict) else Path(config).with_name(c.get("assumed", "assumed.json"))
        self.assumed = json.loads(f.read_text(encoding="utf-8")) if f and f.exists() else {}
        self.python, self.sites, self.offline = c.get("python") or self.find_python(), c.get("docs", {}), c.get("offline", False)
        # for the checks of C: options for both compilers, more for one of them, and the path of GCC
        self.c_options, self.clang_options, self.compiler = c.get("c_options", []), c.get("clang_options", []), c.get("gcc") or shutil.which("gcc") or ""
        self.dataflow = DataFlow(self, c["dataflow"]) if c.get("dataflow") else None      # only with settings
        self.verdict = {}                                              # (file, function) -> how its steps were checked
        self.libs, self.used = {}, set()                               # used: keys of the hover texts the page needs

    @functools.cached_property
    def gcc(self) -> str:
        """Find a real GCC: the named one or gcc, else one with its version in the name, such as gcc-16 from Homebrew."""
        others = (shutil.which(f"gcc-{n}") for n in range(40, 8, -1))
        return next((g for g in (self.compiler, *others) if g and is_gcc(g)), "")

    def find_python(self) -> str:
        """Find the virtual environment of the repository, its libraries describe their own functions."""
        for f in (".venv/Scripts/python.exe", ".venv/bin/python", "venv/Scripts/python.exe", "venv/bin/python"):
            if (self.root / f).exists():
                return str(self.root / f)
        return ""

    def auto(self, files) -> dict:
        """Give every file with functions a review ID: one letter per folder, numbered inside."""
        out, groups = {}, {}
        for f in files:
            if self.reader[f].functions(f) or (f.endswith(".py") and not f.endswith("__init__.py") and self.reader[f].text[f].strip()):
                groups.setdefault(f.rpartition("/")[0] or ".", []).append(f)
        for i, (folder, fs) in enumerate(sorted(groups.items())):
            for k, f in enumerate(fs, 1):
                out[f] = {"id": f"{letters(i)}{k}", "group": f"{letters(i)} {folder if folder not in ('', '.') else self.root.name}", "path": f}
        return out

    def is_user(self, rel) -> bool:
        """Say whether a script counts as a user (tests, tools and old scripts do not)."""
        return not any(x in "/" + rel for x in self.not_users)

    def taken(self, rel) -> dict:
        """Map each file that rel uses to the names it takes from it."""
        return self.reader[rel].taken(rel)

    def partner(self, f) -> str:
        """Give the C file that belongs to a header of the project, empty when there is none."""
        c = self.reader[f].partner(f) if f.endswith(".h") else ""
        return c if c in self.reader and not c.startswith(self.vendor or ("\0",)) else ""

    def ends(self) -> tuple[list, list]:
        """List the end scripts, and the tools and old scripts nothing uses."""
        used = {g for s in self.all if self.is_user(s) for g in self.taken(s)}
        free = [s for s in self.scripts if s not in used and not s.endswith(".h")]
        return [s for s in free if self.is_user(s)], [s for s in free if not self.is_user(s)]

    def functions(self, rel) -> dict:
        """Map the name of every function and class of a script to its description."""
        return self.reader[rel].functions(rel)

    def every(self):
        """Yield every function of the reviewed scripts, without classes."""
        for rel in self.review:
            for q, it in self.functions(rel).items():
                if not it.is_class:
                    yield rel, q, it

    def load_libs(self):
        """Look up every library function the reviewed scripts use, once, and remember where it is used."""
        self.where = {}
        for rel, q, it in self.every():
            for full in self.reader[rel].library(rel, q).values():
                self.where.setdefault(full, []).append((rel, it.line, q))
        local = {n for n, uses in self.where.items() if self.is_local(n.split(".")[0], uses)}   # never ask for project modules, that would import them
        self.libs = lookup(set(self.where) - local, self.python, self.sites, self.offline)
        self.local = sorted(local)

    def is_local(self, root, uses) -> bool:
        """Say whether an imported name is a module of the repository: in its main folder, in src or next to a file that uses it."""
        if root in sys.stdlib_module_names:
            return False
        places = {"", "src/", *self.folders, *(rel.rpartition("/")[0] + "/" for rel, _, _ in uses if "/" in rel)}
        return any(f"{d}{root}.py" in self.reader or f"{d}{root}/__init__.py" in self.reader for d in places)

    def hover(self, rel, q, *nodes) -> dict:
        """Map the names in a piece of code to the keys of their hover texts, only those that have one."""
        out = {t: k for t, k in self.reader[rel].hover(rel, q, *nodes).items() if "::" in k or k in self.libs}
        self.used |= set(out.values())
        return out

    def tip(self, key) -> list:
        """Give the hover text of a key: name, one-liner, where the line comes from, address."""
        if key.startswith("const:"):
            return self.constant_tip(*key[6:].split("::"))
        if key in self.libs:
            e = self.libs[key]
            return [re.sub(r"^(builtins|c)\.", "", key) + "()", e.text or "no description in the library", "library", e.url]
        rel, _, q = key.partition("::")
        text, state = self.line(rel, q or None)
        name = rel.split("/")[-1] + (f"  {q}" + ("" if self.functions(rel)[q].is_class else "()") if q else "")
        return [name, text or "no description", state if rel in self.review else f"{state}, no page: {'not in the settings' if self.listed else 'no functions in it'}", self.link(rel, q or None)]

    def constant_tip(self, rel, name) -> list:
        """Give the hover text of a constant: value as in the code, comment, place, the constants it is made from."""
        line, value, note, parts = self.reader[rel].about_constant(rel, name)
        cut = lambda t: t if len(t) <= MAX_VALUE else t[:MAX_VALUE] + " ..."
        short = len(value) <= 60
        rows = [] if short else [["Value", [["", cut(value)]]]]
        rows += [["Made from", [[n, cut(v)] for n, v in parts]]] if parts else []
        return [f"{name} = {value}" if short else name, note, f"{rel.split('/')[-1]}, line {line}", self.source_link(rel, line) or self.link(rel), rows]

    def source_link(self, rel, line="{line}", to=None) -> str:
        """Link to a line of the code, as the setting editor says, or as the text to says. Empty without the setting."""
        web = lambda x: quote(str(x).replace("\\", "/"), safe="/:")
        return (self.editor if to is None else to).replace("{path}", web(self.root / rel)).replace("{file}", web(rel)).replace("{line}", str(line))

    def pageless(self) -> dict:
        """Map the scripts of the folders that a script with a page uses, but that have no page themselves, to their users."""
        out = {}
        for user in self.review if self.listed else ():
            for f in self.taken(user):
                if f not in self.review and f.startswith(self.folders):
                    out.setdefault(f, []).append(user)
        return out

    def link(self, rel, q=None) -> str:
        """Give the page address of a script or function, empty when it is not on the page."""
        if rel not in self.review:
            return ""
        if q and self.functions(rel)[q].is_class:                      # a class has no page of its own
            q = None
        return f"#{self.review[rel]['id']}" + (f":{q}" if q else "")

    def line(self, rel, q=None) -> tuple[str, str]:
        """Give the one-liner and its state."""
        text, state = self.reader[rel].doc(rel, q)
        key = f"{rel}::{q}" if q else rel
        return (self.assumed[key], "assumed") if state == "missing" and self.assumed.get(key) else (text, state)

    def flow(self, rel, q) -> list:
        """Build the steps of one function."""
        self.used.add(f"{rel}::{q}")
        self.used |= {f"{rel}::{k}" for k in self.functions(rel) if k.startswith(q + ".")}
        return self.reader[rel].steps(rel, q, self.link, lambda *n: self.hover(rel, q, *n))

    def roots(self, rel) -> list[Node]:
        """Build the call trees of a script: functions nobody in the script calls are on top."""
        funcs, kids = self.functions(rel), self.reader[rel].kids(rel)
        called = {t[1] for q in kids for t in kids[q] if t[0] == rel}
        users = {}
        for s in self.all:
            for name in self.taken(s).get(rel, ()) if s != rel else ():
                users.setdefault(name, []).append(s)
        seen = set()

        def node(r, q):
            """Make the box of one function, with its description and its calls below it."""
            _, state = self.line(r, q)
            self.used.add(f"{r}::{q}")
            title = f"class {q}" if self.functions(r)[q].is_class else q + "()"
            if r != rel:
                return Node(f"{r}::{q}", "other", title, [f"in {r.split('/')[-1]}"], state, self.link(r, q))
            if q in seen:
                return Node(f"{r}::{q}", "again", title, ["(drawn above)"], "written", self.link(r, q))
            seen.add(q)
            return Node(f"{r}::{q}", "call", title, [], state, self.link(r, q), [node(*t) for t in kids.get(q, [])])
        out = []
        for q in [*(q for q in funcs if q not in called), *funcs]:         # the second pass catches circles
            if q not in seen:
                n = node(rel, q)
                if q in users:
                    who = sorted(users[q])
                    n = Node(f"users::{q}", "users", f"Used by {len(who)} script{'s' * (len(who) > 1)}",
                             fold(", ".join(s.split("/")[-1] for s in who), NOTE), kids=[n])
                out.append(n)
        return out
