"""The demo: real example files, one self-contained page."""
import json
import sys
from difflib import SequenceMatcher
from pathlib import Path

from .api import load
from .plan import read

TARGET = 32


def rows(before, after):
    """Side by side lines: [left number, left, right number, right, changed]."""
    a, b = before.splitlines(), after.splitlines()
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal" and i2 - i1 > 8:
            for k in (0, 1, 2):
                yield [i1 + k + 1, a[i1 + k], j1 + k + 1, b[j1 + k], 0]
            yield [None, f"{i2 - i1 - 6} lines unchanged", None, "", 2]
            for k in (3, 2, 1):
                yield [i2 - k + 1, a[i2 - k], j2 - k + 1, b[j2 - k], 0]
            continue
        for k in range(max(i2 - i1, j2 - j1)):
            left, right = i1 + k < i2, j1 + k < j2
            yield [i1 + k + 1 if left else None, a[i1 + k] if left else None,
                   j1 + k + 1 if right else None, b[j1 + k] if right else None, int(tag != "equal")]


def collect(folder):
    api, out = load(), []
    for path in sorted(folder.rglob("*.yaml")):
        text = path.read_text()
        items, fixed = read(api, text, TARGET)
        for item in items:
            if item.state in ("custom", "unreadable"):
                continue
            entry = {"file": str(path.relative_to(folder)), "kind": item.kind, "name": item.name, "old": item.old, "new": item.new,
                     "gone": item.gone, "since": api.kinds[f"{item.old} {item.kind}"][0], "state": item.state, "link": item.link,
                     "changes": [[c.action, c.path, c.text, c.sure] for c in item.changes] +
                                [["ask", p.path, p.text, False] for p in item.leftover]}
            if item.new:
                entry["rows"] = list(rows(text, fixed))
            out.append(entry)
    return out, api


