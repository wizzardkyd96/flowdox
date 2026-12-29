"""Lists what needs fixing, for the terminal and as report.md, and saves all descriptions for reading later."""
import re
from collections import Counter
from pathlib import Path

from .library import OWN

NOTE = "Note: "                                            # parts that need no fix
SHOWN = 12                                                 # lines per part in the terminal, report.md has all


def findings(p) -> list:
    """Collect the parts of the report: title, what to do, and one line per place, as (file:line, text)."""
    missing, long = [], []
    for rel in p.review:
        for q, line in [(None, 1), *((q, it.line) for q, it in p.functions(rel).items())]:
            text, state = p.line(rel, q)
            if state != "written":
                (long if text and state != "assumed" else missing).append((f"{rel}:{line}", q or "(the file itself)"))
    gaps, silent = {}, []
    for full in sorted(p.libs):
        e, (rel, line, _), name = p.libs[full], p.where[full][0], re.sub(r"^(builtins|c)\.", "", full)
        if e.why == OWN:
            silent.append((f"{rel}:{line}", name))
        elif e.why:                                        # one line per library and reason
            key = (full.split(".")[0], e.why) if full[:2] != "c." else ("C", e.why)
            gaps.setdefault(key, []).append((name, f"{rel}:{line}"))
    links = [(rows[0][1], f"{why}: {', '.join(n for n, _ in rows)}") for (_, why), rows in gaps.items()]
    local = [(f"{p.where[n][0][0]}:{p.where[n][0][1]}", n) for n in p.local]
    flow = [] if not p.dataflow else [
        ("Data flow: label or file without a description", "rows: first line of the __init__.py of the folder, columns and the source: the settings file, a file: a line such as 'sold.json  sold pieces per day' in the docstring of the script that saves it", p.dataflow.missing()),
        ("Data flow: arrow that is not clear", "name the script that made the data in the docstring, for example 'Reads: totals.csv (written by count/count_sales.py)'", p.dataflow.problems),
        (NOTE + "data flow: taken from the code of another step, without an arrow", "an arrow shows where the data goes, a function or constant alone gets none", p.dataflow.lends())]
    return [
        ("Code that could not be read", "these places are missing or incomplete in the drawings", [(f"{f}:{n}", t) for f, n, t in p.problems]),
        ("Script without a page", "other scripts use it, but a click on it leads nowhere, add it to the settings", [(f"{f}:1", f"used by {len(u)}, such as {u[0]}") for f, u in p.pageless().items()]),
        ("No one-line description", "add a docstring or a comment above the function, first line = one sentence", missing),
        ("Description not on one line", "shorten the first sentence so that it fits one line, then a blank line", long),
        ("Library functions without link or description", "one line per library and reason, the place is the first use", links),
        ("Project import that could not be followed", "several files could be meant, or the name is made while the program runs", local),
        *flow,
        (NOTE + "library functions that have no docstring themselves", "nothing to fix here, they have a link", silent),
    ]


def to_fix(parts) -> bool:
    """Say whether any part holds something to fix."""
    return any(rows for title, _, rows in parts if not title.startswith(NOTE))


def terminal(parts) -> str:
    """Write the report for the terminal, long parts are cut and counted by folder."""
    out = []
    for title, hint, rows in parts:
        note = title.startswith(NOTE)
        out.append(f"{'ok ' if not rows else '   ' if note else 'FIX'} {title}: {len(rows)}" + (f"  ({hint})" if rows else ""))
        if note:
            continue
        out += [f"      {place}  {text if len(text) < 150 else text[:147] + '...'}" for place, text in rows[:SHOWN]]
        if len(rows) > SHOWN:
            by = Counter(place.rpartition(":")[0].rpartition("/")[0] or "." for place, _ in rows).most_common()
            out.append(f"      ... {len(rows) - SHOWN} more in report.md. By folder: " + ", ".join(f"{d} {n}" for d, n in by[:8]) + (" ..." if len(by) > 8 else ""))
    return "\n".join(out)


def markdown(p, parts) -> str:
    """Write the whole report as markdown."""
    out = [f"# Report: {p.root.name}", "", f"{len(p.review)} files, {sum(1 for _ in p.every())} functions, {len(p.libs)} library functions.", "",
           "| Part | Places |", "|---|---|", *(f"| {t} | {len(r)} |" for t, _, r in parts), ""]
    for title, hint, rows in parts:
        if rows:
            out += [f"## {title}", "", hint[0].upper() + hint[1:] + ".", "", *(f"- `{place}` {text}" for place, text in rows), ""]
    return "\n".join(out)


def fence(text) -> list:
    """Put a text into a code block that its own backticks can not close."""
    marks = "`" * max(3, 1 + max((len(m) for m in re.findall(r"`+", text)), default=0))
    return [marks + "text", text, marks]


def save_descriptions(p, out: Path) -> int:
    """Save the full description of every library function and every project function, one file per library and script."""
    groups = {}
    for full, e in p.libs.items():
        groups.setdefault(full.split(".")[0], []).append((full, e))
    pages = {}
    for lib, items in sorted(groups.items()):
        title = {"c": "C library", "builtins": "Python built-in functions"}.get(lib, lib)
        text = [f"# {title}", "", "Texts from the installed library or the manual page, the links open the current online version.", ""]
        for full, e in sorted(items):
            used = sorted({f"`{r}:{n}` {q}" for r, n, q in p.where[full]})
            text += [f"## {re.sub(r'^(builtins|c)[.]', '', full)}", "", e.text or f"No description: {e.why}.", "", f"Online: {e.url}" if e.url else "No link.", "",
                     "Used in: " + ", ".join(used), ""] + (fence(e.doc) + [""] if e.doc else [])
        pages[f"library/{lib}.md"] = (title, len(items), text)
    for rel, r in p.review.items():
        line, state = p.line(rel)
        full = p.reader[rel].full_doc(rel)
        text = [f"# {r['id']} {rel}", "", f"{line or 'No description.'} [{state}]", "", *(fence(full) if full else []), ""]
        for q, it in p.functions(rel).items():
            line, state = p.line(rel, q)
            full = p.reader[rel].full_doc(rel, q)
            text += [f"## {q}", "", f"`{it.head}`, line {it.line}", "", f"{line or 'No description.'} [{state}]", "", *(fence(full) if full else []), ""]
        pages[f"project/{r['id']}_{rel.split('/')[-1]}.md"] = (f"{r['id']} {rel}", len(p.functions(rel)), text)
    for name, (_, _, text) in pages.items():
        f = out / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("\n".join(text), encoding="utf-8", newline="\n")
    index = [f"# Descriptions in {p.root.name}", "", "| File | Functions |", "|---|---|", *(f"| [{t}]({n.replace(' ', '%20')}) | {c} |" for n, (t, c, _) in pages.items()), ""]
    (out / "index.md").write_text("\n".join(index), encoding="utf-8", newline="\n")
    return len(pages)
