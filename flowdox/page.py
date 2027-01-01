"""Writes the review page: pipeline, script and function level, linked by clicking.

Every arrow and box comes from the readers, this module only places them on the page.
"""
import html
import json

from .dataflow import dataflow_sheet
from .flow import Box
from .layout import at, function_sheets, shape
from .model import Project
from .pipeline import Imports, by_folder, chain, folder, inside, pairs, start_view
from .tree import script_sheets

esc = html.escape
KINDS = (("start", "start, end"), ("step", "steps"), ("if", "condition ?"), ("loop", "loop"), ("call", "our own function"),
         ("file", "file read / saved"), ("error", "error raised"), ("jump", "break / continue"), ("ref", "other sheet"))
CSS = """
*{box-sizing:border-box}body{margin:0;display:flex;background:#e9eaec;color:#1c1c1c;font:14px Arial,sans-serif}
nav{width:290px;height:100vh;overflow:auto;position:sticky;top:0;padding:14px;background:#fff;border-right:1px solid #ccc;flex:none}
nav h3{font-size:13px;margin:16px 0 4px}nav a{display:block;padding:3px 6px;color:inherit;text-decoration:none;border-radius:4px;overflow-wrap:anywhere}
nav a.on,nav a:hover{background:#dbe8f7}nav a.f{padding-left:20px;font:12px Consolas,monospace}select{width:100%;padding:5px}
main{padding:18px 24px;min-width:0;flex:1}section{display:none}section.on{display:block}h1{font-size:19px;margin:0 0 4px}
.dim{color:#666}table{border-collapse:collapse;background:#fff;margin:12px 0;max-width:1000px}
td,th{border-bottom:1px solid #ccc;padding:5px 9px;text-align:left;vertical-align:top}td a{color:#1a4f8b}
.open a,.open button{display:inline-block;margin:0 2px;padding:3px 9px;border:1px solid #9db4cc;border-radius:4px;background:#fff;color:#1a4f8b;font:13px Arial,sans-serif;text-decoration:none;cursor:pointer}.open a:hover,.open button:hover{background:#dbe8f7}
.s0{color:#2e7d4f}.s1{color:#b36200}.s2{color:#c0392b}.wrap{overflow:auto}
svg.sheet{display:block;background:#fff;margin:14px 0;box-shadow:0 1px 5px #0004;flex:none}
svg text{font:12px Consolas,monospace;fill:#111;white-space:pre}svg .b{font-weight:bold}svg .dim{fill:#666}svg .lab{fill:#555}
svg .ttl{font:bold 13px Arial,sans-serif}.ln{fill:none;stroke:#333;stroke-width:1.2}.back{stroke:#d9720b;stroke-width:1.8}
.sh{stroke:#333;stroke-width:1.2;fill:#fff}.k-start .sh,.k-end .sh{fill:#dfe1e4}.k-if .sh{fill:#fff0a8}.k-loop .sh{fill:#ffd2a6}
.k-call .sh,.k-again .sh{fill:#cfe2f8}.k-again .sh{fill:#e9f1fb}.k-file .sh{fill:#cdeccd}.k-error .sh{fill:#f8c4c0}.k-jump .sh{fill:#fbe6d2}
.k-class .sh{fill:#e3d4f3}.k-ref .sh{fill:#111}.k-ref text{fill:#fff}.k-users .sh{fill:#eee}.k-other .sh{fill:#fff}
.k-script .sh{fill:#eef3f8}.k-last .sh{fill:#cfe2f8;stroke-width:2.4}.sh.gap{stroke-dasharray:6 4;stroke:#b36200;stroke-width:2}
[data-go],[data-src] [data-l]:not([data-l=""]){cursor:pointer}[data-go]:hover .sh{stroke:#1a4f8b;stroke-width:2.4}.fn{fill:#1a4f8b;text-decoration:underline dotted;cursor:pointer}
.k-ref .fn{fill:#fff}#tip{position:fixed;display:none;max-width:560px;background:#1f2933;color:#fff;padding:8px 11px;border-radius:5px;font-size:13px;line-height:1.4;pointer-events:none;z-index:9;box-shadow:0 2px 8px #0006}
#tip i{display:block;color:#b8c4d0;font-style:normal;font-size:11.5px;margin-top:3px}.legend{display:flex;flex-wrap:wrap;gap:4px}.up{stroke:#c0392b;stroke-width:1.8}
svg.fit{width:100%;height:auto}.band{fill:#f4f5f7}.tool{fill:#fbf6ea}.dot{fill:#333}
svg .row{font:bold 13px Arial,sans-serif}svg .topic{font:bold 15px Arial,sans-serif}.lbl{cursor:help}svg .name{font:12.5px Arial,sans-serif}
.hit{fill:none;stroke:transparent;stroke-width:13;pointer-events:stroke}.flow.lit path:not(.hit){stroke-width:3.2}.hot .flow:not(.lit) path:not(.hit),.hot circle{opacity:.25}
svg .saved{font:10px Arial,sans-serif}#tip h5{margin:5px 0 1px;font-size:12px;color:#9fd0a4}#tip p{margin:0 0 2px;font-size:12px;color:#c9d2db;overflow-wrap:anywhere}#tip p b{color:#fff;margin-right:7px}#tip p.in{margin-left:14px}#tip p.in b{color:#9fd0a4;font-weight:normal}
@page{size:A4 portrait;margin:0}@page land{size:A4 landscape;margin:0}svg.land{page:land}@media print{nav,.noprint,h1:has(+.noprint){display:none!important}body{background:#fff}main{padding:0}svg.sheet{margin:0;box-shadow:none;break-after:page}svg.fit{min-width:0!important;max-height:100vh}}
"""
JS = """
const $=(q,e=document)=>[...e.querySelectorAll(q)];
function show(){const id=decodeURIComponent(location.hash.slice(1))||$('section')[0].id;
const s=document.getElementById(id)||$('section')[0];$('section').forEach(e=>e.classList.toggle('on',e===s));
$('nav a').forEach(e=>e.classList.toggle('on',decodeURIComponent(e.hash)==='#'+id));
$('select').forEach(e=>e.value=$('option',e).some(o=>o.value===id)?id:'');scrollTo(0,0)}
addEventListener('hashchange',show);$('select').forEach(e=>e.onchange=()=>location.hash=e.value);show();
const box=document.getElementById('tip');let last=null;
function light(e){const now=e?e.dataset.r:null;if(now===last)return;last=now;$('.lit').forEach(x=>x.classList.remove('lit'));$('.hot').forEach(x=>x.classList.remove('hot'));
if(!e||!now)return;const ids=now.split(' '),svg=e.closest('svg');svg.classList.add('hot');
$('.flow',svg).forEach(x=>x.classList.toggle('lit',x.dataset.r.split(' ').some(i=>ids.includes(i))))}
document.addEventListener('mousemove',e=>{const at=q=>e.target.closest&&e.target.closest(q),k=at('[data-k]'),t=k&&TIPS[k.dataset.k],r=at('[data-r]'),l=(at('[data-l]')||{dataset:{}}).dataset.l,id=(t?k.dataset.k:'')+'|'+l;
light(r);if(!t&&!l){box.style.display='none';return}
if(box.dataset.k!==id){box.dataset.k=id;box.innerHTML='<b></b><div></div><i></i><i></i><div></div>';
if(l)box.children[3].textContent=(l.includes(' ')?'lines ':'line ')+l.split(' ').join(', ')+' in the code'+(!at('[data-src]')?'':t&&t[3]||at('[data-go]')?', Ctrl+click to open':', click to open');
if(t){box.children[0].textContent=t[0];box.children[1].textContent=t[1];
box.children[2].textContent=t[2]==='library'?'from the library itself'+(t[3]?', click for the online documentation':''):(t[2]&&'['+t[2]+']')+(t[3]?' click to open':'');
for(const [head,rows] of t[4]||[]){const add=(to,tag,x)=>{const n=document.createElement(tag);n.textContent=x;to.append(n);return n},part=box.children[4];
add(part,'h5',head);rows.forEach(([name,text,items])=>{const p=add(part,'p','');if(name)add(p,'b',name);p.append(text);
(items||[]).forEach(([n,x])=>{const q=add(part,'p','');q.className='in';add(q,'b',n);q.append(x)})})}}}
box.style.display='block';box.style.left=Math.min(e.clientX+14,innerWidth-box.offsetWidth-8)+'px';
box.style.top=Math.max(4,e.clientY+18+box.offsetHeight>innerHeight?e.clientY-box.offsetHeight-10:e.clientY+18)+'px'});
function copied(b,ok){b.textContent=ok?'copied':'not copied';setTimeout(()=>b.textContent='copy path',1500)}
function byHand(t){const a=document.createElement('textarea');a.value=t;document.body.append(a);a.select();const ok=document.execCommand('copy');a.remove();return ok}
$('[data-copy]').forEach(b=>b.onclick=()=>{const t=b.dataset.copy;if(navigator.clipboard)navigator.clipboard.writeText(t).then(()=>copied(b,true),()=>copied(b,byHand(t)));else copied(b,byHand(t))});
document.addEventListener('click',e=>{const f=e.target.closest('.fn'),g=e.target.closest('[data-go]'),t=f&&TIPS[f.dataset.k];
const go=t&&t[3]||g&&g.dataset.go,c=e.target.closest('[data-l]'),s=e.target.closest('[data-src]');
if(c&&s&&c.dataset.l&&(!go||e.ctrlKey||e.metaKey)){const u=s.dataset.src.replace('{line}',c.dataset.l.split(' ')[0]);
if(u.startsWith('http'))window.open(u,'_blank','noopener');else location.href=u;return}if(!go)return;box.style.display='none';
if(go.startsWith('http'))window.open(go,'_blank','noopener');else if(/^\\w+:\\/\\//.test(go))location.href=go;else if(go.startsWith('#'))location.hash=go;
else e.target.closest('section').querySelector(`svg.sheet[data-n="${go.slice(6)}"]`).scrollIntoView({behavior:'smooth'})});
"""


