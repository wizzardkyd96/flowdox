"""Tests on the two small example projects, one in Python and one in C."""
import copy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import flowdox
from flowdox import check
from flowdox.cli import main
from flowdox.flow import Box, If, Loop, fold
from flowdox.library import Entry
from flowdox.model import Project
from flowdox.page import build
from flowdox.report import findings, to_fix

HERE = Path(__file__).resolve().parent.parent
KETTLE = "example/kettle/kettle.c"
VIZ = (Path(flowdox.__file__).parent / "viz" / "node_modules").exists() and shutil.which("node") or shutil.which("dot")
needs_graphviz = pytest.mark.skipif(not VIZ, reason="Graphviz is not installed")


@pytest.fixture(autouse=True)
def no_web(monkeypatch):
    """Never ask a web site in a test."""
    monkeypatch.setattr("flowdox.library.index", lambda site, urls, offline: ({"math.floor": urls[0] + "math.html"}, urls[0]))
    monkeypatch.setattr("flowdox.library.manual", lambda names, offline: {
        n: Entry("one line", "https://man/" + n, "", "") if n != "c.memset" else Entry("", "", "", "not there") for n in names})


@pytest.fixture
def project():
    """Load the Python example."""
    return Project(HERE / "example" / "flowdox.toml")


@pytest.fixture(scope="module")
def kettle():
    """Load the C example."""
    return Project({"root": str(HERE), "folders": ["example/kettle/"]})


def flat(steps):
    """List all boxes of a step tree with the branch they are in."""
    out = []
    for e in steps:
        if isinstance(e, Box):
            out.append(("box", e.kind, " ".join(e.text)))
        elif isinstance(e, If):
            out += [("if", "", " ".join(e.test.text)), *flat(e.yes), ("else", "", ""), *flat(e.no), ("endif", "", "")]
        elif isinstance(e, Loop):
            out += [("loop", "", " ".join(e.head.text)), *flat(e.body), ("endloop", "", "")]
    return out


def test_every_statement_is_drawn_once(project, kettle):
    """The finished drawings hold every line once, in both languages."""
    for p in (project, kettle):
        assert [check.drawn(p, rel, q)[1] for rel, q, _ in p.every()] == [[]] * 4


def break_it(p, q, how):
    """Give a project whose drawing of function q is wrong."""
    bad = copy.copy(p)
    bad.verdict = {}
    old = p.flow

    def flow(rel, name):
        """Draw like before, only q is changed."""
        steps = copy.deepcopy(old(rel, name))
        if name == q:
            how(steps)
        return steps
    bad.flow = flow
    return bad


def swap(steps):
    """Swap yes and no of the last condition."""
    e = [x for x in check.conditions(steps)][-1]
    e.yes, e.no = e.no, e.yes


def turn(steps):
    """Swap the first two steps after the start."""
    steps[1], steps[2] = steps[2], steps[1]


def drop(steps):
    """Forget the last step."""
    steps.pop()


def forget(p, lines):
    """Let flowdox itself overlook some lines, so that only the other tool can find that they are not drawn."""
    old = check.drawn
    return lambda q, rel, name: (old(q, rel, name)[0] - lines, []) if q is p else old(q, rel, name)


def test_python_statements(project, monkeypatch):
    """coverage.py counts the same statements, and finds one that flowdox itself overlooks."""
    pytest.importorskip("coverage")
    from flowdox import check_py
    good = check_py.statements(project)
    assert good.same == 4 and not good.wrong
    assert "line 25 is missing" in check_py.statements(break_it(project, "total", drop)).wrong[0][1]
    monkeypatch.setattr(check_py, "drawn", forget(project, {25}))
    assert "line 25 is a statement for coverage.py" in check_py.statements(project).wrong[0][1]


def test_c_statements_and_sides(kettle, monkeypatch):
    """Clang sees the same statements and the same yes and no, and finds a forgotten line and swapped branches."""
    pytest.importorskip("clang")
    from flowdox import check_c
    once, sides = check_c.clang(kettle)[:2]
    assert once.same == 3 and not once.wrong and "this build leaves out line" in once.look[0][1]
    assert sides.same and not sides.wrong
    real = check.drawn
    monkeypatch.setattr(check_c, "drawn", lambda q, rel, name: real(kettle, rel, name))       # an if without a yes cannot be drawn
    assert "the other way round" in check_c.clang(break_it(kettle, "cool_down", swap))[1].wrong[0][1]
    monkeypatch.undo()
    line = min(check.drawn(kettle, KETTLE, "cool_down")[0])
    monkeypatch.setattr(check_c, "drawn", forget(kettle, {line}))
    assert any(f"line {line} is a statement for Clang" in t for _, t in check_c.clang(kettle)[0].wrong)


