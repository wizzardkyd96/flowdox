"""Records images/demo.mp4 and images/demo.gif from the real demo: real page, real terminal output, real web site.

Run it with: uv run --with playwright --with pygments --with ".[check]" python docs/record_demo.py
It needs Microsoft Edge, ffmpeg and the internet. Only the stage is drawn here: titles, captions, frames, typing and cursor.
"""
import html
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import PythonLexer, TOMLLexer

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "example"))
import demo  # noqa: E402  the texts of the example come from the demo itself

FPS, W, H = 30, 1280, 720
X, Y, BAR, WIN_W, WIN_H = 60, 112, 38, 1160, 530           # the window: place, title bar, size of its content
PAGE_W = 1280                                               # width of the page inside the window
FULL = WIN_W / PAGE_W
CMD = "flowdox walk --out page --check"
FRUITS = "flowdox example/fruits/flowdox.toml --out results --check"
CSS = """*{box-sizing:border-box}body{margin:0;width:1280px;height:720px;background:#0b0f14;font-family:'Segoe UI',Arial;overflow:hidden;color:#fff}
#cap{position:absolute;left:60px;top:0;width:1160px;height:104px;display:flex;align-items:center;font-size:38px;font-weight:600}
em{font-style:normal;color:#ffb454}#win{position:absolute;left:60px;top:112px;width:1160px;height:568px;border-radius:9px;overflow:hidden;background:#fff;color:#222}
#bar{height:38px;background:#dfe3e8;display:flex;align-items:flex-end;gap:6px;padding:0 12px;font-size:15px}#bar b,#bar i{padding:6px 14px;font-weight:normal;font-style:normal;border-radius:7px 7px 0 0}
#bar b{background:#fff}#bar i{opacity:.55}#bar span{color:#667;padding:6px}#body{position:relative;height:530px;overflow:hidden}
iframe{border:0;width:1280px;height:960px;transform-origin:0 0;display:block}#body img{width:1160px;display:block}
.code{font:20px/25px Consolas,monospace;padding:12px 26px;white-space:pre}.code div{height:25px;padding:0 6px;border-radius:3px}.code .new{background:#d9f2d9}.caret{display:inline-block;width:2px;height:20px;background:#d9720b;vertical-align:-4px}
.term{background:#15191e;color:#dfe5ea;height:100%;font:17px/23px Consolas,monospace;padding:14px 22px;white-space:pre}.term div{height:23px}.f{color:#ffb454}.o{color:#8fce8f}
#card{position:absolute;inset:0;display:none;flex-direction:column;justify-content:center;padding:0 130px;background:#0b0f14}#card h1{font-size:104px;margin:0;line-height:1.1}#card p{font-size:42px;margin:14px 0 0;line-height:1.35}
#card code{align-self:flex-start;background:#ffb454;color:#111;font:32px Consolas,monospace;padding:12px 22px;border-radius:8px;margin-top:34px}#card small{font-size:26px;color:#9fb0c0;margin-top:26px}
.ring{position:absolute;border:4px solid #ff8a1f;border-radius:12px;box-shadow:0 0 0 3px #ff8a1f44;z-index:8;pointer-events:none}
#cur{position:absolute;left:0;top:0;width:30px;z-index:9;pointer-events:none;display:none}""" + HtmlFormatter().get_style_defs(".code")
STAGE = f"""<!DOCTYPE html><meta charset="utf-8"><style>{CSS}</style><div id="scene"><div id="cap"></div><div id="win"><div id="bar"></div><div id="body"></div></div>
<div id="card"></div><div id="rings"></div><svg id="cur" viewBox="0 0 24 24"><path d="M4 2l15 12-7 1 4 7-3 1-4-7-5 5z" fill="#111" stroke="#fff" stroke-width="1.4"/></svg></div>
<script>const $=i=>document.getElementById(i);
const put=(i,h)=>$(i).innerHTML=h;const css=(i,k,v)=>$(i).style[k]=v;
function rings(rs,o){{put('rings',rs.map(r=>`<div class="ring" style="left:${{r[0]-9}}px;top:${{r[1]-5}}px;width:${{r[2]+18}}px;height:${{r[3]+10}}px;opacity:${{o}};transform:scale(${{1.25-.25*o}})"></div>`).join(''))}}
function rows(q,from,to){{const e=[...document.querySelectorAll(q)].slice(from,to).map(x=>{{const r=document.createRange();r.selectNodeContents(x);return r.getBoundingClientRect()}}).filter(r=>r.width);
const l=Math.min(...e.map(r=>r.left)),t=Math.min(...e.map(r=>r.top));return[l,t,Math.max(...e.map(r=>r.right))-l,Math.max(...e.map(r=>r.bottom))-t]}}</script>"""


