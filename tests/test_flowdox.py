"""Tests on the small example projects, two in Python and one in C."""
import copy
import html
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from flowdox import check
from flowdox.cli import main
from flowdox.flow import Box, If, Loop, fold
from flowdox.library import Entry
from flowdox.model import Project
from flowdox.page import build
from flowdox.pipeline import MAX_FILES, Imports, by_folder, chain, inside, pairs, start_view
from flowdox.report import findings, to_fix

HERE = Path(__file__).resolve().parent.parent
KETTLE = "example/kettle/kettle.c"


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


@pytest.fixture
def bakery():
    """Load the example with rows and columns."""
    return Project(HERE / "example" / "bakery" / "flowdox.toml")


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


def test_page(project):
    """Library function and own function get hover texts, and two runs give the same page."""
    page = build(project)
    assert page == build(project)
    assert '"math.floor": ["math.floor()"' in page and "math.html" in page
    assert '"example/shop/prices.py::price"' in page
    assert "data-src=" not in page


def test_constants(tmp_path):
    """A constant shows its value, comment and place, also when it is imported. Words in quotes and own variables are no constants."""
    (tmp_path / "oven.py").write_text('"""Oven."""\nHEAT = 200                # degrees\n# minutes\nTIME = 30\nLOW, HIGH = 1, 9\nSUM = HEAT * TIME\nTWICE = 1\nTWICE = 2\n'
                                      '# ------ part\nLIST = [' + ", ".join(["1234567"] * 20) + ']\n', encoding="utf-8")
    (tmp_path / "bake.py").write_text('"""Bake."""\nimport oven\nfrom oven import HEAT, LOW, SUM, TWICE as AGAIN\n\n\ndef bake(heat=HEAT):\n    """Bake."""\n'
                                      '    print("HEAT", heat, SUM, oven.TIME, oven.LIST, AGAIN)\n    return f"{LOW} now"\n\n\ndef own():\n    """Own."""\n    HEAT = 3\n    return HEAT\n', encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    p = Project({"root": str(tmp_path), "offline": True})
    first, step, *_ = p.flow("bake.py", "bake")
    assert first.names == {"HEAT": "const:oven.py::HEAT"}
    names = {t: k for b in p.flow("bake.py", "bake") for t, k in b.names.items() if k.startswith("const:")}
    assert set(names) == {"HEAT", "SUM", "oven.TIME", "oven.LIST", "LOW"}
    assert p.tip("const:oven.py::HEAT")[:3] == ["HEAT = 200", "degrees", "oven.py, line 2"]
    assert p.tip("const:oven.py::TIME")[:2] == ["TIME = 30", "minutes"] and p.tip("const:oven.py::LOW")[0] == "LOW = 1"
    assert p.tip("const:oven.py::SUM")[0] == "SUM = HEAT * TIME" and p.tip("const:oven.py::SUM")[4] == [["Made from", [["HEAT", "200"], ["TIME", "30"]]]]
    assert p.tip("const:oven.py::LIST")[:2] == ["LIST", ""] and p.tip("const:oven.py::LIST")[4][0][0] == "Value"
    assert not any(k.startswith("const:") for b in p.flow("bake.py", "own") for k in b.names.values())
    page = build(p)
    assert page.count('data-k="const:oven.py::HEAT"') == 1


def test_return_type(tmp_path):
    """The first box and the table of the script show the declared return type, and nothing where none is declared."""
    (tmp_path / "tea.py").write_text('"""Tea."""\n\n\ndef ready(minutes: int) -> bool:\n    """Say if the tea is ready."""\n    return minutes > 4\n\n\n'
                                     'def cups(litres) -> dict[str, list[int]]:\n    """Count."""\n    return {}\n\n\ndef pour(tea):\n    """Pour."""\n    print(tea)\n', encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    p = Project({"root": str(tmp_path), "offline": True})
    assert [p.flow("tea.py", q)[0].text for q in ("ready", "cups", "pour")] == [["ready(minutes: int) -> bool"], ["cups(litres) -> dict[str, list[int]]"], ["pour(tea)"]]
    assert "<b>ready</b>(minutes: int) -&gt; bool</code>" in build(p)


def test_open_the_script(project):
    """Above every drawing: the named editors, the browser and the path to copy. Without the setting only the last two."""
    path = project.root / "example/shop/prices.py"
    plain = build(project)
    functions = sum(not it.is_class for rel in project.review for it in project.functions(rel).values())
    assert plain.count("Open the script:") == len(project.review) + functions and ">Code<" not in plain
    assert f'href="{path.as_uri()}"' in plain and f'data-copy="{path}"' in plain
    p = Project({"root": str(project.root), "folders": ["example/shop/"], "offline": True, "editor": {"Code": "one://{path}:{line}", "Web": "https://code.test/{file}#L{line}"}})
    line, page = p.functions("example/shop/prices.py")["total"].line, build(p)
    assert p.editor == "one://{path}:{line}" and f'<a href="https://code.test/example/shop/prices.py#L{line}">Web</a>' in page


def test_editor_links(project):
    """With the setting editor, every drawing of a function knows where its lines are, and line numbers are links."""
    project.editor = "vscode://file/{path}:{line}"
    line, where = project.functions("example/shop/prices.py")["total"].line, (project.root / "example/shop/prices.py").as_posix().replace(" ", "%20")
    page = build(project)
    assert f'data-src="vscode://file/{where}:{{line}}"' in page
    assert f'<a href="vscode://file/{where}:{line}">{line}</a>' in page
    project.editor = "https://code.test/{file}#L{line}"
    assert f'href="https://code.test/example/shop/prices.py#L{line}"' in build(project)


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


def test_script_without_a_page(tmp_path):
    """A script that others use but that is not in the settings is in the report, and its hover text says why it has no link."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for f, text in {"shop.py": '"""Sell."""\nfrom prices import price\n', "prices.py": '"""Know the prices."""\ndef price():\n    """Give a price."""\n'}.items():
        (tmp_path / f).write_text(text, encoding="utf-8")
    row = {"id": "A1", "group": "A Shop"}
    p = Project({"root": str(tmp_path), "script": [{**row, "path": "shop.py"}]})
    assert p.pageless() == {"prices.py": ["shop.py"]} and "no page" in p.tip("prices.py")[2]
    p = Project({"root": str(tmp_path), "script": [{**row, "path": "shop.py"}, {**row, "id": "A2", "path": "prices.py"}]})
    assert not p.pageless() and p.tip("prices.py")[2:] == ["written", "#A2"]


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


def names(d):
    """List the arrows of a data flow by the short names of the scripts."""
    return {(d.sources.get(a) or Path(a).stem, Path(b).stem) for a, b in d.arrows}


def test_dataflow_arrows(bakery):
    """The arrows come from the docstrings."""
    d = bakery.dataflow
    assert names(d) == {("data files", "read_till"), ("data files", "count_leftovers"), ("read_till", "count_sales"), ("count_sales", "best_day"), ("count_sales", "waste"),
                        ("count_leftovers", "waste"), ("count_sales", "draw_sales"), ("best_day", "draw_sales"), ("waste", "draw_waste")}
    assert [Path(f).stem for f in d.helpers] == ["folders"] and not d.problems and not d.missing()


def wires_are_right(d):
    """Every arrow starts and ends at its box, no line runs through a box, and two lines never share a stretch."""
    from flowdox import dataflow
    w = dataflow.arrange(d)[0]
    assert sorted((a, b) for _, a, b, _ in w.paths) == sorted(d.arrows)
    owner = {}
    for net, a, b, pts in w.paths:
        (l, _, r, _), (tl, top, tr, _) = w.boxes[net[1]], w.boxes[b]
        end, before = (w.boxes[b][3], 1) if w.boxes[a][3] >= w.boxes[b][3] else (top, -1)       # not lower: from below
        assert tl < pts[-1][0] < tr and pts[-1][1] == end and pts[-2] == (pts[-1][0], end + before)
        mine = {q for n, _, _, other in w.paths if n == net and other is not pts for q in other}
        assert pts[0] in mine or l < pts[0][0] < r and pts[0][1] == w.boxes[net[1]][3]
        assert not w.wall & set(pts[1:-1])
        for link in zip(pts, pts[1:]):
            assert owner.setdefault(frozenset(link), net) == net
    assert all(0 < x for _, _, _, pts in w.paths for x, _ in pts)                           # no line on the edge of the drawing
    dots = {q: net for net, q in w.dots()}
    assert all(net == dots[q] for net, _, _, pts in w.paths for q in pts if q in dots)      # no other line passes through a dot
    for net, _, _, pts in w.paths:                                                          # lines of two nets only cross, none turns there
        others = {q for n, _, _, o in w.paths if n != net for q in o}
        assert not others & set(dataflow.corners(pts))
    pieces = w.pieces()                                                                     # cut at every split, nothing lost, nothing twice
    assert sorted(x for n, _, _, pts in pieces for x in zip(pts, pts[1:])) == sorted(x for links in w.links.values() for x in links)
    for net, a, b, pts in w.paths:
        assert [bs for n, _, bs, q in pieces if n == net and q[-1] == pts[-1]] == [(b,)]
    return w


def test_dataflow_lines(bakery):
    """The lines of the example are placed right, with a dot at both places where a line splits."""
    assert len(wires_are_right(bakery.dataflow).dots()) == 2


def test_dataflow_shows_what_a_line_carries(bakery):
    """A line lists data, functions and constants with their one-liners, the part before a split everything behind it."""
    d, b = bakery.dataflow, "example/bakery/"
    assert d.saved(b + "count/count_sales.py") == {"sold.json": [b + "compare/best_day.py", b + "draw/draw_sales.py", b + "compare/waste.py"]}
    assert d.saved(b + "read/read_till.py") == {}
    assert d.carries("source:data files", [b + "read/read_till.py"]) == [("Data", [["till.csv", "one line per sale, with day, item and pieces"]])]
    assert d.carries(b + "read/read_till.py", [b + "count/count_sales.py"]) == [("Functions", [["read_till()", "Give one (day, item, pieces) per line of the till."]])]
    assert d.carries(b + "count/count_leftovers.py", [b + "compare/waste.py"]) == [("Data", [["left.json", "pieces left over per day"]])]
    assert d.carries(b + "count/count_sales.py", (b + "compare/best_day.py", b + "compare/waste.py")) == [("Data", [["sold.json", "sold pieces per day"]])]


def test_dataflow_through_a_helper(tmp_path):
    """A function that is used through a helper is listed, an unused one of the same helper is not."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for f, text in {"r0/get.py": '"""Get."""\nLIMIT = 3\ndef load():\n    """Load it."""\ndef other():\n    """Do more."""\n', "help.py": "from r0.get import load, other\ndef both():\n    load()\ndef never():\n    other()\n",
                    "r1/use.py": '"""Use.\n\nReads: notes.txt, numbers (r0/get.py)\n"""\nfrom help import both\nfrom r0.get import LIMIT\ndef main():\n    both()\n'}.items():
        (tmp_path / f).parent.mkdir(exist_ok=True)
        (tmp_path / f).write_text(text, encoding="utf-8")
    d = Project({"root": str(tmp_path), "dataflow": {"rows": ["r0", "r1"]}}).dataflow
    assert d.carries("r0/get.py", ["r1/use.py"]) == [("Functions", [["load()", "Load it."]]), ("Constants", [["LIMIT", ""]])]
    assert not d.files                                                 # notes.txt is not said to be written by get.py


def test_dataflow_saved_files(tmp_path):
    """The same file name in two folders is two files, the same file written with fewer folders is one."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    first = '"""Do it.\n\nSaved: x/out/list.json   all days\n       (more about it)\n       days/<n>.csv   one day\n"""\n'
    for f, reads in {"r0/a.py": "", "r1/b.py": "out/list.json, days/<n>.csv", "r2/c.py": "nights/<n>.csv, list.json, days/<n>.csv"}.items():
        (tmp_path / f).parent.mkdir(exist_ok=True)
        (tmp_path / f).write_text(f'"""Do it.\n\nReads: {reads} written by r0/a.py\n"""\n' if reads else first, encoding="utf-8")
    d = Project({"root": str(tmp_path), "dataflow": {"rows": ["r0", "r1", "r2"]}}).dataflow
    assert list(d.saved("r0/a.py").items()) == [("out/list.json", ["r1/b.py", "r2/c.py"]), ("days/<n>.csv", ["r1/b.py", "r2/c.py"]), ("nights/<n>.csv", ["r2/c.py"])]
    assert d.carries("r0/a.py", ["r2/c.py"]) == [("Data", [["list.json", "all days"], ["days/<n>.csv", "one day"], ["nights/<n>.csv", ""]])]
    assert ("r0/a.py:1", "saved file nights/<n>.csv") in d.missing() and ("r0/a.py:1", "saved file days/<n>.csv") not in d.missing()


def test_dataflow_what_is_inside_a_file(tmp_path):
    """The lists below a saved file are on its lines and on the box of the script that saves it, those of a read file are not."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    texts = {"r0/a.py": "Reads: raw.csv  the kettle\n           Signals: steam\n\nSaved:\n    tea.json   one cup\n        Signals: water level,\n            heat\n        Events: kettle clicks\n    list.json  all cups\n        (in order)",
             "r1/b.py": "Reads: tea.json, list.json written by r0/a.py\n\nOutputs:\n    cup.png  one cup over time\n        Panels: heat, water level"}
    for f, text in texts.items():
        (tmp_path / f).parent.mkdir()
        (tmp_path / f).write_text(f'"""Do it.\n\n{text}\n"""\n', encoding="utf-8")
    d = Project({"root": str(tmp_path), "dataflow": {"rows": ["r0", "r1"]}}).dataflow
    tea = ["tea.json", "one cup", [["Signals", "water level, heat"], ["Events", "kettle clicks"]]]
    assert d.carries("r0/a.py", ["r1/b.py"]) == [("Data", [tea, ["list.json", "all cups"]])]
    assert d.tip("r0/a.py")[-1] == [("Saves", [tea, ["list.json", "all cups"]])]
    assert d.tip("r1/b.py")[-1] == [("Saves", [["cup.png", "one cup over time", [["Panels", "heat, water level"]]]])]


def test_dataflow_several_sources(tmp_path):
    """Every kind of raw data has its own box, with an arrow to the scripts that name it and only its own files on the arrow."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    texts = {"r0/a.py": "Reads: till (csv) and the stock list\n       sales.csv  what the till printed\n       stock.txt  the stock list of the morning\n\nSaves: a_name_for_every_single_day.json  all days",
             "r0/b.py": "Reads: stock list, not the tills", "r1/c.py": "Reads: a_name_for_every_single_day.json written by r0/a.py"}
    for f, text in texts.items():
        (tmp_path / f).parent.mkdir(exist_ok=True)
        (tmp_path / f).write_text(f'"""Do it.\n\n{text}\n"""\n', encoding="utf-8")
    for f in ("units.py", "colours.py"):
        (tmp_path / f).write_text('"""Help."""\n', encoding="utf-8")
    scripts = [{"id": f"A{i}", "group": "A Shop", "path": f} for i, f in enumerate(texts)]
    scripts += [{"id": "S1", "group": "S Units", "path": "units.py", "helper": True}, {"id": "L1", "group": "L Look", "path": "colours.py", "helper": True}]
    p = Project({"root": str(tmp_path), "script": scripts, "dataflow": {"rows": ["r0", "r1"], "source": ["till (csv)", "stock list"], "texts": {"stock list": "what is there"}}})
    d, till, stock = p.dataflow, "source:till (csv)", "source:stock list"
    assert d.arrows == [(till, "r0/a.py"), (stock, "r0/a.py"), (stock, "r0/b.py"), ("r0/a.py", "r1/c.py")]
    assert d.carries(till, ["r0/a.py"]) == [("Data", [["sales.csv", "what the till printed"]])]
    assert d.carries(stock, ["r0/a.py"]) == [("Data", [["stock.txt", "the stock list of the morning"]])]
    assert ("settings:1", "box till (csv), under [dataflow.texts]") in d.missing()
    assert list(d.part("r0/b.py", "1:", lambda f: set()).sources) == [stock]
    wires_are_right(d)
    from flowdox.dataflow import dataflow_sheet
    svg = dataflow_sheet(d)
    assert svg.count('class="k-file lbl"') == 3 and "label:shared:S Units" in svg and ">Look</text>" in svg
    assert ">a_name_for_every_</text>" in svg and ">single_day.json</text>" in svg                  # the whole name, on two lines


def many(tmp_path, reads, rows=4, wide=6):
    """Make a project of rows with scripts that read from the scripts given by reads(row, column)."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    scripts = []
    for r in range(rows):
        (tmp_path / f"r{r}").mkdir()
        for c in range(wide):
            text = "".join(f"       f{a}{b}.csv (written by r{a}/s{a}_{b}.py)\n" if b % 2 else f"       r{a}/s{a}_{b}.py\n" for a, b in reads(r, c))
            (tmp_path / f"r{r}" / f"s{r}_{c}.py").write_text(f'"""Do something.\n\nReads: raw files\n{text}"""\n', encoding="utf-8")
            scripts.append({"id": f"R{r}{c}", "group": f"T{c // 2}", "path": f"r{r}/s{r}_{c}.py"})
    return Project({"root": str(tmp_path), "script": scripts, "dataflow": {"rows": [f"r{r}" for r in range(rows)], "source": "raw files"}})


def test_dataflow_crowded(tmp_path):
    """Many crossing arrows get more room until all of them have a way of their own."""
    wires_are_right(many(tmp_path, lambda r, c: [(r - 1, (c + k) % 6) for k in (0, 2, 5)] + ([(r - 2, c)] if r > 1 else []) if r else []).dataflow)


def test_dataflow_same_row_and_later_row(tmp_path):
    """A script stands below one of its row and column that it reads from, in another column beside it. A circle or an arrow back up is reported, not drawn."""
    d = many(tmp_path, lambda r, c: {(1, 1): [(1, 0)], (0, 3): [(2, 3)], (2, 0): [(2, 1)], (2, 1): [(2, 0)], (3, 4): [(3, 0)], (1, 5): [(1, 0)]}.get((r, c), [])).dataflow
    assert d.level["r1/s1_1.py"] == d.level["r1/s1_0.py"] + 1 and d.level["r3/s3_4.py"] == d.level["r3/s3_0.py"]
    assert ("r2/s2_3.py", "r0/s0_3.py") not in d.arrows and ("r2/s2_0.py", "r2/s2_1.py") not in d.arrows
    told = " ".join(t for _, t in d.problems)
    assert "later row" in told and "read from each other" in told and len([t for _, t in d.missing() if t.startswith(("row", "column", "box"))]) == 4 + 3 + 1
    wires_are_right(d)


def test_dataflow_is_compared_with_the_code(bakery):
    """An arrow without a trace in the code is found, and a common file name without an arrow too."""
    from flowdox.dataflow import arrows_in_code
    good = arrows_in_code(bakery, check.Part("", ""))
    assert good.same == 9 and not good.look
    b = "example/bakery/"
    bakery.dataflow.arrows.remove((b + "count/count_sales.py", b + "compare/best_day.py"))
    bakery.dataflow.arrows.append((b + "count/count_leftovers.py", b + "compare/best_day.py"))
    told = " ".join(t for _, t in arrows_in_code(bakery, check.Part("", "")).look)
    assert "no common file name" in told and "waste.py" not in told and "the same file name as example/bakery/count/count_sales.py (sold.json)" in told


def test_dataflow_of_c(tmp_path):
    """In C, the comment at the top of the file says what is read."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for f, text in {"in/a.c": '/* Get it.\n *\n * Reads: raw files\n */\nvoid a(void)\n{\n    fopen("x.txt", "r");\n}\n',
                    "out/b.c": "/* Show it.\n *\n * Reads: numbers\n *        in/a.c\n * Prints: in/none.c\n */\nvoid b(void)\n{\n}\n"}.items():
        (tmp_path / f).parent.mkdir()
        (tmp_path / f).write_text(text, encoding="utf-8")
    d = Project({"root": str(tmp_path), "dataflow": {"rows": ["in", "out"], "source": "raw files"}}).dataflow
    assert d.arrows == [("source:raw files", "in/a.c"), ("in/a.c", "out/b.c")]


def test_opening_for_writing_is_not_reading(tmp_path):
    """A script that only saves a file does not count as one that opens its data."""
    from flowdox.dataflow import opens_to_read
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for name, mode in (("a", '"w"'), ("b", 'mode="wb"'), ("c", '"rb"')):
        (tmp_path / f"{name}.py").write_text(f'def f():\n    open("x.txt", {mode})\n', encoding="utf-8")
    p = Project({"root": str(tmp_path)})
    assert [opens_to_read(p, f"{n}.py") for n in "abc"] == [False, False, True]


def test_dataflow_page(bakery, project):
    """The full view is the data flow, its boxes open the scripts. Without the settings it shows the imports, in the same style."""
    page = build(bakery)
    assert 'id="flow"' not in page and "how much was baked" not in page[:page.index("const TIPS=")]
    full = page[page.index('<section id="full">'):page.index("</section>")]
    assert 'class="topic"' in full and full.count('class="dot"') == 2
    assert '"label:column:Waste": ["Waste", "how much was baked for nothing", "written", ""]' in page and 'data-k="label:files"' in page
    assert 'data-s="example/bakery/compare/waste.py" data-k="example/bakery/compare/waste.py" data-go="#C2"' in page
    shop = build(project)
    assert 'class="topic"' not in shop and '<g class="flow" data-k="full:arrow:0"' in shop and "price()" in shop
    for text in (page, shop):                                          # every hover text that a line or a box asks for is there
        tips = json.loads(text[text.index("const TIPS=") + 11:text.index(";\nconst $=")].replace("<\\/", "</"))
        assert {html.unescape(k) for k in re.findall(r'data-k="([^"]+)"', text)} <= tips.keys()


def test_end_script_view(bakery):
    """The view of an end script has what leads to it and nothing else, with lines that are right."""
    d, b = bakery.dataflow, "example/bakery/"
    assert [Path(f).stem for f in d.ends()] == ["draw_sales", "draw_waste"]
    part = d.part(b + "draw/draw_sales.py", "0:", lambda f: chain(bakery, f))
    assert names(part) == {("data files", "read_till"), ("read_till", "count_sales"), ("count_sales", "best_day"), ("count_sales", "draw_sales"), ("best_day", "draw_sales")}
    assert part.topics == ["Sales"] and len(d.row) == 7 and len(d.arrows) == 9
    wires_are_right(part)


def test_import_view(tmp_path):
    """Imports: in a circle one line goes up, a line that repeats a longer way is only in the hover text, scripts of the same name show their folder."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for f, text in {"one/base.py": "def get():\n    pass\n", "two/base.py": "from three.b import B\nA = 1\n", "three/b.py": "from two.base import A\nfrom one.base import get\nB = 1\n",
                    "main.py": "from three.b import B\nfrom one.base import get\n"}.items():
        (tmp_path / f).parent.mkdir(exist_ok=True)
        (tmp_path / f).write_text(text, encoding="utf-8")
    p = Project({"root": str(tmp_path)})
    v = Imports(p, pairs(p, p.scripts), "x:")
    assert v.level == {"one/base.py": 1, "three/b.py": 2, "two/base.py": 3, "main.py": 3}
    assert set(v.arrows) == {("one/base.py", "three/b.py"), ("two/base.py", "three/b.py"), ("three/b.py", "two/base.py"), ("three/b.py", "main.py")}
    assert v.tip("main.py")[4] == [("Also uses", [["base.py", ""]])] and v.carries("one/base.py", ["three/b.py"])[0][0] == "Functions"
    assert v.text()["one/base.py"] == ["base", "(one)"] and v.text()["main.py"] == ["main"]
    wires_are_right(v)