def test_python_order(project):
    """PythonTA agrees with the drawing, and finds steps in the wrong order."""
    pytest.importorskip("python_ta")
    from flowdox import check_py
    sides, order = check_py.order(project)
    assert order.same == 4 and sides.same == 3 and not order.wrong and not sides.wrong
    assert "PythonTA" in check_py.order(break_it(project, "total", turn))[1].wrong[0][1]
    assert "the other way round" in check_py.order(break_it(project, "total", swap))[0].wrong[0][1]


def test_python_calls_and_imports(project):
    """pyreverse and pyan see the same lines between files and functions."""
    pytest.importorskip("pyan")
    pytest.importorskip("pylint")
    from flowdox import check_py
    assert (check_py.imports(project).same, check_py.calls(project).same) == (1, 2)


def test_c_order(kettle):
    """GCC agrees with goto, switch and do loops, finds steps in the wrong order, and an #if stays marked as not verified."""
    from flowdox import check_c
    if not kettle.gcc:
        pytest.skip("GCC is not installed")
    good = check_c.order(kettle)
    assert good.same == 3 and not good.wrong and "leaves out line" in good.look[0][1]
    assert check_c.order(break_it(kettle, "cool_down", turn)).wrong
    assert check_c.order(break_it(kettle, "kettle_run", turn)).wrong


def test_clang_is_not_taken_for_gcc(kettle, monkeypatch):
    """When gcc is Clang under another name, the next real GCC is used, and without one the reason is given."""
    from flowdox import check_c, model
    monkeypatch.setattr(kettle, "compiler", "gcc")
    monkeypatch.setattr(model.shutil, "which", lambda name: name if name in ("gcc", "gcc-16") else None)
    says = {"gcc": "Apple clang version 21.0.0", "gcc-16": "gcc-16 (Homebrew GCC 16.2.0) 16.2.0"}
    monkeypatch.setattr(model.subprocess, "run", lambda a, **_: subprocess.CompletedProcess(a, 0, says[a[0]], ""))
    find = model.Project.gcc.func                                      # the search itself, without the remembered result
    assert find(kettle) == "gcc-16"
    monkeypatch.setattr(model.shutil, "which", lambda name: None)
    assert find(kettle) == ""
    monkeypatch.setattr(kettle, "gcc", "")
    assert "Apple's Clang" in check_c.gcc_graphs(kettle, "kettle.c", [])[1]


def test_c_clang(kettle):
    """Clang sees the same include and the same calls."""
    pytest.importorskip("clang")
    from flowdox import check_c
    files, calls = check_c.clang(kettle)[2:]
    assert (files.same, calls.same) == (1, 3) and not files.wrong and not calls.wrong


def test_nothing_is_called_checked_without_a_tool(project, kettle, monkeypatch):
    """When a tool is missing, its functions are listed as not verified."""
    from flowdox import check_c, check_py
    monkeypatch.setitem(sys.modules, "python_ta.cfg", None)
    monkeypatch.setattr(kettle, "gcc", "")
    monkeypatch.setitem(sys.modules, "coverage.parser", None)
    monkeypatch.setitem(sys.modules, "clang", None)
    for part in (check_py.statements(project), check_py.order(project)[1], check_c.order(kettle), check_c.clang(kettle)[0]):
        assert part.same == 0 and len(part.look) == 4 and not part.wrong


def test_else_if_inside_ifdef(tmp_path):
    """Every else-if between #ifdef and #endif says that it is compiled only then."""
    (tmp_path / "a.c").write_text("int f(int a)\n{\n    if (a == 1) {\n        a = 2;\n    }\n#ifdef X\n    else if (a == 2) {\n        a = 3;\n    }\n"
                                  "    else if (a == 3) {\n        a = 4;\n    }\n#endif\n    else if (a == 4) {\n        a = 5;\n    }\n    return a;\n}\n")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    texts = [" ".join(" ".join(e.test.text).split()) for e in check.conditions(Project({"root": str(tmp_path), "folders": [""]}).flow("a.c", "f"))]
    assert texts == ["a == 1?", "compiled with #ifdef X and a == 2?", "compiled with #ifdef X and a == 3?", "a == 4?"]


def test_end_script(project):
    """Only the script that nothing imports is an end script."""
    assert project.ends() == (["example/shop/receipt.py"], [])


def test_one_liner_states(project):
    """A missing docstring is found."""
    assert project.line("example/shop/receipt.py", "forgotten")[1] == "missing"
    assert project.line("example/shop/prices.py", "total") == ("Add up the prices of all items.", "written")


@needs_graphviz
def test_page(project):
    """Library function and own function get hover texts, and two runs give the same page."""
    page = build(project)
    assert page == build(project)
    assert '"math.floor": ["math.floor()"' in page and "math.html" in page
    assert '"example/shop/prices.py::price"' in page


def test_fold_keeps_text():
    """Breaking a line loses no character except spaces at the break."""
    line = 'value = np.median(np.asarray(table["a very long column name"], float)[mask], axis=0)'
    assert "".join("".join(fold(line, 30)).split()) == "".join(line.split())
    assert max(map(len, fold(line, 30))) <= 30


