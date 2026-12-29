"""Checks of C drawings: statements, yes/no, includes and calls with Clang, order of steps with GCC, decisions with lizard.

Why:
    GCC writes down which statement can follow which before it makes machine code (-fdump-tree-cfg, control flow graph,
    https://gcc.gnu.org/onlinedocs/gcc/Developer-Options.html). It is a compiler, so it is right about goto, break and
    cases that fall through. Nothing is linked or run.

Limits: a compiler sees one variant of every #if, we draw all. The lines it leaves out are reported as not verified.
"""
import re
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from .c_reader import walk
from .check import Part, conditions, differences, drawn, follow, lines_of, only

BRANCH = ("if_statement", "while_statement", "for_statement", "do_statement", "switch_statement", "case_statement", "labeled_statement")
MISSING = 'is not installed, run pip install -e ".[check]"'
SIMPLE = ("compound_statement", "attributed_statement", "labeled_statement", "case_statement")


def c_files(p) -> list:
    """List the reviewed C files."""
    return [f for f in p.review if p.reader[f].name == "C"]


def include_options(p) -> list:
    """List the folders with headers, relative to the repository: those of the settings, else all that hold a header."""
    if any(x.startswith("-I") for x in p.c_options):
        return []
    r = p.reader[c_files(p)[0]]
    folders = lambda files: sorted({str(Path(f).parent) for f in files if f.endswith(".h")})
    own, vendor = [f"-I{d}" for d in folders(r.files)], [f"-idirafter{d}" for d in folders(r.vendor)]   # vendor last, its types.h must not hide the one of the compiler
    return own + vendor if sum(map(len, own + vendor)) < 20000 else own                                # a Windows command holds 32767 characters


