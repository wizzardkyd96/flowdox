"""Reads C files: functions, comments, includes, calls and steps. Compiles nothing.

Why:
    tree-sitter reads C without compiling it, also when headers are missing: https://github.com/tree-sitter/tree-sitter-c
    Macros that only stand for attributes or qualifiers (__weak, __packed, static inline names) confuse it, so they are
    blanked before reading. They are found in the #define lines of the repository itself.
    A header and the source file with the same name are one module, so an include of kettle.h is a use of kettle.c
    (interface header convention, https://help.klocwork.com/2024/en-us/reference/cwarn.incl.no_interface.htm).
    The one-liner is the @brief of the comment right above a function, or its first paragraph (Doxygen style,
    https://www.doxygen.nl/manual/docblocks.html). Without one, the comment at the declaration in a header counts.

Limits: calls through function pointers are not seen. A call in a macro counts for every function that uses the macro. #if parts are drawn as conditions,
    all variants are read.
"""
import re
from functools import lru_cache
from pathlib import Path

from .flow import BOX_CHARS, IF_CHARS, Box, Builder, If, Loop, fold
from .source import Item

FILE_CALLS = {"fopen", "fclose", "fread", "fwrite", "fgets", "fputs", "fprintf", "fscanf"}
QUALIFIER = re.compile(r"(__attribute__\s*\(.*\)|__attribute|volatile|const|static|inline|extern|register|__inline(__)?|__forceinline|__weak|__packed"
                       r"|__declspec\s*\(.*\)|_Pragma\s*\(\s*\"[^\"]*\"\s*\)|\s)+")
WEAK = re.compile(r"\b(__weak|__WEAK)\b|\(\s*\(?\s*weak")
CONDITION = ("preproc_if", "preproc_ifdef", "preproc_elif", "preproc_elifdef", "preproc_else")
BANNER = re.compile(r"[=\-*#~_/]{4,}")
COMMAND = re.compile(r"^[@\\](\w+)\s*(.*)$")


def available() -> bool:
    """Say whether the C parser is installed."""
    try:
        import tree_sitter, tree_sitter_c  # noqa: F401, E401
    except ImportError:
        return False
    return True


def comment_lines(text: str) -> list[str]:
    """Take the comment signs off a comment."""
    out = []
    for x in text.replace("\r", "").split("\n"):
        x = re.sub(r"^\s*(/\*+[!<]*|//+[!<]*|\*+(?!/))?\s?", "", x)
        out.append(re.sub(r"\s*\*+/\s*$", "", x).strip())
    while out and not out[0]:
        out.pop(0)
    while out and not out[-1]:
        out.pop()
    return out


def one_liner(text: str) -> tuple[str, str]:
    """Give the first line of a comment and whether it stands alone."""
    lines = [x for x in comment_lines(text) if not (BANNER.search(x) and not re.search(r"\w", BANNER.sub("", x)))]
    start = next((i for i, x in enumerate(lines) if (m := COMMAND.match(x)) and m[1] == "brief"), None)
    if start is not None:
        lines = [COMMAND.match(lines[start])[2], *lines[start + 1:]]
    else:
        while lines and (not lines[0] or COMMAND.match(lines[0])):
            lines.pop(0)
    part = []
    for x in lines:
        if not x or COMMAND.match(x):
            if part:
                break
            continue
        part.append(x.lstrip(": "))
    if not part or not re.search(r"[A-Za-z]{2}", part[0]):
        return "", "missing"
    return part[0], "written" if len(part) == 1 else "written, first sentence not on one line"