def demo(out):
    folder = Path(__file__).resolve().parents[2] / "examples"
    if not folder.is_dir():
        print("kubemove demo needs the examples folder of the source checkout", file=sys.stderr)
        return 2
    entries, api = collect(folder)
    refused = [e for e in entries if e["state"] in ("fixed", "ask", "stuck")]
    print(f"{len(entries)} real settings from four projects, moved to Kubernetes 1.{TARGET}\n")
    for e in refused:
        mark = "needs you" if e["state"] == "ask" else "rewritten"
        fields = sum(1 for c in e["changes"] if c[0] not in ("set", "quiet"))
        print(f"  {mark:<10} {e['kind']:<32} gone in 1.{e['gone']}  fields to change: {fields}")
    print(f"\n{len(refused)} refused: {sum(e['state'] == 'fixed' for e in refused)} rewritten, {sum(e['state'] == 'ask' for e in refused)} need a decision")
    entries.sort(key=lambda e: (e["gone"] or 99, e["kind"]))
    data = json.dumps({"entries": entries, "first": api.first, "last": api.last, "target": TARGET}, separators=(",", ":")).replace("</", "<\\/")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(PAGE.replace("/*DATA*/", data))
    print(f"wrote {out}")
    return 0


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>kubemove: which settings break when you upgrade</title>
<style>
:root{--ink:#14213d;--soft:#5b6680;--paper:#f4f1ea;--card:#fffdf8;--line:#d9d3c5;--ok:#2f7f79;--okbg:#b9dcd5;--bad:#c4452d;--badbg:#f6d5cb;--gold:#8a6100;--goldbg:#fae6b1}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.5 Georgia,"Iowan Old Style",serif}
main{max-width:1080px;margin:0 auto;padding:36px 22px 60px}
h1{font-size:clamp(27px,4.4vw,40px);line-height:1.12;margin:0 0 10px;max-width:22em;letter-spacing:-.01em}
.lead{max-width:44em;color:var(--soft);margin:0 0 26px}
.dial{position:sticky;top:0;background:var(--paper);padding:12px 0 10px;border-bottom:2px solid var(--ink);z-index:2}
.dial label{display:flex;gap:14px;align-items:center;flex-wrap:wrap}.dial b{font-size:22px}
input[type=range]{flex:1;min-width:180px;accent-color:var(--bad);height:28px}
#sum{margin:4px 0 0;min-height:1.5em}
button.row{display:grid;grid-template-columns:230px 1fr;gap:14px;align-items:center;width:100%;border:0;border-bottom:1px solid var(--line);background:none;font:inherit;color:inherit;text-align:left;padding:7px 6px;cursor:pointer}
button.row:hover{background:#ece7da}button.row[aria-pressed=true]{background:var(--ink);color:#fff}
button.row:focus-visible{outline:3px solid var(--gold);outline-offset:-3px}
.kind{font-size:15px;line-height:1.25;overflow-wrap:anywhere}.kind small{display:block;font:12px/1.4 ui-monospace,Menlo,Consolas,monospace;opacity:.75}
.track{position:relative;height:20px;background:var(--badbg);border-radius:3px;overflow:hidden}
.life{position:absolute;inset:0 auto 0 0;background:var(--okbg)}
.now{position:absolute;top:0;bottom:0;width:3px;background:var(--ink)}
button[aria-pressed=true] .now{background:var(--gold)}
.end{position:absolute;top:1px;font:12px/18px ui-monospace,Menlo,Consolas,monospace;color:#7a2415;padding-left:6px}
.key{font-size:14px;color:var(--soft);margin:10px 0 0}.key i{display:inline-block;width:14px;height:12px;border-radius:2px;margin:0 5px 0 12px;vertical-align:-1px}
summary{cursor:pointer;padding:9px 6px;color:var(--soft)}
#detail{background:var(--card);border:1px solid var(--line);border-top:4px solid var(--ink);padding:20px;margin-top:28px}
h2{margin:0 0 4px;font-size:24px}.sub{color:var(--soft);margin:0 0 14px}
ul{list-style:none;margin:0 0 18px;padding:0}li{padding:7px 0;border-top:1px solid var(--line);display:grid;grid-template-columns:118px 1fr;gap:12px}
.tag{font:600 12px/1.3 ui-monospace,Menlo,Consolas,monospace;padding:3px 7px;border-radius:3px;background:var(--okbg);color:#0e4540;justify-self:start;align-self:start}
.tag.ask{background:var(--badbg);color:#7a2415}.tag.quiet{background:var(--goldbg);color:#5e4200}
code{font:13px/1.45 ui-monospace,Menlo,Consolas,monospace;overflow-wrap:anywhere}
.diff{border:1px solid var(--line);font:12.5px/1.55 ui-monospace,Menlo,Consolas,monospace;overflow-x:auto}
.pair{display:grid;grid-template-columns:1fr 1fr;min-width:0}.pair>div{padding:0 8px 0 0;white-space:pre-wrap;overflow-wrap:anywhere;display:flex}
.pair>div+div{border-left:1px solid var(--line)}.pair i{flex:0 0 36px;text-align:right;padding-right:9px;color:#8b8676;font-style:normal;user-select:none}
.was{background:#fbe5de}.is{background:#ddefeb}.skip{color:var(--soft);background:#f1ecdf;padding:2px 0 2px 36px;font-style:italic}
.heads{font-weight:700;border-bottom:1px solid var(--line);background:#f1ecdf}.heads>div{padding:4px 8px 4px 36px}
a{color:#1d4f91}footer{color:var(--soft);font-size:14px;margin-top:26px;max-width:46em}
@media(max-width:640px){main{padding:24px 14px 40px}button.row{grid-template-columns:1fr;gap:3px}li{grid-template-columns:1fr;gap:3px}
.pair,.heads{grid-template-columns:1fr}.pair>div+div{border-left:0}.pair .none{display:none}.pair.same>div+div{display:none}.heads>div+div{border-top:1px solid var(--line)}#detail{padding:14px}.pair i{flex-basis:28px}}
</style></head><body><main>
<h1>Drag the upgrade and see which settings stop working</h1>
<p class="lead">These are real settings files from four open projects, written around 2020. Each bar shows the Kubernetes releases that accept the file as it is. Pick a file to see the exact fields to change.</p>
<div class="dial"><label><b id="ver"></b><input id="r" type="range" aria-label="Kubernetes release to upgrade to"></label><p id="sum" aria-live="polite"></p></div>
<p class="key"><i style="background:var(--okbg);margin-left:0"></i>accepted<i style="background:var(--badbg)"></i>refused<i style="background:var(--ink);width:3px"></i>the release you picked</p>
<div id="rows"></div>
<details><summary id="more"></summary><div id="rest"></div></details>
<section id="detail" aria-live="polite"></section>
<footer>The example files are from kube-state-metrics, argo-workflows, knative/serving and metrics-server, under the Apache License 2.0. Release facts come from Kubernetes' own API files and deprecation guide. No model is used. The rewrite shown is for 1.32.</footer>
</main><script>
const D=/*DATA*/;
const $=id=>document.getElementById(id),el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
const lo=D.first+1,hi=D.last,pct=v=>100*(v-lo)/(hi-lo+1);let pick=D.entries.findIndex(e=>e.kind==='Ingress');
const r=$('r');r.min=lo;r.max=hi;r.value=D.target;
const btn=D.entries.map((e,i)=>{const b=el('button','row');b.type='button';const k=el('span','kind',e.kind);k.append(el('small','',e.old));if(e.kind.startsWith('Custom'))k.append(el('small','',e.name));
const t=el('span','track'),l=el('span','life');l.style.width=e.gone?pct(e.gone)+'%':'100%';t.append(l);
if(e.gone){const m=el('span','end','gone in 1.'+e.gone);if(e.gone>31){m.style.right='calc('+(100-pct(e.gone))+'% + 6px)'}else m.style.left=pct(e.gone)+'%';t.append(m)}
const n=el('span','now');t.append(n);b.append(k,t);b.onclick=()=>{pick=i;draw();if(innerWidth<900)$('detail').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'})};if(e.gone)$('rows').append(b);else $('rest').append(b);return b});
const WORD={rename:'rename',move:'move',remove:'remove',add:'add',set:'version line',ask:'you decide',quiet:'acts differently'};
function draw(){const v=+r.value;$('ver').textContent='Upgrade to 1.'+v;const bad=D.entries.filter(e=>e.gone&&e.gone<=v).length;
$('sum').textContent=bad?bad+' of '+D.entries.length+' settings would be refused':'All '+D.entries.length+' settings are accepted';
btn.forEach((b,i)=>{b.querySelector('.now').style.left='calc('+pct(v+.5)+'% - 1px)';b.setAttribute('aria-pressed',i===pick)});
const e=D.entries[pick],d=$('detail');d.replaceChildren(el('h2','',e.kind+' '+e.name));
if(!e.gone||e.gone>v){d.append(el('p','sub',e.file+(e.gone?': accepted by 1.'+v+'. It stops working in 1.'+e.gone+'.':': accepted by every release up to 1.'+hi+'. Nothing to change.')));return}
d.append(el('p','sub',e.file+': '+e.old+' went away in 1.'+e.gone+'.'));
const u=el('ul');e.changes.forEach(c=>{const li=el('li'),s=el('span','tag'+(c[0]==='quiet'?' quiet':c[3]?'':' ask'),c[3]?WORD[c[0]]:'you decide'),t=el('span');t.append(el('code','',c[1]),' '+c[2]);li.append(s,t);u.append(li)});d.append(u);
if(e.rows){const f=el('div','diff'),h=el('div','pair heads');h.append(el('div','','Before'),el('div','','After'));f.append(h);
e.rows.forEach(w=>{if(w[4]===2){f.append(el('div','skip',w[1]));return}const p=el('div','pair'+(w[4]?'':' same'));
[[w[0],w[1],'was'],[w[2],w[3],'is']].forEach(([n,x,c])=>{const q=el('div',x==null?'none':w[4]?c:'');q.append(el('i','',n||''),el('span','',x==null?'':x));p.append(q)});f.append(p)});d.append(f)}
if(e.link){const p=el('p'),a=el('a','','The official note on this change');a.href=e.link;p.append(a);d.append(p)}}
$('more').textContent=D.entries.filter(e=>!e.gone).length+' more settings are accepted by every release shown';r.oninput=draw;draw();
</script></body></html>
"""