# ---------------------------------------------------------------------- GCC
def gcc_graphs(p, f, options) -> tuple[dict, str]:
    """Let GCC compile one file and read its graph. Gives {function: (blocks, next blocks)} or the reason why not."""
    if not p.gcc:
        return {}, ("the compiler here is not GCC (on a Mac, gcc is Apple's Clang), install GCC or name it in the settings file" if p.compiler else
                    "GCC was not found, install it or name it in the settings file")
    with tempfile.TemporaryDirectory() as tmp:
        dump = Path(tmp) / "x.cfg"
        opts = Path(tmp) / "options"                                   # a file, because a Windows command can be too short for them
        args = ["-S", "-O0", "-w", "-fkeep-static-functions", "-fkeep-inline-functions", f"-fdump-tree-cfg-lineno-blocks={dump.as_posix()}",
                "-o", (Path(tmp) / "x.s").as_posix(), *p.c_options, *options, f]
        opts.write_text("\n".join('"' + a.replace("\\", "/").replace('"', '\\"') + '"' for a in args), encoding="utf-8")
        try:
            r = subprocess.run([p.gcc, f"@{opts.as_posix()}"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, cwd=p.root)
        except (OSError, subprocess.TimeoutExpired) as e:
            return {}, f"GCC did not run ({type(e).__name__})"
        if not r.returncode and not dump.exists():
            return {}, ""                                              # nothing in the file is compiled
        if r.returncode:
            say = next((x.partition("error: ")[2] for x in r.stderr.splitlines() if "error: " in x), "no result")
            return {}, f"GCC could not compile the file: {say}"
        return read_dump(dump.read_text(encoding="utf-8", errors="replace")), ""


def read_dump(text: str) -> dict:
    """Read the graph that GCC wrote: for every function its blocks of (file, line, column) and which block follows which."""
    out = {}
    for part in re.split(r"^;; Function ", text, flags=re.M)[1:]:
        follows = {int(a): [int(x) for x in b.split()] for a, b in re.findall(r"^;; (\d+) succs \{([\d ]*)\}", part, re.M)}
        blocks, now = {}, None
        for row in part.splitlines():
            m = re.match(r";;\s+basic block (\d+)", row)
            if m:
                now = blocks.setdefault(int(m[1]), [])
                continue
            m = re.match(r"\s*\[(.*?):(\d+):(\d+)(?: discrim \d+)?\]\s?(.*)", row)
            if m and now is not None and not re.match(r"(<?[\w.]+>?( \[.*\])?:$|return\b)|.*\{CLOBBER", m[4]):      # labels, the shared exit, end of life marks
                now.append((m[1], int(m[2]), int(m[3])))
        out[len(out)] = (part.split(" ", 1)[0], blocks, follows)
    return out


def owner(node):
    """Make a function that gives the first line of the statement or loop head at a (line, column), 0 when there is none."""
    spans = []
    for n in walk(node):
        parent, c = n.parent.type if n.parent is not None else "", n.child_by_field_name("condition")
        if n.type in ("if_statement", "while_statement", "switch_statement"):
            spans.append((n.start_point, c.end_point, n))
        elif n.type == "do_statement":
            spans += [(n.start_point, n.child_by_field_name("body").start_point, n), (c.start_point, c.end_point, n)]
        elif n.type == "for_statement":
            spans.append((n.start_point, n.child_by_field_name("body").start_point, n))
        elif (n.type.endswith("_statement") and n.type not in SIMPLE) or (n.type == "declaration" and parent in SIMPLE):
            spans.append((n.start_point, n.end_point, n))

    def find(line, column):
        """Look for the innermost statement, it comes last."""
        at = (line - 1, column - 1)
        return next((n.start_point.row + 1 for a, b, n in reversed(spans) if tuple(a) <= at < tuple(b)), 0)
    return find


def line_graph(blocks, follows, find, path) -> dict:
    """Turn the blocks of GCC into: this line can be followed by these lines. Line -1 is the start, 0 the end."""
    rows = {b: [k for f, n, c in x if Path(f).name == path and (k := find(n, c))] for b, x in blocks.items()}

    def heads(b, seen):
        """Give the first lines that are reached from a block."""
        if b == 1:
            return {0}
        if b in seen:
            return set()
        seen.add(b)
        return {rows[b][0]} if rows.get(b) else set().union(*(heads(x, seen) for x in follows.get(b, ()))) if follows.get(b) else set()
    out = {-1: heads(2, set())}
    for b, ls in rows.items():
        for x, y in zip(ls, ls[1:]):
            out.setdefault(x, set()).add(y)
        if ls:
            out.setdefault(ls[-1], set()).update(*(heads(x, set()) for x in follows.get(b, ())))
    return out


def order(p) -> Part:
    """Compare which line can follow which line with the control flow graph of GCC."""
    part, files, options = Part("Order of the steps, C", "GCC"), c_files(p), include_options(p)
    with ThreadPoolExecutor(4) as pool:
        got = dict(zip(files, pool.map(lambda f: gcc_graphs(p, f, options) if f.endswith(".c") else ({}, ""), files)))
    everywhere = [g for graphs, _ in got.values() for g in graphs.values()]
    for f in files:
        graphs, why = got[f]
        for q, it in p.functions(f).items():
            low, high = it.node.start_point.row + 1, it.node.end_point.row + 1
            here = lambda g: any(low <= n <= high and Path(x).name == Path(f).name for b in g[1].values() for x, n, _ in b)
            pool = [*graphs.values(), *([] if f.endswith(".c") else everywhere)]          # functions in a header are compiled with a file that includes it
            g = next((g for g in pool if here(g)), None) or next((g for g in pool if g[0] == it.name and not any(g[1].values())), None)
            if g is None:
                state, say = "look", why or "it is in an #if part that this build leaves out, or not compiled"
            else:
                state, say = compare(p, f, q, it.node, g)
            part.note(p, f, q, state, "" if state == "same" else say)
    return part


def compare(p, f, q, node, graph) -> tuple[str, str]:
    """Compare one function with its GCC graph. Gives same, wrong or look, and the reason in words."""
    steps = p.flow(f, q)
    ours, unseen = {}, set()
    theirs = line_graph(graph[1], graph[2], owner(node), Path(f).name)
    built = {k for k in theirs if k > 0} | {x for s in theirs.values() for x in s if x > 0}
    ours[-1] = follow(steps, {0}, set(), set(), ours, built, unseen)
    not_drawn = built - lines_of(steps)
    keep = (built & ours.keys()) | {-1, 0}
    a, b = only(ours, keep), only(theirs, keep)
    for k in a.keys() & b.keys():                                      # a condition with a fixed value: the compiler drops a branch
        if b[k] < a[k] and k in fixed(node):
            b[k] = a[k]
    halt = [k for k in a.keys() & b.keys() if a[k] and not b[k] and not theirs.get(k)]
    for k in halt:
        b[k] = a[k]
    say = [f"line {k} is seen by GCC, but not drawn" for k in sorted(not_drawn)] + differences(a, b, "GCC")
    if any(x[0] == f and x[2].startswith(q + ": ") for x in p.problems):
        return "look", "a part of it could not be read"
    if say:
        return "wrong", ", ".join(say)
    if halt:
        return "look", f"GCC knows that line {ranges(halt)} never comes back, the drawing goes on after it"
    if unseen:
        return "look", f"GCC agrees, but its build leaves out line {ranges(unseen)} (#if)"
    return "same", "GCC"


def fixed(node) -> set:
    """List the lines of conditions that are only a number, such as while (0)."""
    out = set()
    for n in walk(node):
        c = n.child_by_field_name("condition") if n.type in ("if_statement", "while_statement", "do_statement", "for_statement") else None
        if c is not None and re.fullmatch(rb"[\s()]*\w*[\s()]*", c.text) and re.search(rb"\d|true|false", c.text):
            out.add(n.start_point.row + 1)
    return out


def ranges(lines) -> str:
    """Write line numbers short, 3 4 5 9 becomes 3-5, 9."""
    out = []
    for n in sorted(lines):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


# ---------------------------------------------------------------------- Clang
def skipped(cindex, unit, file) -> set:
    """List the lines of a file that the build leaves out (clang_getSkippedRanges of libclang)."""
    from ctypes import POINTER, Structure, c_uint

    class Ranges(Structure):
        """The list of line ranges as libclang hands it over."""
        _fields_ = [("count", c_uint), ("ranges", POINTER(cindex.SourceRange))]
    ask = cindex.conf.lib.clang_getSkippedRanges
    ask.argtypes, ask.restype = [cindex.TranslationUnit, cindex.File], POINTER(Ranges)
    got = ask(unit, file).contents
    out = set()
    for i in range(got.count):
        out |= set(range(got.ranges[i].start.line, got.ranges[i].end.line + 1))
    return out


def system_headers(p) -> list:
    """Give Clang the standard headers of the C compiler, because the Python package of Clang comes without any."""
    if not p.compiler or any("isystem" in x for x in p.clang_options):
        return []
    r = subprocess.run([p.compiler, *p.c_options, "-E", "-v", "-xc", "-"], input="", capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=p.root)
    found = re.search(r"#include <\.\.\.>.*?\n(.*?)\nEnd of search list", r.stderr, re.S)
    return [x for d in (found[1].splitlines() if found else []) for x in ("-isystem", d.strip())]


def tree(K, function) -> tuple[set, dict, set]:
    """Read a function of Clang: the first line of every statement, for the line of every if the lines of its body and of its else, and empty statements."""
    starts, ifs, empty = set(), {}, set()
    span = lambda c: range(c.extent.start.line, c.extent.end.line + 1)

    def visit(c):
        """Go into a statement and those inside it."""
        if c.kind == K.COMPOUND_STMT:
            for x in c.get_children():
                visit(x)
            return
        if c.kind == K.NULL_STMT:
            empty.add(c.extent.start.line)
            return
        starts.add(c.extent.start.line)
        inside = list(c.get_children())
        if c.kind == K.IF_STMT:
            body = inside[1:]
            ifs.setdefault(c.extent.start.line, (span(body[0]), span(body[1]) if len(body) > 1 else range(0)))
        elif c.kind in (K.WHILE_STMT, K.FOR_STMT, K.SWITCH_STMT, K.CASE_STMT, K.DEFAULT_STMT, K.LABEL_STMT):
            body = inside[-1:]
        else:
            body = inside[:1] if c.kind == K.DO_STMT else []
        for x in body:
            visit(x)
    for c in function.get_children():
        if c.kind == K.COMPOUND_STMT:
            visit(c)
    return starts, ifs, empty


def compare_tree(p, files, trees, once, sides, why):
    """Compare the lines in the finished drawings, and yes and no, with what Clang read. trees is (file, line of the name) -> result."""
    for f in files:
        for q, it in p.functions(f).items():
            ours, say = drawn(p, f, q)
            low, high = it.node.start_point.row + 1, it.node.child_by_field_name("body").start_point.row + 1
            got = next((v for (g, n), v in trees.items() if g == f and low <= n <= high), None)
            if any(x[0] == f and x[2].startswith(q + ": ") for x in p.problems):
                once.note(p, f, q, "look", "a part of it could not be read")
            elif say or got is None:
                once.note(p, f, q, "wrong" if say else "look", ", ".join(say) or why)
            else:
                nodes = list(walk(it.node))
                start = lambda n: n.start_point.row + 1
                known = {start(n) for n in nodes if n.type.startswith("preproc")}       # an #if or #define is drawn, but it is no statement
                known |= {start(n) for n in nodes if n.type.endswith("_statement") and n.type not in ("compound_statement", *BRANCH)
                          and got[2] & set(range(start(n), n.end_point.row + 2))}       # a macro that is empty in this build leaves an empty statement
                missing, more = got[0] - ours, ours - got[0] - known
                once.note(p, f, q, "wrong" if missing else "look" if more else "same",
                          f"line {ranges(missing)} is a statement for Clang, but not drawn" if missing else f"this build leaves out line {ranges(more)} (#if)" if more and more <= got[3]
                          else f"line {ranges(more)} is drawn, but Clang does not see it" if more else "")
            rows = {n.start_point.row + 1 for n in walk(it.node) if n.type == "if_statement"}
            for e in conditions(p.flow(f, q)):
                line = e.test.stmts[0] if e.test.stmts else 0
                if e.switch or line not in rows:                       # a case or an #if
                    continue
                if got is None or line not in got[1]:
                    sides.note(p, f, q, "look", why if got is None else f"this build leaves out the condition in line {line}", line)
                    continue
                (yes, no), a, b = got[1][line], lines_of(e.yes) - got[3], lines_of(e.no) - got[3]
                if set(yes) & set(no) and a & b:
                    sides.note(p, f, q, "look", f"yes and no are in the same line {line}", line)
                else:
                    good = a <= set(yes) and b <= set(no)
                    sides.note(p, f, q, "same" if good else "wrong", "" if good else f"yes and no are the other way round for Clang in line {line}", line)


def clang(p) -> list[Part]:
    """Compare the statements, the yes and no of every condition, the includes and the calls between project functions with Clang."""
    lines, part = Part("Lines between files, C", "Clang"), Part("Calls between functions, C", "Clang")
    once, sides = Part("Every statement is drawn once, C", "Clang"), Part("Yes and no are not swapped, C", "Clang")
    files = c_files(p)
    try:
        from clang import cindex
    except ImportError:
        part.look = lines.look = [(".", f"Clang {MISSING}")]
        compare_tree(p, files, {}, once, sides, f"Clang {MISSING}")
        return [once, sides, lines, part]
    K = cindex.CursorKind
    args = [*p.c_options, *p.clang_options, *include_options(p), *system_headers(p), "-ferror-limit=0", "-w"]
    args = [re.sub(r"^(-I|-idirafter)(.+)", lambda m: m[1] + str(p.root / m[2]), x) for x in args]
    known = {str((p.root / f).resolve()).lower(): f for f in p.reader[files[0]].files}
    project = lru_cache(None)(lambda name: known.get(str(Path(name).resolve()).lower()))
    includes, read, trees = {}, set(), {}
    line = lambda f, q: f"{f}:{p.functions(f)[q].line}"
    for f in [x for x in files if x.endswith(".c")]:
        unit = cindex.Index.create().parse(str(p.root / f), args=args, options=cindex.TranslationUnit.PARSE_DETAILED_PROCESSING_RECORD)
        mine, theirs, gone = p.reader[f].kids(f), {}, skipped(cindex, unit, unit.get_file(unit.spelling))
        read.add(f)
        for x in unit.get_includes():
            a, b = project(x.source.name), project(x.include.name)
            if b:
                read.add(b)
            if a and b:
                includes.setdefault(a, set()).add(b)

        def calls_of(node):
            """List the functions that are named below a node."""
            for c in node.get_children():
                if c.kind == K.DECL_REF_EXPR and c.referenced and c.referenced.kind == K.FUNCTION_DECL:
                    yield c.spelling
                yield from calls_of(c)
        for c in unit.cursor.get_children():
            file = c.location.file
            g = project(file.name) if file and c.kind == K.FUNCTION_DECL and c.is_definition() else None
            if g is None:
                continue
            if (g, c.location.line) not in trees:
                trees[g, c.location.line] = (*tree(K, c), skipped(cindex, unit, file))
            if g == f:
                theirs.setdefault(c.spelling, set()).update(calls_of(c))
        own = {it.name for g in p.reader[f].files for it in p.functions(g).values()}
        for q, ts in mine.items():
            name, a = p.functions(f)[q].name, {p.functions(t[0])[t[1]].name for t in ts}
            if name not in theirs:
                if a:
                    part.look.append((line(f, q), f"{q}: it is in an #if part that this build leaves out"))
                continue
            b = (theirs[name] & own) - {name}
            part.same += len(a & b)
            for x in sorted(a - b):
                rows = {k.start_point.row + 1 for k in walk(p.functions(f)[q].node.child_by_field_name("body")) if k.type == "identifier"
                        and x in {p.functions(g)[h].name for g, h in p.reader[f].refs(f, q, k)}}
                why = "in an #if part that this build leaves out" if rows <= gone else "a macro of the same name in this build" if x in p.reader[f].macros else "not seen by Clang"
                part.look.append((f"{f}:{min(rows - gone or rows or {p.functions(f)[q].line})}", f"{q} uses {x}: drawn, but {why}"))
            others = {t for r, it in p.functions(f).items() if it.name == name for g, h in mine[r] for t in [p.functions(g)[h].name]}
            part.wrong += [(line(f, q), f"{q} uses {x}: seen by Clang, but not drawn") for x in sorted(b - a - others)]
    for f in files:
        ours = set(p.reader[f].uses[f].values()) - {f}
        if f not in read:
            lines.look += [(f, f"{len(ours)} includes: no compiled file includes it")] if ours else []
            continue
        seen = includes.get(f, set()) - {f}
        lines.same += len(ours & seen)
        lines.look += [(f, f"includes {x}: drawn, but not in this build") for x in sorted(ours - seen)]
        lines.wrong += [(f, f"includes {x}: seen by Clang, but not drawn") for x in sorted(seen - ours)]
    compare_tree(p, files, trees, once, sides, "it is in an #if part that this build leaves out, or not compiled")
    return [once, sides, lines, part]


# ---------------------------------------------------------------------- lizard
def in_directive(x) -> bool:
    """Say whether a node is part of the condition of an #if, which lizard counts as one decision."""
    while x.parent is not None and x.parent.type in ("binary_expression", "parenthesized_expression", "unary_expression"):
        x = x.parent
    return x.parent is not None and x.parent.type.startswith("preproc")


def decisions(p) -> Part:
    """Compare the functions of every C file and their number of decisions with lizard."""
    part = Part("Functions and their decisions, C", "lizard")
    try:
        import lizard
    except ImportError:
        part.look.append((".", f"lizard {MISSING}"))
        return part
    kinds = {"if_statement", "for_statement", "while_statement", "do_statement", "conditional_expression", "&&", "||",
             "preproc_if", "preproc_ifdef", "preproc_elif", "preproc_elifdef"}
    for f in c_files(p):
        ours = Counter()
        for q, it in p.functions(f).items():
            body = it.node.child_by_field_name("body")
            nodes = [x for x in walk(body) if not (x.type in ("&&", "||") and in_directive(x))]
            nodes = nodes[1:] + [body] * sum(body.start_point.row < k <= body.end_point.row for k in p.reader[f].hidden[f])
            ours[it.name, sum(x == body or x.type in kinds and x.is_named == (x.type not in ("&&", "||")) or
                              (x.type == "case_statement" and x.child_by_field_name("value") is not None) for x in nodes)] += 1
        theirs = Counter((g.name, g.cyclomatic_complexity - 1) for g in lizard.analyze_file(str(p.root / f)).function_list)
        part.same += sum((ours & theirs).values())
        a, b = {n: k for n, k in ours - theirs}, {n: k for n, k in theirs - ours}
        part.look += [(f, f"{n}: {a.get(n, 'no')} decisions in the drawing, {b.get(n, 'function not found')} for lizard") for n in sorted(a | b)]
    return part