class CReader(Builder):
    """The C files of one repository."""

    name, suffixes = "C", (".c", ".h")

    def __init__(self, root: Path, files: list, vendor: tuple):
        """Read and parse the files outside the vendor folders, vendor files are only searched when a name is needed."""
        import tree_sitter
        import tree_sitter_c
        self.parser = tree_sitter.Parser(tree_sitter.Language(tree_sitter_c.language()))
        self.root, self.vendor = root, [f for f in files if f.startswith(vendor)] if vendor else []
        self.files = [f for f in files if f not in set(self.vendor)]
        raw = {f: self.load(f) for f in self.files}
        self.blank, self.macros, self.bodies, self.raw = set(), {}, {}, raw
        for f, text in raw.items():
            self.defines(f, text)
        self.vendor_text = {f: self.load(f) for f in self.vendor}
        for f, text in self.vendor_text.items():
            self.defines(f, text)
        for m in ("__weak", "__WEAK", "__packed", "__PACKED", "__IO", "__STATIC_INLINE", "__STATIC_FORCEINLINE", "__INLINE"):
            self.blank.add(m)
        self.src, self.tree, self.items, self.problems = {}, {}, {}, []
        self.defs, self.decls, self.hidden, self.within, self.vars = {}, {}, {}, {}, {}
        for f in self.files:
            self.read(f, raw[f])
        self.by_name = {}
        for f in self.files:
            self.by_name.setdefault(f.split("/")[-1], []).append(f)
        wanted = {n for f in self.files for q in self.items[f] for n in self.words(f, q)} - set(self.defs)
        self.read_vendor(wanted)
        self.uses = {f: self.includes(f) for f in self.files}

    # ------------------------------------------------------------------ reading
    def load(self, f) -> str:
        """Read a file, the last line always ends with a line break because the parser needs it after #endif."""
        return (self.root / f).read_bytes().decode("utf-8-sig", errors="replace").replace("\r\n", "\n") + "\n"

    def defines(self, f, text):
        """Collect the macros of a file, and those that only stand for attributes or qualifiers."""
        for m in re.finditer(r"^[ \t]*#[ \t]*define[ \t]+(\w+)(\([^)\n]*\))?[ \t]*((?:.*\\\n)*.*)$", text, re.M):
            name, args, body = m[1], m[2], re.sub(r"/\*.*?\*/|//.*", "", m[3], flags=re.S).strip()
            self.macros.setdefault(name, (f, m.start()))
            if args is not None or "(" in body:
                self.bodies.setdefault(name, []).append(body)
            if body and QUALIFIER.fullmatch(body) and (not args or "__attribute__" in body or "_Pragma" in body):
                self.blank.add(name)

    def clean(self, text: str) -> bytes:
        """Blank attribute macros and __attribute__((...)) outside of # lines, all positions stay the same."""
        keep = lambda m: re.sub(r"[^\n]", " ", m[0])
        names = {w for w in re.findall(r"\b\w+\b", text)} & self.blank
        if names:
            pat = re.compile(r"^[ \t]*#.*$|\b(?:" + "|".join(map(re.escape, sorted(names, key=len, reverse=True))) + r")\b(?:[ \t]*\((?:[^()\n]|\([^()\n]*\))*\))?", re.M)
            text = pat.sub(lambda m: m[0] if m[0].lstrip().startswith("#") else
                           keep(m) if "(" not in m[0] or self.is_call_like(m[0]) else re.sub(r"^\w+", lambda k: " " * len(k[0]), m[0]), text)
        text = re.sub(r"\b__ASM\b", "__asm", text)                      # CMSIS name of the keyword, same length
        text = re.sub(r"\b__attribute__\s*\(\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)\)", keep, text)
        return text.encode("utf-8")

    def open_else(self, f, text: str) -> str:
        """Blank the #if and #endif lines around an "else if", which is no complete C between them. The condition is kept for the box."""
        lines, stack, self.hidden[f], self.within[f] = text.split("\n"), [], {}, {}
        for i, x in enumerate(lines):
            m = re.match(r"\s*#\s*(if|ifdef|ifndef|elif|else|endif)\b", x)
            if not m:
                continue
            if m[1].startswith("if"):
                stack.append([i, False])
            elif m[1] != "endif" and stack:
                stack[-1][1] = True                                   # has a second part, stays as it is
            elif stack:
                a, parts = stack.pop()
                inside = re.sub(r"/\*.*?\*/|//[^\n]*", lambda c: re.sub(r"[^\n]", " ", c[0]), "\n".join(lines[a + 1:i]), flags=re.S)
                head = re.match(r"\s*(\}\s*)?else\s+if\b", inside)
                rest = [(m.start(), m[1]) for m in re.finditer(r"\belse\b\s*(if\b)?", inside[head.end():])
                        if inside[:head.end() + m.start()].count("{") == inside[:head.end() + m.start()].count("}") + bool(head[1]) * -1] if head else []
                if head and not parts and all(kind for _, kind in rest):       # a plain else in it could not be labelled
                    for k in [head.end(), *(head.end() + s + inside[head.end() + s:].index("if") for s, _ in rest)]:
                        self.within[f][a + 1 + inside[:k].count("\n")] = lines[a].strip()
                    self.hidden[f][a + 1 + inside[:head.end()].count("\n")] = lines[a].strip()
                    lines[a], lines[i] = " " * len(lines[a].encode()), " " * len(x.encode())
        return "\n".join(lines)

    def is_call_like(self, use: str) -> bool:
        """Say whether a blanked macro takes arguments, so that its brackets belong to it."""
        f, at = self.macros.get(use.split("(")[0].strip(), ("", 0))
        text = self.raw.get(f) or getattr(self, "vendor_text", {}).get(f, "")
        return bool(re.match(r"\s*#[ \t]*define[ \t]+\w+\(", text[at:at + 300]))

    def read(self, f, text):
        """Parse one file and list its functions and declarations."""
        self.src[f] = data = self.clean(self.open_else(f, text))
        self.tree[f] = tree = self.parser.parse(data)
        self.items[f], self.decls[f], self.vars[f] = {}, {}, set()
        lines = text.split("\n")
        for n in walk(tree.root_node, stop=("compound_statement",)):
            if n.type == "function_definition":
                name = self.func_name(n)
                body = n.child_by_field_name("body")
                if not name or body is None or body.type != "compound_statement":
                    continue
                q, k = name, 2
                while q in self.items[f]:                              # the same function in another #if part
                    q, k = f"{name} ({k})", k + 1
                head = data[n.start_byte:body.start_byte].decode("utf-8", "replace")
                it = Item(q, name, n.start_point.row + 1, " ".join(head.split()), False, n)
                it.static = bool(re.search(r"\bstatic\b", head))
                row = n.start_point.row
                it.weak = bool(WEAK.search("\n".join(lines[max(0, row - 1):body.start_point.row + 1])))
                self.items[f][q] = it
                self.defs.setdefault(name, []).append((f, q))
                for e in walk(n):
                    if e.type == "ERROR" or e.is_missing or (e.type == "function_definition" and e != n):   # else after #endif looks like one
                        self.problems.append((f, e.start_point.row + 1, f"{q}: not readable as C: {text_of(data, e)[:60] or 'missing ' + e.type}"))
                        break
            elif n.type == "declaration":
                name = self.func_name(n)
                if name:
                    self.decls[f].setdefault(name, n)
                else:
                    self.vars[f] |= {innermost(c) for c in n.children_by_field_name("declarator")}

    def func_name(self, n) -> str:
        """Give the name of a function definition or declaration, empty for variables."""
        d = n.child_by_field_name("declarator")
        while d is not None and d.type in ("pointer_declarator", "parenthesized_declarator", "attributed_declarator"):
            d = d.child_by_field_name("declarator") or next((c for c in d.children if c.type.endswith("declarator")), None)
        if d is None or d.type != "function_declarator":
            return ""
        d = d.child_by_field_name("declarator")
        return d.text.decode() if d is not None and d.type == "identifier" else ""

    def read_vendor(self, wanted):
        """Parse only the vendor files that define or declare a function the own code calls."""
        if not wanted:
            return
        head = re.compile(r"^\w[^\n;={}#]*?\b(\w+)[ \t]*\(", re.M)
        for f, text in self.vendor_text.items():
            if any(m[1] in wanted for m in head.finditer(text)):
                self.read(f, text)
        self.problems = [p for p in self.problems if p[0] in set(self.files)]

    # ------------------------------------------------------------------ links between files
    def includes(self, f) -> dict:
        """Map every include that is a file of the repository to that file."""
        out = {}
        for m in re.finditer(r'^[ \t]*#[ \t]*include[ \t]*["<]([^">\n]+)[">]', self.raw[f], re.M):
            path = str(Path(f).parent / m[1]).replace("\\", "/")
            parts = []
            for x in path.split("/"):
                if x == ".." and parts:
                    parts.pop()
                elif x != ".":
                    parts.append(x)
            here = "/".join(parts)
            hits = [here] if here in self.raw else [g for g in self.by_name.get(m[1].split("/")[-1], []) if ("/" + g).endswith("/" + m[1].lstrip("./"))]
            if hits:
                out[m[1]] = max(hits, key=lambda g: (common(f, g), g))
        return out

    @lru_cache(maxsize=None)
    def partner(self, f) -> str:
        """Give the source file that belongs to a header, empty when there is none."""
        if not f.endswith(".h"):
            return ""
        hits = self.by_name.get(f.split("/")[-1][:-2] + ".c", [])
        return max(hits, key=lambda g: (common(f, g), g)) if hits else ""

    @lru_cache(maxsize=None)
    def taken(self, f) -> dict:
        """Map each file that f includes or calls into to the functions f takes from it."""
        out = {}
        for h in set(self.uses.get(f, {}).values()):
            c = self.partner(h)
            out.setdefault(c if c and c != f and f.endswith(".c") else h, set())
        for q in self.items[f] if f in self.uses else ():
            for g, name in self.refs(f, q):
                if g != f and g in self.uses:
                    out.setdefault(g, set()).add(name)
        out.pop(f, None)
        return out

    # ------------------------------------------------------------------ functions
    def functions(self, f) -> dict:
        """Map the name of every function of a file to its description."""
        return self.items[f]

    def comment(self, f, n) -> str:
        """Give the comment right above a node, empty when there is none or it is only a section title."""
        while n.prev_sibling is None and n.parent is not None and n.parent.type == "ERROR":
            n = n.parent
        top, parts, p = n.start_point.row, [], n.prev_sibling
        while p is not None and p.type == "comment" and p.end_point.row >= top - 1:
            before = p.prev_sibling
            if before is not None and before.end_point.row == p.start_point.row and before.type != "comment" and before.end_point.column > 0:
                break                                                  # comment behind the code line above
            parts.insert(0, self.original(f, p))
            top, p = p.start_point.row, before
            if parts[0].startswith("/*"):
                break
        text = "\n".join(parts)
        return "" if BANNER.search(text.strip("/* \n")) and "@" not in text and "\n" not in text.strip() else text

    def original(self, f, n) -> str:
        """Give the text of a node."""
        return self.src[f][n.start_byte:n.end_byte].decode("utf-8", "replace")

    @lru_cache(maxsize=None)
    def full_doc(self, f, q=None) -> str:
        """Give the whole comment of a function or file."""
        if q:
            it = self.items[f][q]
            text = self.comment(f, it.node)
            if one_liner(text)[1] == "missing":
                for h in sorted((h for h in self.decls if it.name in self.decls[h] and not it.static), key=lambda h: (-common(f, h), h)):
                    other = self.comment(h, self.decls[h][it.name])
                    if one_liner(other)[1] != "missing":
                        return other
            return text
        for n in self.tree[f].root_node.children:
            if n.type != "comment":
                if n.type.startswith("preproc") and n.start_point.row < 60 and n.type in ("preproc_ifdef", "preproc_def", "preproc_call"):
                    inner = [c for c in n.children if c.type == "comment"][:1]
                    texts = [self.original(f, c) for c in inner]
                else:
                    break
            else:
                texts = [self.original(f, n)]
            for text in texts:
                if re.search(r"[@\\](file|brief)", text) or (n.type == "comment" and not re.search(r"SPDX|Copyright|licen[cs]e", text, re.I)):
                    if one_liner(text)[1] != "missing":
                        return text
        return ""

    def doc(self, f, q=None) -> tuple[str, str]:
        """Give the one-liner of a function or file and its state."""
        return one_liner(self.full_doc(f, q))

    def local(self, f, q) -> set:
        """List the names a function declares itself: parameters and variables."""
        out = set()
        for n in walk(self.items[f][q].node):
            if n.type in ("parameter_declaration", "declaration", "init_declarator", "pointer_declarator", "array_declarator"):
                d = innermost(n)
                if d:
                    out.add(d)
        return out

    def words(self, f, q) -> dict:
        """Map every name used in a function that is not its own variable to whether it is called."""
        return self.names_in(f, q, self.items[f][q].node.child_by_field_name("body"))

    def names_in(self, f, q, node) -> dict:
        """Map the free names below a node to whether they are called."""
        own, out = self._local(f, q), {}
        for n in walk(node):
            if n.type == "identifier":
                w = n.text.decode()
                if w not in own:
                    call = n.parent.type == "call_expression" and n.parent.child_by_field_name("function") == n
                    out[w] = out.get(w, False) or call
        return out

    @lru_cache(maxsize=None)
    def _local(self, f, q):
        """Remember the names that are declared inside a function."""
        return self.local(f, q)

    @lru_cache(maxsize=None)
    def resolve(self, f, name):
        """Find the function a name in file f means: same file first, then the repository, a weak one only as last choice."""
        hits = self.defs.get(name, [])
        same = [h for h in hits if h[0] == f]
        if same:
            return same[0]
        seen = [h for h in hits if not self.items[h[0]][h[1]].static or h[0].endswith(".h")]
        if not seen:
            return None
        mine = set(self.files)
        return max(seen, key=lambda h: (h[0] in mine, not self.items[h[0]][h[1]].weak, "template" not in h[1], common(f, h[0]), h))

    @lru_cache(maxsize=None)
    def in_macro(self, f, name, depth=3) -> list:
        """List the own functions that a macro calls, also through other macros."""
        out, mine = [], set(self.files)
        for body in self.bodies.get(name, []) if depth else []:
            for w in re.findall(r"\b[A-Za-z_]\w*(?=\s*\()", body):
                hit = self.resolve(f, w)
                out += [hit] if hit and hit[0] in mine else [] if hit or w == name else self.in_macro(f, w, depth - 1)
        return list(dict.fromkeys(out))

    def refs(self, f, q, node=None) -> list:
        """List the repository functions a function, or a part of it, refers to."""
        body = node if node is not None else self.items[f][q].node.child_by_field_name("body")
        out = []
        for w in self.names_in(f, q, body):
            hit = self.resolve(f, w)                                   # a macro of the same name wins, as in the compiler
            for h in self.in_macro(f, w) or ([hit] if hit else []):
                if h not in out:
                    out.append(h)
        return out

    def kids(self, f) -> dict:
        """Map every function to the functions it refers to, own code only."""
        mine = set(self.files)
        return {q: [t for t in self.refs(f, q) if t != (f, q) and t[0] in mine] for q in self.items[f]}

    def library(self, f, q) -> dict:
        """Map the called names that the repository does not define to their full library name."""
        return {w: f"c.{w}" for w, called in self.words(f, q).items() if called and w not in self.macros and w not in self.vars[f] and not self.resolve(f, w)}

    def hover(self, f, q, *nodes) -> dict:
        """Map the names in a piece of code to the keys of their hover texts."""
        out = {}
        for n in nodes:
            for w, called in self.names_in(f, q, n).items():
                hit = self.resolve(f, w)
                if hit:
                    out[w] = f"{hit[0]}::{hit[1]}"
                elif called and w not in self.macros:
                    out[w] = f"c.{w}"
        return out

    # ------------------------------------------------------------------ steps
    def steps(self, f, q, link, hover) -> list:
        """Build the steps of one function."""
        self.now = (f, q, link, hover)
        it = self.items[f][q]
        out = self.seq(it.node.child_by_field_name("body").named_children)
        if not ends(out):
            out.append(Box("end", ["end of function"]))
        return [Box("start", fold(it.head, 60), tip=f"{f}::{q}"), *out]

    def code(self, *nodes, width=BOX_CHARS, before="", after="") -> list[str]:
        """Give the source of nodes as box lines, without comments."""
        out = []
        for n in nodes:
            data = bytearray(self.src[self.now[0]][n.start_byte:n.end_byte])
            for c in walk(n):
                if c.type == "comment":
                    a, b = c.start_byte - n.start_byte, c.end_byte - n.start_byte
                    data[a:b] = re.sub(rb"[^\n]", b" ", bytes(data[a:b]))
            first, *rest = [x.rstrip() for x in data.decode("utf-8", "replace").split("\n")]
            rest = [x.replace("\t", "    ") for x in rest if x.strip()]
            pad = min((len(x) - len(x.lstrip()) for x in rest), default=0)
            lines = [first] + ["  " + " " * min(len(x) - len(x.lstrip()) - pad, 12) + x.lstrip() for x in rest]
            lines[0] = before + lines[0]
            lines[-1] += after
            out += [p for x in lines for p in fold(x, width)]
        return out

    def kind(self, *nodes) -> tuple[str, str]:
        """Say whether nodes call an own function, touch a file or neither, with the link of the first function."""
        f, q, link, _ = self.now
        mine = set(self.files)
        for n in nodes:
            for t in self.refs(f, q, n):
                if t[0] in mine and t != (f, q):
                    return "call", link(*t)
        for n in nodes:
            if FILE_CALLS & {w for w, c in self.names_in(f, q, n).items() if c}:
                return "file", ""
        return "step", ""

    def names(self, *nodes) -> dict:
        """Look up the hover texts of nodes."""
        return self.now[3](*nodes)

    def test(self, node, line) -> Box:
        """Make the diamond of a condition."""
        inner = node.named_children[0] if node.type == "parenthesized_expression" and node.named_child_count == 1 else node
        return Box("if", self.code(inner, width=IF_CHARS, after="?"), [line], self.kind(node)[1], self.names(node))

    def seq(self, nodes, loop="") -> list:
        """Turn a list of statements into boxes, conditions and loops."""
        out = []
        for n in nodes:
            at = n.start_point.row + 1
            kind = n.type
            if kind == "comment" or (kind == "expression_statement" and not n.named_children):
                continue
            if kind in ("compound_statement", "attributed_statement"):
                out += self.seq(n.named_children, loop)
            elif kind == "if_statement":
                no = n.child_by_field_name("alternative")
                only = self.within[self.now[0]].get(n.start_point.row)
                test = self.test(n.child_by_field_name("condition"), at)
                if only:
                    test.text = fold(f"compiled with {only} and", IF_CHARS) + test.text
                out.append(If(test,
                              self.seq([n.child_by_field_name("consequence")], loop) or nothing(),
                              self.seq([c for c in no.named_children], loop) if no is not None else []))
            elif kind in ("for_statement", "while_statement", "do_statement"):
                out.append(self.loop(n, at))
            elif kind == "switch_statement":
                out += self.switch(n, at, loop)
            elif kind in CONDITION:
                out += self.condition(n, loop)
            elif kind == "labeled_statement":
                self.put(out, "step", [text_of(self.src[self.now[0]], n.child_by_field_name("label")) + ":"], at)
                out += self.seq(n.named_children[1:], loop)
            elif kind == "return_statement":
                self.put(out, "end", self.code(n), at, self.kind(n)[1], self.names(n))
            elif kind == "break_statement":
                self.put(out, "jump", fold(f"break: leaves '{loop}'", 40), at)
            elif kind == "continue_statement":
                self.put(out, "jump", fold(f"continue: next round of '{self.round}'", 40), at)
            elif kind == "goto_statement":
                self.put(out, "jump", fold(f"goto: goes on at '{text_of(self.src[self.now[0]], n.child_by_field_name('label'))}:'", 40), at)
                out[-1].to = self.label(n)
            else:
                k, link = self.kind(n)
                self.put(out, k, self.code(n), at, link, self.names(n))
        return out

    def label(self, n) -> int:
        """Give the line of the label that a goto names, 0 when it is not in the function."""
        f, q = self.now[:2]
        name = text_of(self.src[f], n.child_by_field_name("label"))
        return next((x.start_point.row + 1 for x in walk(self.items[f][q].node) if x.type == "labeled_statement"
                     and text_of(self.src[f], x.child_by_field_name("label")) == name), 0)

    round = ""                                                         # head of the loop that continue belongs to

    def loop(self, n, at) -> Loop:
        """Make a loop, a do loop says in its head that the body comes first."""
        body, cond = n.child_by_field_name("body"), n.child_by_field_name("condition")
        f = self.now[0]
        if n.type == "for_statement":
            src = self.src[f][n.start_byte:body.start_byte].decode("utf-8", "replace")
            head, parts = [p for p in fold(" ".join(re.sub(r"/\*.*?\*/|//[^\n]*", "", src, flags=re.S).split()), 40)], [c for c in n.named_children if c != body and c.type != "comment"]
            endless = cond is None
        else:
            inner = cond.named_children[0] if cond.named_children else cond
            head = self.code(inner, width=40, before="while " if n.type == "while_statement" else "do (at least once), again while ")
            parts, value = [cond], text_of(self.src[f], inner)
            endless = value.lower() in ("1", "true", "1u")
        box = Box("loop", head, [at], self.kind(*parts)[1] if parts else "", self.names(*parts) if parts else {})
        old, self.round = self.round, head[0]
        inner = self.seq([body], head[0]) or nothing()
        self.round = old
        return Loop(box, inner, endless, has_break(body))

    def condition(self, n, loop) -> list:
        """Draw an #if block as a condition of the compiler."""
        first, body, alt = self.directive(n)
        if n.type == "preproc_else":
            return self.seq(body, loop)
        return [If(Box("if", fold(f"compiled with {first}?", IF_CHARS), [n.start_point.row + 1]), self.seq(body, loop) or nothing(), self.condition(alt, loop) if alt is not None else [])]

    def switch(self, n, at, loop) -> list:
        """Turn a switch into one condition per group of cases. A case without break says where it goes on."""
        cond = n.child_by_field_name("condition")
        what = " ".join(self.code(cond.named_children[0] if cond.named_children else cond, width=400))
        groups, before = [], []
        for label, line, note, stmt in self.cases(n.child_by_field_name("body").named_children):
            if label is None:
                (groups[-1][2] if groups else before).append(stmt)
            elif groups and not groups[-1][2] and groups[-1][3] == note:
                groups[-1][0].append(label)
                groups[-1][1].extend(line)
            else:
                groups.append(([label], line, [], note))
        name = f"switch {what}"
        made = []
        for i, (labels, lines, stmts, note) in enumerate(groups):
            flat = flatten(stmts)
            last = flat[-1] if flat else None
            closed = last is not None and last.type == "break_statement"
            inner = self.seq(flat[:-1] if closed else flat, name)
            if closed:
                box = last_box(inner)
                if box is None:
                    inner.append(Box("step", ["nothing to do"], [last.start_point.row + 1]))
                else:
                    box.stmts.append(last.start_point.row + 1)
            elif i + 1 < len(groups) and not ends(inner):
                inner.append(Box("jump", fold(f"goes on in '{'default' if 'default' in groups[i + 1][0] else 'case ' + groups[i + 1][0][0]}'", 40), to=next((x.start_point.row + 1 for x in flatten(groups[i + 1][2])), 0)))
            made.append((labels, lines, inner or nothing(), note))
        no = []
        made.sort(key=lambda g: "default" in g[0])                     # default is asked last
        for k, (labels, lines, inner, note) in reversed(list(enumerate(made))):
            stm = ([at] if k == 0 else []) + lines
            if "default" in labels:
                text = f"{what}: any other value" + (f" or {', '.join(x for x in labels if x != 'default')}" if len(labels) > 1 else "")
                if k and not note:                                     # the last no branch, no question needed
                    no = [Box("step", fold(text, BOX_CHARS), stm), *inner]
                    continue
            else:
                text = f"{what} is {' or '.join(labels)}?"
            no = [If(Box("if", [x for part in ([f"compiled {note} and"] if note else []) + [text] for x in fold(part, IF_CHARS)], stm), inner, no, switch=at)]
        return self.seq(before, loop) + (no or [Box("step", fold(name, BOX_CHARS), [at])])

    def cases(self, nodes, note="", extra=()):
        """Yield the labels and statements of a switch in order, also those inside #if. Gives (label, lines, #if, statement)."""
        extra = list(extra)                                            # lines of #if that belong to the next label
        for c in nodes:
            if c.type == "comment":
                continue
            if c.type == "case_statement":
                value = c.child_by_field_name("value")
                yield text_of(self.src[self.now[0]], value) if value is not None else "default", [*extra, c.start_point.row + 1], note, None
                extra = []
                yield from self.cases([x for x in c.named_children if value is None or x.id != value.id], note)
            elif c.type in CONDITION and any(x.type == "case_statement" for x in c.children):
                part, without = c, []
                while part is not None:
                    head, body, alt = self.directive(part)
                    mine = " and ".join([*without, *([f"with {head}"] if part.type != "preproc_else" else [])])
                    yield from self.cases(body, f"{note} and {mine}" if note else mine, [part.start_point.row + 1] if part.type != "preproc_else" else [])
                    without, part = [*without, f"without {head}"], alt
            else:
                yield None, [], note, c

    def directive(self, n) -> tuple:
        """Take an #if block apart: its first line, the code in it and its #else or #elif."""
        first = self.src[self.now[0]][n.start_byte:].split(b"\n")[0].decode("utf-8", "replace")
        skip = {c.id for c in (n.child_by_field_name("condition"), n.child_by_field_name("name")) if c is not None}
        alt = n.child_by_field_name("alternative")
        return re.sub(r"/\*.*?\*/|//.*", "", first).strip(), [c for c in n.named_children if c.id not in skip and (alt is None or c.id != alt.id)], alt

    # ------------------------------------------------------------------ for the checks
    def statements(self, f, q) -> list:
        """List the line of every statement, counted by a plain walk over the syntax tree."""
        out, todo = [], [self.items[f][q].node.child_by_field_name("body")]
        while todo:
            n = todo.pop()
            t = n.type
            parent = n.parent.type if n.parent is not None else ""
            simple = t.endswith("_statement") and t not in ("compound_statement", "attributed_statement", "labeled_statement", "else_clause")
            if t in CONDITION[:4] or t == "case_statement" or t == "labeled_statement" or (simple and not (t == "expression_statement" and not n.named_children)):
                out.append(n.start_point.row + 1)
            elif t != "comment" and parent in ("compound_statement", "case_statement", "labeled_statement", *CONDITION) and t != "compound_statement" and t != "attributed_statement" \
                    and not t.endswith("_statement") and t not in CONDITION and n.is_named \
                    and n not in (n.parent.child_by_field_name("value"), n.parent.child_by_field_name("name"), n.parent.child_by_field_name("condition"), n.parent.child_by_field_name("label")):
                out.append(n.start_point.row + 1)
                continue
            if t in ("expression_statement", "return_statement", "goto_statement"):
                continue
            todo += n.children
        return out


