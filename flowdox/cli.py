"""The terminal command: reads a code base, writes the review page, the report and the saved documentation."""
import argparse
import subprocess
import sys
from pathlib import Path

from . import check
from .model import Project
from .page import build
from .report import findings, markdown, save_descriptions, terminal, to_fix

TESTS = ["/tests/", "/test/", "/test_", "/conftest.py"]    # do not count as users when there is no settings file


def options(argv=None):
    """Read the command line."""
    a = argparse.ArgumentParser(prog="flowdox", description=__doc__, epilog="Exit code 0: nothing to fix, 1: something to fix, 2: could not run.")
    a.add_argument("path", type=Path, help="a folder in a git repository, or a settings file (.toml)")
    a.add_argument("--out", type=Path, help="folder for index.html, report.md and descriptions/ (default: flowdox_<name> in the current folder)")
    a.add_argument("--folders", nargs="+", metavar="DIR", help="review only these folders, relative to PATH")
    a.add_argument("--vendor", nargs="+", metavar="DIR", default=[], help="folders with code of others, relative to PATH: looked up, not reviewed")
    a.add_argument("--only", nargs="+", metavar="ID", default=[], help="draw only these files in detail, by review ID")
    a.add_argument("--python", help="Python whose installed libraries are asked (default: the .venv of the repository)")
    a.add_argument("--offline", action="store_true", help="use only pages that were downloaded before")
    a.add_argument("--no-page", action="store_true", help="report and descriptions only")
    a.add_argument("--check", action="store_true", help="compare the drawings with other tools, and list what none of them could check")
    return a.parse_args(argv)


def load(o) -> Project:
    """Make the project from a settings file or from a folder alone."""
    more = {"offline": o.offline} | ({"python": o.python} if o.python else {})
    if o.path.suffix == ".toml":
        return Project(o.path, **more)
    here = o.path.resolve()
    if not here.is_dir():
        raise SystemExit(f"no such folder: {here}")
    r = subprocess.run(["git", "-C", str(here), "rev-parse", "--show-toplevel"], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise SystemExit(f"{here} is not in a git repository")
    root = Path(r.stdout.strip()).resolve()
    sub = here.relative_to(root).as_posix()
    base = "" if sub == "." else sub + "/"
    inside = lambda names: [base + n.replace("\\", "/").strip("/") + "/" for n in names]
    for d in inside([*(o.folders or []), *o.vendor]):
        if not (root / d).is_dir():
            raise SystemExit(f"no such folder: {root / d}")
    return Project({"root": str(root), "folders": inside(o.folders) if o.folders else [base], "vendor": inside(o.vendor), "not_users": TESTS, **more})


def main(argv=None) -> int:
    """Run everything and say what needs fixing."""
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    o = options(argv)
    try:
        p = load(o)
        out = (o.out or Path.cwd() / f"flowdox_{p.root.name}").resolve()
        if not o.out and out.is_relative_to(p.root):
            raise SystemExit(f"nothing is written into the code base by default, give a folder with --out (for example --out {p.root.parent / out.name})")
        unknown = set(o.only) - {v["id"] for v in p.review.values()}
        if unknown:
            raise SystemExit(f"no such review ID: {', '.join(sorted(unknown))}")
        if not p.review:
            raise SystemExit("no Python or C files found")
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    p.load_libs()
    parts, checks = findings(p), []
    if o.check:
        checks = check.run(p)
        parts.append(("Drawing differs from the code", "please report this as a bug of flowdox", [(a, f"{b} ({x.tool})") for x in checks for a, b in x.wrong]))
    (out / "report.md").write_text(markdown(p, parts) + "\n" + "\n".join(check.markdown(checks)), encoding="utf-8", newline="\n")
    n = save_descriptions(p, out / "descriptions")
    print(terminal(parts))
    print("\n" + check.terminal(checks))
    print(f"\n{out / 'report.md'}\n{out / 'descriptions' / 'index.md'}  ({n} files)")
    if not o.no_page:
        try:
            page = build(p, o.only)
        except SystemExit as e:                                        # too many lines for a drawing: report and descriptions are there, the page is not
            print(f"no page: {e}", file=sys.stderr)
            return 2
        (out / "index.html").write_text(page, encoding="utf-8", newline="\n")
        print(out / "index.html")
    return int(to_fix(parts))


if __name__ == "__main__":
    sys.exit(main())