def smooth(t: float) -> float:
    """Start and stop a movement softly."""
    return t * t * (3 - 2 * t)


class Film:
    """The stage, the camera, the mouse and the pictures taken so far."""

    def __init__(self, page, out: Path):
        """Start with an empty stage."""
        self.page, self.out, self.shots, self.at, self.cam, self.frame = page, out, [], (1050, 600), (FULL, 0, 0), None

    def js(self, code: str, *args):
        """Run something on the stage."""
        return self.page.evaluate(f"a=>{{{code}}}", list(args))

    def hold(self, seconds: float):
        """Keep the picture for a while. One picture is enough, nothing moves."""
        name = self.out / f"{len(self.shots):05}.png"
        self.page.screenshot(path=name)
        self.shots.append((name, max(1, round(seconds * FPS))))

    def play(self, seconds: float, step):
        """Take a picture for every step of a movement, step gets 0 to 1."""
        n = max(1, round(seconds * FPS))
        for k in range(1, n + 1):
            step(smooth(k / n))
            self.hold(1 / FPS)

    def fade(self, show: bool):
        """Fade the whole scene in or out."""
        self.play(0.35, lambda t: self.js("css('scene','opacity',a[0])", t if show else 1 - t))

    def say(self, caption: str):
        """Change the caption at the top and remove the frames."""
        self.js("put('cap','<span>'+a[0]+'</span>');rings([],0)", caption)

    def scene(self, caption: str, bar: str, body: str):
        """Go to another scene: fade out, change, fade in."""
        if self.shots:
            self.fade(False)
        self.say(caption)
        self.js("css('card','display','none');css('cur','display','none');put('bar',a[0]);put('body',a[1])", bar, body)
        self.page.wait_for_timeout(500 if "<iframe" in body or "<img" in body else 30)

    def card(self, *parts):
        """Show a title card, one part after the other. Every part is (html, seconds)."""
        if self.shots:
            self.fade(False)
        self.js("rings([],0);css('cur','display','none');css('card','display','flex');put('card',a[0])", "".join(p for p, _ in parts))
        self.js("for(const e of $('card').children)e.style.opacity=0")
        self.js("css('scene','opacity',1)")
        for i, (_, seconds) in enumerate(parts):
            self.play(0.4, lambda t: self.js("$('card').children[a[0]].style.opacity=a[1]", i, t))
            self.hold(seconds)

    def ring(self, *rects, seconds=1.6):
        """Draw a frame around what the caption speaks of."""
        self.play(0.25, lambda t: self.js("rings(a[0],a[1])", rects, t))
        self.hold(seconds)

    def rows(self, query: str, start: int, end: int) -> list:
        """Give the place of some lines of code or of the terminal."""
        return self.js("return rows(a[0],a[1],a[2])", query, start, end)

    def browser(self, url: str, caption: str):
        """Show the real page in the window."""
        self.scene(caption, f"<b>Code review</b><span>{html.escape('/'.join(url.split('/')[-2:]))}</span>", f'<iframe src="{url}"></iframe>')
        self.frame, self.at = self.page.frames[-1], (1050, 600)
        self.camera(FULL, 0, 0)
        self.js("css('cur','display','block');css('cur','transform',`translate(${a[0]-5}px,${a[1]-3}px)`)", *self.at)
        self.fade(True)

    def camera(self, s, x, y):
        """Put the point x, y of the page into the corner of the window, s times as large."""
        self.cam = (s, x, y)
        self.js("document.querySelector('iframe').style.transform=`scale(${a[0]}) translate(${-a[1]}px,${-a[2]}px)`", s, x, y)

    def zoom(self, s, x, y, seconds=0.9):
        """Move the camera."""
        old, new = self.cam, (s, x, y)
        self.play(seconds, lambda t: self.camera(*(a + (b - a) * t for a, b in zip(old, new))))

    def place(self, query: str, text="", up=""):
        """Give the place on the stage of something in the page, up names a parent that is meant instead."""
        r = self.frame.evaluate("""([q,t,u])=>{let e=[...document.querySelectorAll(q)].find(e=>e.textContent.includes(t));if(u&&e)e=e.closest(u);
            if(!e)throw Error("not on the page: "+q+" "+t);const r=e.getBoundingClientRect();return[r.left,r.top,r.width,r.height]}""", [query, text, up])
        s, x, y = self.cam
        return [X + (r[0] - x) * s, Y + BAR + (r[1] - y) * s, r[2] * s, r[3] * s]

    def move(self, rect, seconds=0.7):
        """Move the real mouse and the drawn cursor to the middle of a place."""
        (a, b), x, y = self.at, rect[0] + rect[2] / 2, rect[1] + rect[3] / 2

        def step(t):
            u, v = a + (x - a) * t, b + (y - b) * t
            self.page.mouse.move(u, v)
            self.js("css('cur','transform',`translate(${a[0]-5}px,${a[1]-3}px)`)", u, v)
        self.play(seconds, step)
        self.at = (x, y)

    def terminal(self, output: str, caption: str, cmd=CMD):
        """Type the command and show what it printed."""
        bar, line = "<b>Terminal</b>", "<div>&gt; {}</div>"
        self.scene(caption, bar, f'<div class="term">{line.format("")}</div>')
        self.fade(True)
        for k in range(1, len(cmd) + 1):
            self.js("put('body',a[0])", f'<div class="term">{line.format(cmd[:k] + "_")}</div>')
            self.hold(1 / FPS)
        self.hold(0.3)
        rows = [f'<div class="{"f" if r.startswith(("FIX", "      walk.py")) else "o" if r.startswith("ok") else ""}">{html.escape(r)}</div>' for r in output.splitlines()]
        self.js("put('body',a[0])", f'<div class="term">{line.format(cmd)}<div></div>{"".join(rows)}</div>')
        self.hold(0.9)


