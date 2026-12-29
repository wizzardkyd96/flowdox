"""Compares the drawn calls of one script with the calls Python really makes while the script runs.

Usage: PYTHONPATH=<this repo> python -m flowdox.trace SETTINGS.toml ID DRIVER.py
    DRIVER.py is a small file that runs the functions of the script. sys.setprofile
    (https://docs.python.org/3/library/sys.html#sys.setprofile) reports every call, only those inside the script count.
"""
import runpy
import sys
from pathlib import Path

from .model import Project

INLINE = {"<listcomp>", "<genexpr>", "<dictcomp>", "<setcomp>", "<lambda>"}


def main() -> int:
    """Run the driver and print calls that were made but are not drawn, and drawn calls that did not happen in this run."""
    p = Project(Path(sys.argv[1]))
    rel = next(r for r, v in p.review.items() if v["id"] == sys.argv[2])
    me, seen, ran = str((p.root / rel).resolve()).lower(), set(), set()

    def name(f):
        """Give the name of the function that runs, none when it is in another file."""
        while f and f.f_code.co_name in INLINE:
            f = f.f_back
        if f and str(Path(f.f_code.co_filename)).lower() == me:
            return f.f_code.co_qualname.replace(".<locals>", "")

    def watch(frame, event, _):
        """Note who called whom, Python runs this at every call."""
        if event == "call" and frame.f_code.co_name not in INLINE:
            b = name(frame)
            if b and b != "<module>":
                ran.add(b)
                a = name(frame.f_back)
                if a and a != "<module>" and a != b:
                    seen.add((a, b))
    sys.setprofile(watch)
    runpy.run_path(sys.argv[3])
    sys.setprofile(None)
    drawn, todo = set(), list(p.roots(rel))
    while todo:
        n = todo.pop()
        todo += n.kids
        if n.kind != "users":
            drawn |= {(n.key.split("::")[1], k.key.split("::")[1]) for k in n.kids if k.key.startswith(rel)}
    print(f"ran {len(ran)} of {len(p.functions(rel))} functions, not run: {sorted(set(p.functions(rel)) - ran)}")
    print(f"calls seen {sorted(seen)}\nnot drawn {sorted(seen - drawn)}\ndrawn, not seen in this run {sorted(drawn - seen)}")
    return bool(seen - drawn)


if __name__ == "__main__":
    sys.exit(main())