def test_loop_head(project):
    """The head of a loop says which kind of loop it is."""
    import ast

    from flowdox.flow import Flow
    text = "while a < b:\n    a += 1\n"
    assert Flow(text, lambda n: []).seq(ast.parse(text).body)[0].head.text == ["while a < b"]


def test_c_functions_and_comments(kettle):
    """Functions are found, and the comment comes from the source file or from the header."""
    assert not kettle.problems
    assert list(kettle.functions(KETTLE)) == ["kettle_is_cold", "kettle_heat", "cool_down", "kettle_run"]
    assert kettle.line(KETTLE, "cool_down") == ("Cool down in steps and give the number of steps.", "written")
    assert kettle.line(KETTLE, "kettle_heat") == ("Set the heat in percent, limited to 100.", "written")
    assert kettle.line(KETTLE, "kettle_is_cold")[1] == "written"
    assert kettle.line(KETTLE, "kettle_run")[1] == "missing"


def test_c_calls(kettle):
    """Calls are found also through a macro, a function pointer is no library function."""
    assert {q for _, q in kettle.reader[KETTLE].kids(KETTLE)["kettle_run"]} == {"cool_down", "kettle_heat", "kettle_is_cold"}
    assert set(kettle.reader[KETTLE].library(KETTLE, "kettle_run")) == {"memset"}
    assert set(kettle.reader[KETTLE].library(KETTLE, "cool_down")) == {"floorf"}


def test_c_switch(kettle):
    """Fall through, a case inside #if, default and goto are drawn as they work."""
    steps = flat(kettle.flow(KETTLE, "kettle_run"))
    texts = [" ".join(t.split()) for _, _, t in steps]
    boil = texts.index("mode is KETTLE_BOIL?")
    assert steps[boil + 2][2] == "goes on in 'case KETTLE_KEEP_WARM'"
    assert any(t.startswith("compiled with #if defined( WITH_DESCALE) and mode is KETTLE_DESCALE?") for t in texts)
    assert "mode: any other value" in " ".join(texts) and "goto: goes on at 'out:'" in texts
    assert any(t.startswith("compiled with #ifdef WITH_LOG and s_heat > 90?") for t in texts)


def test_c_loops(kettle):
    """A do loop says that the body comes first, an empty body gets a box."""
    steps = flat(kettle.flow(KETTLE, "cool_down"))
    assert any(k == "loop" and t.startswith("do (at least once), again while") for k, _, t in steps)
    assert ("box", "jump") in {s[:2] for s in steps}
    assert "nothing to do" in [t for _, _, t in flat(kettle.flow(KETTLE, "kettle_run"))]


def test_sheets_repeat_nothing(tmp_path):
    """A long switch is cut into sheets that all fit, no step is lost or drawn twice."""
    from flowdox.layout import H, W, Sheets
    steps = [Box("step", ["last"], [999])]
    for i in reversed(range(60)):
        steps = [If(Box("if", [f"value is {i}?"], [i]), [Box("step", ["x" * 40], [100 + i]), Loop(Box("loop", ["for"], [200 + i]), [Box("step", ["y" * 44], [300 + i])])], steps)]
    blocks = Sheets("t").run([Box("start", ["f()"]), *steps])
    svg = "".join(b.svg for b in blocks)
    assert all(b.l + b.r <= W + 1 and b.h <= H + 1 for b in blocks) and "@" not in svg
    for n in [999, *(k + i for k in (0, 100, 200, 300) for i in range(60))]:
        assert svg.count(f'data-l="{n}"') == 1


def test_report(kettle):
    """The report names the place of every gap."""
    kettle.load_libs()
    parts = dict((t, r) for t, _, r in findings(kettle))
    assert (f"{KETTLE}:41", "kettle_run") in parts["No one-line description"]
    assert any("memset" in t for _, t in parts["Library functions without link or description"])
    assert to_fix(findings(kettle))


@needs_graphviz
def test_command(tmp_path, capsys, monkeypatch):
    """The command works on a folder without settings, saves everything and never writes into the code base by itself."""
    assert main([str(HERE / "example" / "kettle"), "--out", str(tmp_path), "--check"]) == 1
    assert {f.name for f in tmp_path.iterdir()} == {"index.html", "report.md", "descriptions"}
    assert "Cool down in steps" in (tmp_path / "descriptions" / "project" / "A1_kettle.c.md").read_text(encoding="utf-8")
    assert (tmp_path / "descriptions" / "library" / "c.md").exists()
    assert "ok  Drawing differs from the code: 0" in capsys.readouterr().out
    monkeypatch.chdir(HERE)
    assert main(["example/kettle"]) == 2
    assert main([str(tmp_path)]) == 2


def test_virtual_environment_is_skipped(tmp_path):
    """Installed packages in a virtual environment inside the repository are not files of the project."""
    from flowdox.model import tracked
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for f in ("shop.py", "env/pyvenv.cfg", "env/lib/package.py", "environment.py"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("", encoding="utf-8")
    assert tracked(tmp_path) == ["environment.py", "shop.py"]