def code(rows: list, new=(), caret=None, lexer=PythonLexer) -> str:
    """Colour code. New lines get a green background, caret is (line, column) of the text cursor."""
    paint = lambda t: highlight(t, lexer(stripnl=False, ensurenl=False), HtmlFormatter(nowrap=True)).rstrip("\n") if t.strip() else html.escape(t)
    out, whole = [], paint("\n".join(rows)).split("\n")              # all at once, for a docstring of several lines
    whole += [""] * (len(rows) - len(whole))                        # empty lines at the end
    for i, r in enumerate(rows):
        text = whole[i] if not caret or caret[0] != i else paint(r[:caret[1]]) + '<span class="caret"></span>' + paint(r[caret[1]:])
        out.append(f'<div class="{"new" if i in new else ""}">{text}</div>')
    return f'<div class="code">{"".join(out)}</div>'


def write(film: Film, rows: list, new: set, at: int, text: str, column=None, speed=2):
    """Type one line of code letter by letter: a new line, or more text in the line that is there."""
    if column is None:
        rows.insert(at, "")
        moved, column = {i + (i >= at) for i in new}, 0
        new.clear()
        new.update(moved)
    new.add(at)
    before, behind, indent = rows[at][:column], rows[at][column:], len(text) - len(text.lstrip())
    for k in [*range(indent + 1, len(text), speed), len(text)]:
        rows[at] = before + text[:k] + behind
        film.js("put('body',a[0])", code(rows, new, (at, column + k)))
        film.hold(1 / FPS)


def draw(base: Path, cmd=CMD) -> str:
    """Run flowdox and give what it printed, without the paths at the end."""
    r = subprocess.run([sys.executable, "-m", *cmd.split()], cwd=base, capture_output=True, text=True, encoding="utf-8")
    return r.stdout.split(str(base))[0].rstrip()