def badge(state):
    """Show where a one-liner comes from."""
    return f'<b class="s{0 if state == "written" else 2 if state == "missing" else 1}">[{state}]</b>'


def warn(p, rel, q) -> str:
    """Say on the page when a part of a function could not be read."""
    rows = [f"line {n}: {t.partition(': ')[2]}" for f, n, t in p.problems if f == rel and t.startswith(q + ": ")]
    return f'<p class="s2">Not everything here could be read, the drawing is incomplete. {esc(" / ".join(rows))}</p>' if rows else ""


def checked(p, rel, q) -> str:
    """Say how the steps of a function were checked. Without a check the reader has to compare them by eye."""
    state, why = p.verdict.get((rel, q), ("look", "made without --check"))
    if state == "same":
        return f'<p class="s0">Drawing checked: the same as in {esc(why)}.</p>'
    if state == "wrong":
        return f'<p class="s2">This drawing differs from the code: {esc(why)}.</p>'
    return f'<p class="s1">Not verified, visual inspection required: compare this drawing with the code ({esc(why)}).</p>'


def line_link(p, rel, line) -> str:
    """Write a line number, as a link when the setting editor is there."""
    return f'<a href="{esc(p.source_link(rel, line))}">{line}</a>' if p.editor else str(line)


def open_links(p, rel, line=1) -> str:
    """Write the ways to open a script: every editor of the settings, the browser, and a button that copies its path."""
    path = p.root / rel
    ways = [f'<a href="{esc(p.source_link(rel, line, to))}">{esc(name)}</a>' for name, to in p.editors.items()]
    ways += [f'<a href="{esc(path.as_uri())}" target="_blank" rel="noopener">browser</a>', f'<button data-copy="{esc(str(path))}">copy path</button>']
    return f'<p class="noprint open">Open the script: {" ".join(ways)}</p>'