def test_import_view_of_flowdox():
    """The lines of a real project are right."""
    p = Project({"root": str(HERE), "folders": ["flowdox/"]})
    wires_are_right(Imports(p, pairs(p, p.scripts), ""))


def test_c_file_and_header_are_one_box(kettle):
    """A C file and its header are one box, with a name for both and the header in the hover text."""
    boxes = pairs(kettle, kettle.scripts)
    assert boxes == {KETTLE: [KETTLE, KETTLE[:-1] + "h"]}
    v = Imports(kettle, boxes, "")
    assert v.text() == {KETTLE: ["kettle.c + .h"]} and v.tip(KETTLE)[4][0][0] == "In the same box" and v.link(KETTLE) == "#A1" and not v.arrows


def test_large_project_starts_with_folders(tmp_path):
    """With many files, the full view has one box per folder, and a click opens the folder with its neighbours."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for x, other in (("low", ""), ("mid", "from low.m0 import f\n"), ("top", "from mid.m1 import f as g\n")):
        (tmp_path / x).mkdir()
        for i in range(15):
            (tmp_path / x / f"m{i}.py").write_text(f'"""Do {i}."""\n{other}def f():\n    """Do it."""\n', encoding="utf-8")
    p = Project({"root": str(tmp_path)})
    boxes = pairs(p, p.scripts)
    v = Imports(p, by_folder(boxes), "", ["low", "mid", "top"])
    assert v.arrows == [("dir:low", "dir:mid"), ("dir:mid", "dir:top")] and v.text()["dir:low"] == ["low/", "(15 files)"] and v.link("dir:low") == "#dir:low"
    assert v.carries("dir:low", ["dir:mid"]) == [("Files", [["m0.py", "Do 0."]])]
    assert Imports(p, {"dir:a_long_folder/another_one/last": ["low/m0.py"]}, "").text() == {"dir:a_long_folder/another_one/last": [chr(8230) + "/another_one/", "last/", "(1 file)"]}
    one = Imports(p, inside(p, boxes, "mid"), "", ["low", "mid", "top"])
    assert {"from:low", "to:top"} < one.row.keys() and len(one.row) == 17 and ("mid/m1.py", "to:top") in one.arrows
    assert one.level["from:low"] < one.level["mid/m1.py"] < one.level["to:top"]
    wires_are_right(one)
    page = build(p)
    assert all(f'<section id="{x}">' in page for x in ("full", "all", "dir:low", "dir:mid", "dir:top")) and 'data-go="#dir:mid"' in page


def test_start_view(bakery):
    """The rules of the first view hold exactly at their limits."""
    p = Project({"root": str(HERE), "folders": ["example/shop/"]})
    boxes = lambda files, folders: {f"d{i % folders}/f{i}.py": [] for i in range(files)}
    assert MAX_FILES == 40 and start_view(bakery, boxes(500, 5)) == "dataflow"
    assert [start_view(p, boxes(*x)) for x in ((40, 2), (41, 2), (41, 1), (41, 20), (42, 21))] == ["files", "folders", "files", "folders", "files"]
    p = Project({"root": str(HERE), "folders": ["example/shop/"], "max_files": 5})
    assert [start_view(p, boxes(*x)) for x in ((5, 2), (6, 2))] == ["files", "folders"]
    for wrong in (0, "40", True):
        with pytest.raises(SystemExit):
            Project({"root": str(HERE), "max_files": wrong})


def test_fruits():
    """The example for machine learning runs, and its settings and docstrings are complete."""
    subprocess.run([sys.executable, "run_all.py"], cwd=HERE / "example" / "fruits", check=True, capture_output=True)
    p = Project(HERE / "example" / "fruits" / "flowdox.toml")
    d = p.dataflow
    assert not d.problems and not d.missing() and not d.lends() and [Path(f).stem for f in d.helpers] == ["folders"]
    assert d.topics == ["Fruits", "Average", "Neighbours", "Comparison"] and len(d.arrows) == 9
    f = "example/fruits/"
    assert d.carries(f + "train/train_average.py", [f + "evaluate/evaluate_models.py"]) == [
        ("Data", [["average.json", "the trained model, one average fruit per kind"]]), ("Functions", [["predict_average()", "Name the kind whose average fruit is closest."]])]
    wires_are_right(d)


def test_hotel():
    """The example with many files runs and starts with its folders, and with a higher limit it shows its files."""
    subprocess.run([sys.executable, "open_hotel.py"], cwd=HERE / "example" / "hotel", check=True, capture_output=True)
    settings = HERE / "example" / "hotel" / "flowdox.toml"
    p = Project(settings)
    boxes = pairs(p, p.scripts)
    assert len(boxes) == 17 and len(by_folder(boxes)) == 5 and start_view(p, boxes) == "folders"
    assert start_view(Project(settings, max_files=17), boxes) == "files"
    names = Imports(p, by_folder(boxes), "").text()
    assert names["dir:example/hotel/kitchen"] == ["kitchen/", "(4 files)"] and names["dir:example/hotel"] == ["hotel/", "(1 file)"]
    page = build(p)
    assert all(f'<section id="{x}">' in page for x in ("full", "all", "dir:example/hotel", "dir:example/hotel/kitchen"))


def test_code_taken_from_another_step(bakery):
    """What a script takes from another step without an arrow is noted, but nothing to fix."""
    d = bakery.dataflow
    bakery.load_libs()
    assert not d.lends()
    d.arrows = [x for x in d.arrows if not x[0].endswith("read_till.py")]
    assert [t for _, t in d.lends()] == ["read_till from example/bakery/read/read_till.py"] and not to_fix([x for x in findings(bakery) if "without an arrow" in x[0]])