def number(output: str, text: str) -> int:
    """Find a line of the output, counted like the lines on the stage."""
    return 2 + next(i for i, r in enumerate(output.splitlines()) if text in r)


def steps_and_topics(f: Film, base: Path):
    """Play the second part: sort a bigger project into steps and topics, with the example of the fruits."""
    output, fruits = draw(base, FRUITS), base / "example" / "fruits"
    f.card(("<p>A bigger project works in <em>steps</em>:</p>", 0.6), ("<p>load, extract features, train, evaluate, plot.</p>", 1.3), ("<p>You can sort the drawing the same way.</p>", 1.5))

    head, *scripts = (fruits / "flowdox.toml").read_text(encoding="utf-8").split("[[script]]")
    plain = lambda text: [r for r in text.splitlines() if r.strip() and not r.startswith("#")]
    head = plain(head.split("[dataflow.texts]")[0])
    rows = [r for r in head if r.startswith("folders")] + [""] + head[head.index("[dataflow]"):]
    for topic in ("Fruits", "Average", "Neighbours"):              # the first script of three topics, more does not fit
        rows += ["", "[[script]]", *plain(next(s for s in scripts if f'group = "{topic}"' in s))]
    f.scene("One small <em>settings file</em> says how.", "<b>flowdox.toml</b><span>the most important lines</span>", code(rows, lexer=TOMLLexer))
    f.fade(True)
    f.hold(0.9)
    at = lambda start: [f.rows(".code div", i, i + 1) for i, r in enumerate(rows) if r.startswith(start)]
    f.say("The <em>steps</em>: your folders, in the order the data goes.")
    f.ring(*at("rows"), seconds=2.0)
    f.say("The <em>topic</em> of each script: any name you like.")
    f.ring(*at("group"), seconds=2.0)

    rows = (fruits / "train" / "train_neighbours.py").read_text(encoding="utf-8").splitlines()[:12]
    f.scene("Each script says what it <em>reads</em> and <em>saves</em>.", "<b>train_neighbours.py</b>", code(rows))
    f.fade(True)
    f.ring(*at("Reads:"), *at("Saves:"), seconds=2.0)

    f.terminal(output, "The same command, now with the settings file.", FRUITS)
    n = number(output, "Arrows of the data flow")
    f.say("Every arrow is <em>compared with the code</em>.")
    f.ring(f.rows(".term div", n, n + 1), seconds=1.7)

    f.browser((base / "results" / "index.html").as_uri(), "A row is a <em>step</em> ...")
    sheet = "section.on "
    f.move(f.place(sheet + ".row", "FEATURES"))
    f.ring(f.place("#tip"), *(f.place(sheet + ".row", r) for r in ("LOAD", "TRAIN")), seconds=1.8)
    f.say("... and a column is a <em>topic</em>.")
    f.move(f.place(sheet + ".topic", "Neighbours"))
    f.ring(f.place("#tip"), *(f.place(sheet + ".topic", r) for r in ("Fruits", "Average", "Comparison")), seconds=1.8)
    f.say("A green box is a <em>saved file</em>, with what is in it.")
    f.move(f.place(sheet + ".k-file", "features.json"))
    f.ring(f.place("#tip"), seconds=2.0)
    f.say("Follow the arrows down <em>to the result</em>.")
    f.move(f.place("nav h3", "Comparison"), 0.5)                    # away from the drawing, this closes the hover text
    f.zoom(FULL, 0, 372, 1.6)
    f.ring(f.place(sheet + "svg g[class^=k-]", "plot_scores"), seconds=1.5)
    f.js("rings([],0)")
    f.zoom(FULL, 0, 0, 0.8)

    f.say("Open a function ...")
    f.move(f.place("nav a[href*='D1:predict_neighbours']"))
    f.page.mouse.click(*f.at)
    f.page.wait_for_timeout(100)
    f.hold(0.5)
    f.zoom(1.5, 325, 190)
    f.say("... and see the <em>value of a constant</em>.")
    f.move(f.place(sheet + ".fn", "NEIGHBOURS"))
    f.ring(f.place("#tip"), seconds=2.0)
    f.js("rings([],0)")
    f.zoom(FULL, 0, 0, 0.8)
    f.say("In doubt? <em>Open the script</em> itself.")
    f.move(f.place(sheet + ".open a", "browser"))
    f.ring(f.place(sheet + ".open a", "browser"), f.place(sheet + ".open button"), seconds=1.8)