def walk(node, stop=()):
    """Yield a node and everything below it, not below the types in stop."""
    todo = [node]
    while todo:
        n = todo.pop()
        yield n
        if n.type not in stop:
            todo += reversed(n.children)


def innermost(n) -> str:
    """Give the name that a declaration declares, also for arrays, pointers and function pointers."""
    while n is not None and n.type != "identifier":
        n = n.child_by_field_name("declarator") or next((c for c in n.children if c.type.endswith("declarator") or
                                                         (c.type == "identifier" and n.type.endswith("declarator"))), None)
    return n.text.decode() if n is not None else ""


def text_of(data, n) -> str:
    """Give the source text of a node in one line."""
    return " ".join(data[n.start_byte:n.end_byte].decode("utf-8", "replace").split())


def common(a, b) -> int:
    """Count the folders two paths share from the top."""
    n = 0
    for x, y in zip(a.split("/")[:-1], b.split("/")[:-1]):
        if x != y:
            break
        n += 1
    return n


def nothing() -> list:
    """Make the box of an empty branch or loop body."""
    return [Box("step", ["nothing to do"])]


def flatten(nodes) -> list:
    """Open the { } around the statements of a case."""
    out = []
    for n in nodes:
        out += flatten(n.named_children) if n.type == "compound_statement" else [] if n.type == "comment" else [n]
    return out


def last_box(steps):
    """Give the box at the end of a list of steps when it is a plain one."""
    return steps[-1] if steps and isinstance(steps[-1], Box) and steps[-1].kind in ("step", "call", "file") else None


def ends(steps) -> bool:
    """Say whether nothing can come after these steps."""
    if not steps:
        return False
    e = steps[-1]
    if isinstance(e, Box):
        return e.kind in ("end", "jump")
    if isinstance(e, If):
        return ends(e.yes) and ends(e.no)
    return e.endless and not e.leaves


def has_break(body) -> bool:
    """Say whether a loop body has a break of its own."""
    todo = [body]
    while todo:
        n = todo.pop()
        if n.type == "break_statement":
            return True
        if n.type not in ("for_statement", "while_statement", "do_statement", "switch_statement") or n is body:
            todo += n.children
    return False