def legend() -> str:
    """Draw one example of every shape."""
    out = ""
    for kind, text in KINDS:
        b = shape(Box(kind, [text]), 60)
        w = b.l + b.r + 4
        out += f'<svg width="{w:.0f}" height="50">{at(b.l + 2, 25 - b.h / 2, b.svg)}</svg>'
    return f'<div class="legend noprint">{out}</div>'


def build(p: Project, only=()) -> str:
    """Make the page."""
    if not p.libs:
        p.load_libs()
    review = {r: v for r, v in p.review.items() if not only or v["id"] in only}
    p.review = review
    ends, tools = p.ends()
    nav, out = [], []

    def section(key, head, sheets, src=""):
        """Add one view to the page. src: link to the code of its boxes, with {line} left open."""
        src = f' data-src="{esc(src)}"' if src else ""
        out.append(f'<section id="{esc(key)}"{src}>{head}<div class="wrap">{"".join(sheets)}</div></section>')

    d, hover = p.dataflow, {}
    how = "Dot: the line splits. Hover a line to see what it carries, click a box to open it."
    if d:
        ends, tools = d.ends(), [s for s in [*ends, *tools] if s not in d.row]
        hover = d.tips()
    boxes = {} if d else pairs(p, set().union(*(chain(p, s) for s in p.scripts)))
    folders = sorted({folder(k) for k in boxes}) if start_view(p, boxes) == "folders" else []
    views = [("full", "Full view", d or Imports(p, by_folder(boxes) if folders else boxes, "full:", folders))]
    if folders:
        views.append(("all", "All files", Imports(p, boxes, "all:")))
        views += [(f"dir:{x}", x + "/", Imports(p, inside(p, boxes, x), f"dir:{x}:", folders)) for x in folders]
    for i, s in enumerate([*ends, *tools]):
        views.append((f"end:{s}", p.names[s], d.part(s, f"{i}:", lambda f: chain(p, f)) if d and s in d.row else Imports(p, pairs(p, chain(p, s)), f"{i}:")))
    for key, title, view in views:
        note = f"An arrow goes from a script to the one that reads its results. Small green box: files saved in between, hover it to see what they are. {how}" if not isinstance(view, Imports) else \
               f"An arrow goes from a script to the one that imports it. {how} White box: no page to open. Links through saved files are not drawn."
        note = note.replace("from a script to the one that imports it", "from a folder or file to the one that uses it") if folders else note
        section(key, f'<h1>{esc(title)}</h1><p class="dim noprint">{note}</p>', [dataflow_sheet(view)])
        hover |= view.hover
    opt = lambda group: "".join(f'<option value="end:{esc(s)}">{esc(p.names[s])}</option>' for s in group)
    nav.append('<h3>Pipeline</h3><a href="#full">Full view</a>' + '<a href="#all">All files</a>' * bool(folders) + '<select><option value="">End script ...</option>'
               f'<optgroup label="Analysis">{opt(ends)}</optgroup><optgroup label="Tools and old scripts">{opt(tools)}</optgroup></select>')
    group = None
    for rel, r in review.items():
        if r["group"] != group:
            group = r["group"]
            nav.append(f"<h3>{esc(group)}</h3>")
        name = f"{r['id']} {rel.split('/')[-1]}"
        nav.append(f'<a href="{p.link(rel)}">{esc(name)}</a>')
        text, state = p.line(rel)
        trs = []
        for q, n in p.functions(rel).items():
            t, s = p.line(rel, q)
            is_class, args = n.is_class, n.args
            cell = f"<code>{'class ' * is_class}<b>{esc(q)}</b>{esc(args)}</code>"
            trs.append(f'<tr><td>{cell if is_class else f"<a href={chr(34)}{esc(p.link(rel, q))}{chr(34)}>{cell}</a>"}</td><td>{line_link(p, rel, n.line)}</td><td>{esc(t)} {badge(s)}</td></tr>')
            if not is_class:
                nav.append(f'<a class="f" href="{esc(p.link(rel, q))}">{esc(q)}</a>')
                section(p.link(rel, q)[1:], f'<h1>{esc(q)}</h1><p class="noprint"><a href="{p.link(rel)}">{esc(name)}</a>, line {line_link(p, rel, n.line)}. <span class="dim">Hover a box for its lines in the code, an underlined name for its purpose. Click to open it.</span></p>{open_links(p, rel, n.line)}{warn(p, rel, q)}{checked(p, rel, q)}{legend()}',
                        function_sheets(p.flow(rel, q), f"{name}   {q}()"), p.source_link(rel))
        head = f'<h1>{esc(name)}</h1><div class="dim">{esc(str(p.root / rel))}</div>{open_links(p, rel)}<p>{esc(text)} {badge(state)}</p>' \
               f'<table><tr><th>Function</th><th>Line</th><th>Purpose</th></tr>{"".join(trs)}</table>' \
               '<p class="dim noprint">The caller is above, what it calls is below. Blue: this script. White: another script. Grey: who uses it. ' \
               'Dashed border: one-liner not written in the code. Hover a box for its purpose, click it for its steps.</p>'
        section(p.link(rel)[1:], head, script_sheets(p.roots(rel), name) if p.functions(rel) else [])
    keys = sorted(p.used | set().union(*(chain(p, s) for s in p.scripts)))
    tips = json.dumps({k: p.tip(k) for k in keys} | hover, ensure_ascii=False).replace("</", "<\\/")
    mark = '<svg width="0" height="0" style="position:absolute"><defs><marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" ' \
           'markerHeight="8" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 0L8 4L0 8z" fill="#333"/></marker></defs></svg>'
    return f'<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Code review</title><style>{CSS}</style>{mark}' \
           f'<nav>{"".join(nav)}</nav><main>{"".join(out)}</main><div id="tip"></div><script>const TIPS={tips};{JS}</script></html>'