def story(f: Film, base: Path, context):
    """Play all scenes."""
    folder, url = base / "walk", (base / "page" / "index.html").as_uri()
    first, walk = draw(base), demo.WALK.splitlines()

    f.card(("<p>A colleague hands you 30 scripts. Or an AI wrote them.</p>", 1.3), ("<p><em>What do they do?</em></p>", 1.4))
    f.card(("<h1>flowdox</h1>", 0.5), ("<p>draws your code as flowcharts you can click through.</p>", 2.0))

    f.scene("A small script with two functions.", "<b>walk.py</b>", code(walk))
    f.fade(True)
    f.hold(1.2)
    n = next(i for i, r in enumerate(walk) if "Choose the clothes" in r)
    f.say("This one has a <em>one-line description</em>.")
    f.ring(f.rows(".code div", n, n + 1))
    n = next(i for i, r in enumerate(walk) if "def feels_like" in r)
    f.say("This one has <em>none</em>.")
    f.ring(f.rows(".code div", n, n + 2))

    f.terminal(first, "One command reads the code and draws it.")
    n = number(first, "FIX")
    f.say("It lists what has <em>no description</em> ...")
    f.ring(f.rows(".term div", n, n + 2), seconds=1.8)
    n = number(first, "Checks  ")
    f.say("... and <em>checks the drawing</em> with other tools.")
    f.ring(f.rows(".term div", n, n + 6), seconds=2.0)

    f.browser(url + "#A1:advice", "Every step of a function, from top to bottom.")
    f.hold(0.7)
    f.zoom(1.5, 325, 275)
    f.hold(0.5)
    f.move(f.place("section.on .fn", "feels_like"))
    f.say("Your own function: <em>no description</em> yet.")
    f.ring(f.place("#tip"), seconds=1.7)
    f.js("rings([],0)")
    mean = f.place("section.on .fn", "statistics.mean")
    f.move(mean)
    f.say("A Python function: <em>described by Python itself</em>.")
    f.ring(f.place("#tip"), seconds=1.9)
    f.say("Click it ...")
    f.ring(mean, seconds=0.5)
    with context.expect_page() as popup:
        f.page.mouse.click(*f.at)
    site = popup.value
    site.set_viewport_size({"width": WIN_W, "height": WIN_H})
    site.wait_for_load_state("networkidle")
    site.mouse.wheel(0, -70)                                           # the heading should not stick to the edge
    site.wait_for_timeout(600)
    shot = base.parent / "site.png"
    site.screenshot(path=shot)
    r = site.locator("[id='statistics.mean']").bounding_box()
    title, address = html.escape(site.title()[:40]), html.escape(site.url)
    site.close()
    f.scene("... and you are in the <em>Python documentation</em>.", f"<b>{title}</b><span>{address}</span>", f'<img src="{shot.as_uri()}">')
    f.fade(True)
    f.ring([X + r["x"] + 4, Y + BAR + r["y"], 320, r["height"]], seconds=1.7)

    rows, new = list(walk), set()
    f.scene("Now change the code. Write the <em>description</em> ...", "<b>walk.py</b>", code(rows))
    f.fade(True)
    f.hold(0.5)
    write(f, rows, new, next(i for i, r in enumerate(rows) if "def feels_like" in r) + 1, '    """Lower the temperature when there is wind."""')
    f.hold(0.6)
    f.say("... and a new <em>condition</em>.")
    n = next(i for i, r in enumerate(rows) if "def advice" in r)
    write(f, rows, new, n, ", rain=False", rows[n].index("):"), 1)
    f.hold(0.3)
    n = next(i for i, r in enumerate(rows) if "mean = " in r)
    write(f, rows, new, n + 1, "    if rain:", speed=1)
    write(f, rows, new, n + 2, '        return "rain jacket"', speed=1)
    assert rows == demo.WALK_CHANGED.splitlines()
    f.hold(0.9)
    f.scene("Add a <em>new file</em> that uses the first one.", "<i>walk.py</i><b>week.py</b>", code([]))
    f.fade(True)
    rows, new = [], set()
    for i, r in enumerate(demo.WEEK.splitlines()):
        write(f, rows, new, i, r, speed=4)
    f.hold(0.7)

    (folder / "walk.py").write_text(demo.WALK_CHANGED, encoding="utf-8")
    (folder / "week.py").write_text(demo.WEEK, encoding="utf-8")
    second = draw(base)
    f.terminal(second, "Run the same command again.")
    n = number(second, "No one-line")
    f.say("Now <em>nothing is missing</em>.")
    f.ring(f.rows(".term div", n, n + 1), seconds=1.4)

    f.browser(url + "?2#A1:advice", "The drawing has changed too.")
    f.zoom(1.2, 270, 290)
    f.say("Here is the <em>new condition</em> ...")
    f.ring(f.place("section.on svg.sheet g[data-l]", "rain?"), f.place("section.on svg.sheet g[data-l]", "rain jacket"), seconds=1.6)
    f.js("rings([],0)")
    f.move(f.place("section.on .fn", "feels_like"))
    f.say("... and here is <em>your description</em>.")
    f.ring(f.place("#tip"), seconds=1.8)
    f.say("Full view shows <em>which file uses which</em>.")
    f.zoom(FULL, 0, 0, 0.6)
    f.move(f.place("nav a", "Full view"))
    f.page.mouse.click(*f.at)
    f.page.wait_for_timeout(100)
    f.hold(0.3)
    f.ring(f.place("section.on svg.sheet g[class^=k-]", "week"), seconds=2.0)

    steps_and_topics(f, base.parent / "fruits_demo")

    f.card(("<h1>flowdox</h1>", 0.1), ("<p>See what your code does, without reading every line.</p>", 0.1), ("<code>flowdox path/to/your/repo</code>", 0.1),
           ("<small>For Python and C. Try this demo yourself: python example/demo.py</small>", 2.6))
    f.fade(False)


