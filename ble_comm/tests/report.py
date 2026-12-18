import csv,html,json,collections
from pathlib import Path
root=Path(__file__).resolve().parent
def read(file):
 with (root/file).open() as f:return list(csv.DictReader(f))
rows=read('summary.csv')
frames=read('frames.csv')
groups=collections.defaultdict(list)
for f in frames:groups[f['scene']].append(f)
assert len(rows)==len(groups) and all(len(groups[r['scene']])==int(r['frames']) for r in rows)
fails=sum(r['pass']!='True' for r in rows)
comments=sum(bool(r['finding']) and r['pass']=='True' for r in rows)
head=f'{len(rows)-fails}/{len(rows)} control checks passed · {comments} additional observations · {len(frames)} samples'
print(head)
doc="""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Sarathi | Webots</title><style>
body{font:16px/1.5 system-ui;color:#122c3c;background:#eef3f4;margin:4% auto;padding:0 3%;max-width:1100px}
section,details{padding:1em;background:white;border-radius:10px;margin:.5em 0}
summary{cursor:pointer;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
b{min-width:160px}i{font-style:normal;color:#07664d;font-weight:bold}.FAIL{color:#aa2020}.REVIEW{color:#944609}
small{color:#455968}table{border-collapse:collapse;font-size:.85em;width:100%}td,th{text-align:right;white-space:nowrap;padding:5px;border-bottom:1px solid #eee}
div{overflow:auto}button{padding:.6em .9em;border:none;background:#163a50;color:white;cursor:pointer;border-radius:6px}
</style><small>SARATHI / SOFTWARE VERIFICATION</small><h1>Webots results</h1>
<section><strong>"""+head+"""</strong>
<p>Each row shows signed motor duty over time. Negative is left. Open a scenario to inspect the samples. Distance refers to axle position at the first warning of any kind. The 600 mm threshold is a prototype target.</p>
<p>Review means a command check passed with a classification caveat. Simulated rays and packet exchanges cannot establish physical safety or radio latency.</p>
<button onclick="document.querySelectorAll('details').forEach(d=>d.hidden=false)">All scenarios</button>
<button onclick="document.querySelectorAll('details').forEach(d=>d.hidden=d.className==='PASS')">Failures and observations</button></section>"""
for r in sorted(rows,key=lambda r:(r['pass']=='True',not r['finding'])):
 scene=r['scene'];g=groups[scene]
 label='FAIL' if r['pass']!='True' else 'REVIEW' if r['finding'] else 'PASS'
 points=' '.join(f"{190*i/(len(g)-1):.1f},{22-int(f['pwm'])*.30:.1f}" for i,f in enumerate(g))
 dist=r['first_warning_mm']
 doc+=f'''<details class="{label}"><summary><i class="{label}">{label}</i><b>{scene}</b>
 <svg width="190" height="44"><path d="M0 22h190" stroke="#bcc"/><polyline fill="none" stroke="#097e93" stroke-width="2" points="{points}"/></svg>
 {dist+' mm' if dist else ''} {html.escape(r['finding'])}</summary><div><table>'''
 keys='frame axle_mm floor sonar left right alert request pwm reason ack'.split()
 doc+='<tr>'+''.join('<th>'+k+'</th>' for k in keys)+'</tr>'
 for f in g:doc+='<tr>'+''.join('<td>'+html.escape(f[k])+'</td>' for k in keys)+'</tr>'
 doc+='</table></div></details>'
(root/'report.html').write_text(doc,encoding='utf8')
