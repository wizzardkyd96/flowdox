"""Describes functions that are not from the project: first line of their own docstring and a link to the online docs.

Why:
    The one-liner comes from the installed library itself (inspect.getdoc, https://docs.python.org/3/library/inspect.html),
    so it fits the installed version. The library is imported in a separate Python process, the project never is.
    The link comes from objects.inv, the index every Sphinx site publishes, so only pages that exist are linked:
    https://www.sphinx-doc.org/en/master/usage/extensions/intersphinx.html
    C functions: name line, synopsis and description of the Linux manual pages, https://man7.org/linux/man-pages/
"""
import html
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
import zlib
from collections import namedtuple
from pathlib import Path

# {v} = installed version, {v2} = its first two numbers. The first address that answers is taken.
SITES = {"python": ["https://docs.python.org/{v2}/", "https://docs.python.org/3/"],
         "numpy": ["https://numpy.org/doc/{v2}/", "https://numpy.org/doc/stable/"],
         "scipy": ["https://docs.scipy.org/doc/scipy-{v}/", "https://docs.scipy.org/doc/scipy/"],
         "matplotlib": ["https://matplotlib.org/{v}/", "https://matplotlib.org/stable/"],
         "torch": ["https://docs.pytorch.org/docs/{v2}/", "https://docs.pytorch.org/docs/stable/"],
         "sklearn": ["https://scikit-learn.org/{v2}/", "https://scikit-learn.org/stable/"],
         "statsmodels": ["https://www.statsmodels.org/stable/"]}
MAN = "https://man7.org/linux/man-pages/"
Entry = namedtuple("Entry", "text url doc why")              # one-liner, web page, full text, what is missing and why
OWN = "no docstring of its own in the installed library"
CACHE = Path.home() / ".cache" / "flowdox"
ASK = r'''
import importlib, inspect, json, re, sys, warnings
warnings.filterwarnings("ignore")
out, NOTHING = {}, object()
for full in json.load(sys.stdin):
    parts, obj, why = full.split("."), NOTHING, f"module {full.split('.')[0]} is not installed in the Python that was asked"
    for k in range(len(parts), 0, -1):
        try:
            obj = importlib.import_module(".".join(parts[:k]))
        except ModuleNotFoundError:
            continue
        except BaseException as e:
            why = f"{'.'.join(parts[:k])} can not be imported ({type(e).__name__})"
            continue
        try:
            for p in parts[k:]:
                obj = getattr(obj, p)
        except Exception:
            obj, why = NOTHING, f"{'.'.join(parts[k:])} is not in the installed {'.'.join(parts[:k])}"
        break
    else:
        obj = NOTHING
    if obj is NOTHING:
        out[full] = ["", "", "", why]
        continue
    if not callable(obj):
        continue
    doc = inspect.cleandoc(obj.__doc__ or "") if isinstance(obj.__doc__, str) else ""      # own text only, not inherited
    text = [" ".join(p.split()) for p in doc.split("\n\n")]
    short = re.match(r"[\w.]+\([^)]*\) -> (.+)", doc.split("\n")[0])             # dict() -> new empty dictionary
    text = [p for p in text if p and not re.match(r"[\w.]+\(", p)] or ([short[1]] if short else [])     # skip call signatures
    first = re.split(r"(?<=[a-z\])`'\"]\.)\s", text[0])[0] if text else ""
    home = getattr(obj, "__module__", None) or parts[0]                          # numpy.abs says itself that it is absolute
    out[full] = [first[:240], f"{home}.{getattr(obj, '__qualname__', '') or getattr(obj, '__name__', '')}", doc, ""]
import importlib.metadata as meta
about, dists = {"python": ["%d.%d" % sys.version_info[:2], []]}, meta.packages_distributions()
for root in {full.split(".")[0] for full in out}:
    for d in dists.get(root, [])[:1]:
        m = meta.metadata(d)
        urls = [[p.strip() for p in u.split(",", 1)] for u in m.get_all("Project-URL") or [] if "," in u]
        about[root] = [meta.version(d), urls + ([["homepage", m["Home-page"]]] if "Home-page" in m else [])]
sys.stdout.write("\n@@flowdox@@" + json.dumps([out, about]))
'''