def main():
    """Play the demo and save it as video and GIF."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, sync_playwright() as play:
        base, shots = Path(tmp) / "flowdox_demo", Path(tmp) / "shots"
        (base / "walk").mkdir(parents=True)
        shots.mkdir()
        (base / "walk" / "walk.py").write_text(demo.WALK, encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(base / "walk")], check=True)
        shutil.copytree(HERE / "example" / "fruits", Path(tmp) / "fruits_demo" / "example" / "fruits", ignore=shutil.ignore_patterns("__pycache__", "results"))
        subprocess.run(["git", "init", "-q", str(Path(tmp) / "fruits_demo")], check=True)
        edge = play.chromium.launch(channel="msedge")
        context = edge.new_context(viewport={"width": W, "height": H}, device_scale_factor=1.5)
        page, stage = context.new_page(), Path(tmp) / "stage.html"
        stage.write_text(STAGE, encoding="utf-8")
        page.goto(stage.as_uri())
        film = Film(page, shots)
        story(film, base, context)
        edge.close()
        films = Path(tmp) / "shots.txt"
        films.write_text("".join(f"file '{n.as_posix()}'\nduration {k / FPS:.5f}\n" for n, k in film.shots) + f"file '{film.shots[-1][0].as_posix()}'\n", encoding="utf-8")
        images = HERE / "images"
        make = lambda *a: subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(films), *a])
        jobs = [make("-vf", f"fps={FPS}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart", str(images / "demo.mp4")),
                make("-vf", "fps=10,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=none", str(images / "demo.gif"))]
        assert not any([j.wait() for j in jobs])
        print(round(sum(k for _, k in film.shots) / FPS, 1), "s,", len(film.shots), "pictures", *(f"{x.name} {x.stat().st_size // 1024} KB" for x in images.glob("demo.*")))


if __name__ == "__main__":
    main()