def describe(names, python="") -> tuple[dict, dict]:
    """Ask the installed libraries for the docstring of every name, and for their version and web addresses.

    Leaves out what is not callable.
    """
    if not names:
        return {}, {}
    failed = lambda e: ({n: ["", "", "", f"the libraries could not be asked: {e}"] for n in names}, {})
    try:                                                   # -I: nothing from the current folder or PYTHONPATH is imported
        r = subprocess.run([python or sys.executable, "-I", "-B", "-X", "utf8", "-c", ASK], input=json.dumps(sorted(names)),
                           capture_output=True, text=True, encoding="utf-8", timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        return failed(type(e).__name__)
    head, mark, data = r.stdout.rpartition("@@flowdox@@")
    return json.loads(data) if mark else failed(r.stderr.strip()[-200:])


def fetch(url: str, name: str, offline=False) -> bytes:
    """Read a page, from the cache after the first time. Empty when it can not be reached."""
    f = CACHE / name
    if not f.exists():
        if offline:
            return b""
        try:
            ask = urllib.request.Request(url, headers={"User-Agent": "flowdox"})
            data = urllib.request.urlopen(ask, timeout=20).read()
        except urllib.error.HTTPError as e:
            if e.code not in (403, 404, 410):
                return b""
            data = b""                                     # the page does not exist, do not ask again
        except (OSError, ValueError):
            return b""
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    return f.read_bytes()


def index(site: str, addresses: list, offline=False) -> tuple[dict, str]:
    """Read the function index of a documentation site, from the first address that has one. Gives the index and that address."""
    for url in addresses:
        url, out = url.rstrip("/") + "/", {}
        data = fetch(url + "objects.inv", "inv/" + re.sub(r"\W+", "_", url) + ".inv", offline)
        if not data.startswith(b"# Sphinx inventory version 2") or data.count(b"\n") < 4:
            continue
        for line in zlib.decompress(data.split(b"\n", 4)[4]).decode("utf-8").splitlines():
            m = re.match(r"(\S+)\s+(py:(?:function|class|method|staticmethod|classmethod|property|data|attribute|exception))\s+-?\d+\s+(\S+)", line)
            if m:
                out[m[1]] = url + m[3].replace("$", m[1])
        return out, url
    return {}, ""


def addresses(site: str, about: list, sites: dict) -> tuple[list, str]:
    """List where the function index of a library can be, and its start page.

    Settings first, then the known sites, then the addresses the package itself names
    (https://packaging.python.org/en/latest/specifications/well-known-project-urls/).
    """
    version, urls = about
    own = {k.lower(): u for k, u in urls}
    docs = own.get("documentation") or own.get("docs") or ""
    start = docs or own.get("homepage") or own.get("repository") or own.get("source") or own.get("github") or ""
    if site in sites:
        return [sites[site]], start or sites[site]
    if site in SITES:
        short = ".".join(version.split("+")[0].split(".")[:2])
        return [u.format(v=version.split("+")[0], v2=short) for u in SITES[site]], start
    docs = docs.rstrip("/")
    guess = [docs, *([f"{docs}/en/stable", f"{docs}/en/latest"] if re.search(r"readthedocs\.(io|org)$", docs) else [f"{docs}/stable"])]
    return (guess if docs else []), start


def manual(names, offline=False) -> dict:
    """Look up C library functions in the Linux manual pages."""
    if not names:
        return {}
    pages = {}
    for section in ("2", "3"):
        text = fetch(f"{MAN}dir_section_{section}.html", f"man/section_{section}.html", offline).decode("utf-8", "replace")
        pages |= {m[2]: MAN + m[1] for m in re.finditer(rf'href="\./(man{section}/([\w.]+)\.{section}\.html)"', text)}
    out = {}
    for full in names:
        name = full.removeprefix("c.")
        if name not in pages:
            why = "not in the repository and not in the Linux manual pages, probably from a compiler or chip header" if pages else "the manual pages were not reachable"
            out[full] = Entry("", "", "", why)
            continue
        text = fetch(pages[name], f"man/{name}.html", offline).decode("utf-8", "replace")
        parts = {m[1]: html.unescape(re.sub(r"<[^>]+>", "", m[2])) for m in re.finditer(r'<h2><a id="(\w+)".*?</h2><pre>(.*?)</pre>', text, re.S)}
        line = " ".join(parts.get("NAME", "").split()).partition(" - ")[2]
        doc = "\n\n".join(parts[k].strip("\n") for k in ("SYNOPSIS", "DESCRIPTION", "RETURN_VALUE") if k in parts)
        out[full] = Entry(line, pages[name], doc, "" if line else "the manual page has no name line or was not reachable")
    return out


def lookup(names, python="", sites=None, offline=False) -> dict:
    """Give the one-liner, the web page and the full text of every library function, and what is missing."""
    out, pages = manual({n for n in names if n.startswith("c.")}, offline), {}
    found, about = describe({n for n in names if not n.startswith("c.")}, python)
    for full, (text, home, doc, why) in found.items():
        root = full.split(".")[0]
        site = "python" if root in sys.stdlib_module_names or root == "builtins" else root
        if site not in pages:
            urls, start = addresses(site, about.get(root, ["", []]), sites or {})
            if site == "python":
                urls, start = addresses(site, about.get("python", ["3", []]), sites or {})
            pages[site] = (*index(site, urls, offline), start)
        known, base, start = pages[site]
        plain = full.removeprefix("builtins.")
        url = known.get(plain) or known.get(home) or known.get(plain.rpartition(".")[0], "")
        gaps = [why] if why else []
        if not why and not text:
            gaps.append(OWN)
        if not why and not url:
            url = start or base
            gaps.append(f"not in the index of {base}" if known else f"{site} has no function index online, " +
                        ("the link opens its start page" if start else "add a site under [docs] in the settings"))
        out[full] = Entry(text, url, doc, ", ".join(gaps))
    return out
