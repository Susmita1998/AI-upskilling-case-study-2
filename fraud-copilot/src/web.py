"""Minimal local web UI over the same code as the CLI.  python3 -m src.web [--port 8765]

Binds to 127.0.0.1 only. Synthetic data only. The page can only create DRAFTS; sign-off is a separate human action.
"""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from .agent.orchestrator import investigate
from .common import load_json, load_settings, path
from .llm import openrouter as OR
from .llm.model import model_ids
from .hitl.draft import record_path
from .hitl.signoff import finalize
from .systems import SyntheticSystems
from .versioning import manager as vm

PAGE = r"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Fraud Operations Console</title>
<style>
:root{--bg:#eef1f5;--panel:#fff;--ink:#0f172a;--mut:#64748b;--line:#e2e8f0;--nav:#0b1f3a;--acc:#2563eb;
--ok:#047857;--okb:#ecfdf5;--bad:#b91c1c;--badb:#fef2f2;--warn:#b45309;--warnb:#fffbeb}
*{box-sizing:border-box}html,body{height:100%}body{margin:0;font:13px/1.45 Inter,system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--ink);display:flex;flex-direction:column}
.num{font-variant-numeric:tabular-nums}.mono{font-family:ui-monospace,Menlo,Consolas,monospace}
header{background:var(--nav);color:#e2e8f0;display:flex;align-items:center;gap:14px;padding:0 18px;height:50px;flex:none}
header .brand{display:flex;align-items:center;gap:10px;font-weight:700;color:#fff;font-size:15px}
.logo{width:26px;height:26px;border-radius:6px;background:linear-gradient(135deg,#3b82f6,#06b6d4);display:grid;place-items:center;font-size:13px}
header .sp{flex:1}header .env{font-size:11px;padding:2px 8px;border:1px solid #f59e0b88;color:#fbbf24;border-radius:4px;letter-spacing:.5px}
header .usr{display:flex;align-items:center;gap:8px}header .av{width:28px;height:28px;border-radius:50%;background:#334155;display:grid;place-items:center;font-size:11px;font-weight:700}
header select,header button{background:#ffffff14;color:#fff;border:1px solid #ffffff30;border-radius:6px;padding:5px 10px;font:inherit;cursor:pointer}
header select option{color:#000}
.stats{background:#fff;border-bottom:1px solid var(--line);display:flex;gap:28px;padding:8px 18px;flex:none;align-items:center}
.stats div span{display:block;font-size:10px;text-transform:uppercase;letter-spacing:.6px;color:var(--mut)}.stats div b{font-size:17px}
.stats .sp{flex:1}.stats small{color:var(--mut)}
.layout{flex:1;display:grid;grid-template-columns:380px 1fr;min-height:0}
.side{background:var(--panel);border-right:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
.tools{padding:10px 12px;border-bottom:1px solid var(--line);display:flex;gap:8px;flex-wrap:wrap}
.tools input{flex:1;min-width:120px}
input,select,textarea{font:inherit;padding:6px 9px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;color:var(--ink)}
input:focus,select:focus{outline:2px solid #93c5fd;border-color:var(--acc)}
.seg{display:flex;border:1px solid #cbd5e1;border-radius:6px;overflow:hidden}.seg button{border:0;border-radius:0;border-right:1px solid #cbd5e1;padding:5px 9px;font-size:12px;background:#fff}
.seg button:last-child{border:0}.seg button.on{background:var(--nav);color:#fff}
#queue{overflow:auto;flex:1}
.q{display:grid;grid-template-columns:6px 1fr auto;gap:10px;padding:10px 12px 10px 0;border-bottom:1px solid var(--line);cursor:pointer;align-items:center}
.q:hover{background:#f8fafc}.q.sel{background:#eff6ff}.q .pr{align-self:stretch}
.q .t{font-weight:600}.q small{color:var(--mut);display:block}.q .r{text-align:right}
.pr.Critical{background:#dc2626}.pr.High{background:#f97316}.pr.Medium{background:#eab308}.pr.Low{background:#94a3b8}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:600;border:1px solid transparent;white-space:nowrap}
.p-ok{background:var(--okb);color:var(--ok);border-color:#a7f3d0}.p-bad{background:var(--badb);color:var(--bad);border-color:#fecaca}
.p-warn{background:var(--warnb);color:var(--warn);border-color:#fde68a}.p-gray{background:#f1f5f9;color:#334155;border-color:var(--line)}.p-blue{background:#eff6ff;color:#1d4ed8;border-color:#bfdbfe}
.main{overflow:auto;padding:16px 20px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:8px;margin-bottom:14px}
.card>h3{margin:0;padding:10px 14px;font-size:11px;text-transform:uppercase;letter-spacing:.6px;color:var(--mut);border-bottom:1px solid var(--line);display:flex;justify-content:space-between}
.bd{padding:12px 14px}
.head{display:flex;gap:16px;align-items:center;margin-bottom:12px}.head h1{font-size:19px;margin:0}.head .sp{flex:1}
.sla{font-size:12px;padding:4px 10px;border-radius:6px;background:#f1f5f9;border:1px solid var(--line)}
.facts{display:grid;grid-template-columns:repeat(4,1fr);gap:0}.facts div{padding:10px 14px;border-right:1px solid var(--line);border-bottom:1px solid var(--line)}
.facts div:nth-child(4n){border-right:0}.facts span{display:block;font-size:10px;text-transform:uppercase;letter-spacing:.5px;color:var(--mut)}.facts b{font-size:14px}
.tabs{display:flex;gap:2px;border-bottom:1px solid #cbd5e1;margin-bottom:14px}
.tabs button{border:0;background:none;padding:9px 16px;font:inherit;font-weight:600;color:var(--mut);border-bottom:2px solid transparent;cursor:pointer;margin-bottom:-1px}
.tabs button.on{color:var(--acc);border-color:var(--acc)}
button.b{font:inherit;font-weight:600;border:1px solid #cbd5e1;background:#fff;border-radius:6px;padding:7px 14px;cursor:pointer}
button.pri{background:var(--acc);border-color:var(--acc);color:#fff}button.pri:hover{background:#1d4ed8}button:disabled{opacity:.5;cursor:wait}
button.danger{background:var(--bad);border-color:var(--bad);color:#fff}
table{width:100%;border-collapse:collapse}th{text-align:left;font-size:10px;text-transform:uppercase;letter-spacing:.5px;color:var(--mut);padding:7px 12px;background:#f8fafc;border-bottom:1px solid var(--line)}
td{padding:8px 12px;border-bottom:1px solid var(--line);vertical-align:top}tr.hl td{background:#fef2f2}tr.cur td{background:#fff7ed;font-weight:600}
td.r,th.r{text-align:right}
.rec{display:flex;align-items:center;gap:22px;padding:16px 18px;border-radius:8px;border:1px solid;margin-bottom:14px}
.rec .big{font-size:26px;font-weight:800}.rec small{text-transform:uppercase;letter-spacing:.6px;font-size:10px;opacity:.8}
.rec.decline{background:var(--badb);border-color:#fecaca;color:var(--bad)}.rec.approve{background:var(--okb);border-color:#a7f3d0;color:var(--ok)}.rec.escalate{background:var(--warnb);border-color:#fde68a;color:var(--warn)}
.bar{height:7px;border-radius:9px;background:#0001;width:170px;margin-top:6px;overflow:hidden}.bar i{display:block;height:100%;background:currentColor}
.chip{display:inline-block;font:11px ui-monospace,Menlo,monospace;background:#f1f5f9;border:1px solid var(--line);border-radius:4px;padding:0 6px;margin:1px 3px 1px 0}
.chip.pol{background:#eff6ff;border-color:#bfdbfe;color:#1e40af}.chip.case{background:#f5f3ff;border-color:#ddd6fe;color:#5b21b6}
.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}.kv{display:grid;grid-template-columns:150px 1fr;gap:6px 10px}.kv span{color:var(--mut)}
.risk{height:8px;border-radius:9px;background:#e2e8f0;overflow:hidden;width:140px;display:inline-block;vertical-align:middle}.risk i{display:block;height:100%}
.steps{list-style:none;margin:0;padding:0}.steps li{padding:6px 0;display:flex;gap:10px;align-items:center;color:var(--mut)}.steps li.done{color:var(--ink)}
.dot{width:10px;height:10px;border-radius:50%;background:#cbd5e1}.done .dot{background:#10b981}.fail .dot{background:#ef4444}.run .dot{background:#3b82f6;animation:p 1s infinite}
@keyframes p{50%{opacity:.3}}
.pc{border:1px solid var(--line);border-radius:6px;padding:9px 12px;margin-bottom:8px}.pc small{color:var(--mut)}
.tl{border-left:2px solid var(--line);margin-left:6px;padding-left:14px}.tl div{margin-bottom:10px;position:relative}.tl div:before{content:"";position:absolute;left:-20px;top:5px;width:10px;height:10px;border-radius:50%;background:var(--acc);border:2px solid #fff}
pre{background:#0b1220;color:#cbd5e1;padding:12px;border-radius:6px;overflow:auto;font-size:12px;margin:0}
.empty{padding:70px 20px;text-align:center;color:var(--mut)}
.toast{position:fixed;right:20px;bottom:20px;background:#0f172a;color:#fff;padding:10px 16px;border-radius:8px;display:none;max-width:420px;box-shadow:0 8px 24px #0004}
.foot{background:#fffbeb;border-top:1px solid #fde68a;color:var(--warn);padding:5px 18px;font-size:11px;flex:none}
@media(max-width:1000px){.layout{grid-template-columns:1fr}.facts{grid-template-columns:repeat(2,1fr)}.two{grid-template-columns:1fr}}
</style>
<header><div class=brand><div class=logo>◈</div>Fraud Operations Console</div><span class=env>SANDBOX · SYNTHETIC DATA</span><span class=sp></span>
<span>Config</span><span class="pill p-blue" id=active>-</span>
<select id=sw onchange="act('switch',this.value)"><option value="">Switch version…</option><option>v1</option><option>v2</option></select>
<button onclick="if(confirm('Roll back to the previous version?'))act('rollback')">Rollback</button>
<div class=usr><div class=av>AN</div><div><div style="color:#fff;font-weight:600;line-height:1.1" id=who>Analyst</div><small style="color:#94a3b8">Fraud Ops · Tier 2</small></div></div></header>
<div class=stats id=stats></div>
<div class=layout>
<aside class=side><div class=tools><input id=search placeholder="Search alert, merchant, rule…" oninput=renderQ()>
<div class=seg id=flt><button class=on data-f=all>All</button><button data-f=open>Open</button><button data-f=done>Done</button></div></div><div id=queue></div></aside>
<section class=main id=work><div class="card empty">Select an alert from the queue.<br><small>Alerts are sorted by priority. Press <b>J</b>/<b>K</b> to move, <b>Enter</b> to open.</small></div></section></div>
<div class=foot>Simulated models · The copilot only drafts recommendations. Every alert requires analyst sign-off. No action moves money.</div>
<div class=toast id=toast></div>
<script>
const $=i=>document.getElementById(i);let S={alerts:[],finalized:{},drafts:{}},cur=null,ctx=null,brief=null,tab='summary',filt='all',t0=null,tick=null;
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function j(u,o){const r=await fetch(u,o);return r.json()}
const money=(a,c)=>new Intl.NumberFormat('en-US',{style:'currency',currency:c||'USD'}).format(a);
const when=t=>t?new Date(t).toLocaleString('en-GB',{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit',second:'2-digit'}):'';
const prio=a=>a.score>=.85?'Critical':a.score>=.6?'High':a.score>=.35?'Medium':'Low';
function toast(m){const t=$('toast');t.textContent=m;t.style.display='block';clearTimeout(t._h);t._h=setTimeout(()=>t.style.display='none',4500)}
async function init(keep){S=await j('/api/state');$('active').textContent='Version '+S.active;$('who').textContent=localStorage.analyst||'analyst_demo';
 const n=S.alerts.length,d=Object.keys(S.finalized).length,dr=Object.keys(S.drafts).length;
 $('stats').innerHTML=`<div><span>Open alerts</span><b class=num>${n-d}</b></div><div><span>Critical / High</span><b class=num>${S.alerts.filter(a=>['Critical','High'].includes(prio(a))&&!S.finalized[a.id]).length}</b></div>
 <div><span>Drafts awaiting review</span><b class=num>${dr-Object.keys(S.drafts).filter(k=>S.finalized[k]).length}</b></div><div><span>Finalized today</span><b class=num>${d}</b></div><div class=sp></div><small>SLA target: brief in &lt; 60 s per alert</small>`;renderQ()}
function status(a){return S.finalized[a.id]?['Finalized: '+S.finalized[a.id],'p-ok']:S.drafts[a.id]?['Pending review','p-warn']:['New','p-gray']}
function renderQ(){const q=($('search')?.value||'').toLowerCase();const order={Critical:0,High:1,Medium:2,Low:3};
 const L=S.alerts.filter(a=>(filt=='all'||(filt=='done')==!!S.finalized[a.id])&&(a.id+a.merchant+a.rule).toLowerCase().includes(q)).sort((x,y)=>order[prio(x)]-order[prio(y)]||y.score-x.score);
 $('queue').innerHTML=L.map(a=>{const [s,c]=status(a);return`<div class="q ${a.id===cur?'sel':''}" data-id="${esc(a.id)}" onclick="pick('${esc(a.id)}')"><div class="pr ${prio(a)}"></div>
 <div><div class=t>${esc(a.id)} <span class="pill ${c}">${esc(s)}</span></div><small>${esc(a.merchant)} · ${esc(a.country)}</small><small>${esc(a.rule)} · ${a.score.toFixed(2)} · ${prio(a)}</small></div>
 <div class=r><div class=num style="font-weight:600">${money(a.amount,a.currency)}</div><small>${when(a.ts)}</small></div></div>`}).join('')||'<div class=empty>No alerts match.</div>'}
document.querySelectorAll('#flt button').forEach(b=>b.onclick=()=>{filt=b.dataset.f;document.querySelectorAll('#flt button').forEach(x=>x.classList.toggle('on',x==b));renderQ()});
document.addEventListener('keydown',e=>{if(['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName))return;const ids=[...document.querySelectorAll('.q')].map(x=>x.dataset.id);const i=ids.indexOf(cur);
 if(e.key=='j')pick(ids[Math.min(i+1,ids.length-1)]);if(e.key=='k')pick(ids[Math.max(i-1,0)])});
async function pick(id){if(!id)return;cur=id;brief=null;tab='summary';clearInterval(tick);renderQ();ctx=await j('/api/context?alert='+encodeURIComponent(id));
 if(ctx.draft){brief=ctx.draft}render()}
function render(){const a=ctx.alert,[s,c]=status(S.alerts.find(x=>x.id==cur));const fin=ctx.final;
 $('work').innerHTML=`<div class=head><h1>Alert ${esc(a.id)}</h1><span class="pill ${c}">${esc(s)}</span><span class="pill p-gray">${prio(a)} priority</span><span class=sp></span><span class="sla num" id=sla>SLA 00:00 / 01:00</span></div>
 <div class="card"><div class=facts>
 <div><span>Amount</span><b class=num>${money(a.amount,a.currency)}</b></div><div><span>Merchant</span><b>${esc(a.merchant)}</b></div>
 <div><span>Card</span><b class=mono>•••• ${esc(a.card.slice(-4))}</b></div><div><span>Country</span><b>${esc(a.country)}</b></div>
 <div><span>Triggered rule</span><b>${esc(a.rule)}</b></div><div><span>Rule score</span><b class=num>${a.score.toFixed(2)}</b></div>
 <div><span>Time</span><b>${when(a.ts)}</b></div><div><span>Memo (untrusted)</span><b>${esc(a.memo||'-')}</b></div></div></div>
 <div class=tabs>${[['summary','AI brief'],['txns','Transactions'],['entities','Device & merchant'],['audit','Audit trail']].map(([k,l])=>`<button class="${tab==k?'on':''}" onclick="setTab('${k}')">${l}</button>`).join('')}</div><div id=pane></div>`;pane()}
function setTab(t){tab=t;render()}
function pane(){const p=$('pane');if(tab=='summary')return summary(p);if(tab=='txns')return txns(p);if(tab=='entities')return entities(p);return audit(p)}
function summary(p){
 if(!brief){p.innerHTML=`<div class=card><h3>Investigation</h3><div class=bd><div class=row style="display:flex;gap:12px;align-items:end;flex-wrap:wrap">
 <label>Version<br><select id=version><option value="">Active</option><option>v1</option><option>v2</option></select></label>
 <label>Engine<br><select id=llm><option value=1 ${S.llm.available?'selected':'disabled'}>Real LLMs (OpenRouter)</option><option value=0 ${S.llm.available?'':'selected'}>Simulated scorers</option></select></label>
 <label>Model routing<br><select id=force><option value="">Auto-route (policy)</option><option value=small>Force small</option><option value=large>Force large</option></select></label>
 <button class="b pri" id=go onclick=run()>▶ Run investigation</button></div>
 <details style="margin-top:12px"><summary style="cursor:pointer;font-weight:600">Resilience testing (fault injection)</summary><div style="display:flex;gap:12px;margin-top:10px">
 <label>Model outage<br><select id=fm><option value="">None</option><option>large</option><option>small</option><option>all</option></select></label>
 <label>Tool failure<br><select id=ft><option value="">None</option><option>get_merchant_risk=hang</option><option>get_transactions=error</option><option>get_device_fingerprint=error</option><option>search_policy=error</option></select></label></div></details></div></div><div id=prog></div>`;return}
 const b=brief,rec=b.recommendation,pct=Math.round(b.confidence*100);
 const ev=b.claims.map(c=>`<tr><td>${esc(c.text)}</td><td>${c.evidence.map(e=>`<span class="chip ${e.startsWith('policy')?'pol':e.startsWith('case')?'case':''}">${esc(e)}</span>`).join('')}</td></tr>`).join('');
 const pol=(b.policy_cited||[]).map(x=>`<div class=pc><b>${esc(x.clause_id)} · ${esc(x.title)}</b> <small>match ${x.score}</small><div>${esc(x.text)}</div></div>`).join('')||'<small>No clause above the cutoff.</small>';
 const rc=(b.reason_codes||[]).map(r=>`<span class="pill p-warn" title="Escalation rule">${esc(r)}</span> `).join('');
 const fin=ctx.final;
 p.innerHTML=`<div class="rec ${esc(rec)}"><div><small>Draft recommendation</small><div class=big>${esc(rec.toUpperCase())}</div></div>
 <div><small>Confidence ${pct}%</small><div class=bar><i style="width:${pct}%"></i></div></div>${rc?`<div><small>Escalation rules</small><div>${rc}</div></div>`:''}
 <div style="margin-left:auto;text-align:right"><span class="pill p-gray">${esc(b.status)}</span><br><small>${esc(b.mode)} · ${esc(b.version)}${b.fallback_reason?' · fallback: '+esc(b.fallback_reason):''}</small></div></div>
 ${b.llm&&b.llm.summary?`<div class=card><h3>AI summary <span class="pill p-blue">LLM-written, figures checked against evidence</span></h3><div class=bd>${esc(b.llm.summary)}</div></div>`:''}
 ${b.llm&&b.llm.rationale?`<div class=card><h3>Model rationale <span class="pill p-gray">not evidence, see citations below</span></h3><div class=bd>${esc(b.llm.rationale)}</div></div>`:''}
 ${b.llm&&b.llm.rationale_dropped?`<div class=card><div class=bd><span class="pill p-warn">Rationale withheld</span> the model quoted figures that were not in its input.</div></div>`:''}
 ${b.steps_log?`<div class=card><h3>Agent run</h3><div class=bd><ul class=steps>${b.steps_log.map(t=>`<li class="${t.status=='OK'?'done':'fail'}"><span class=dot></span><span class=mono>${esc(t.tool)}</span><span style="margin-left:auto" class=num>${t.latency_ms} ms${t.attempts>1?' · '+t.attempts+' attempts':''} · ${esc(t.status)}</span></li>`).join('')}</ul></div></div>`:''}
 <div class=two><div class=card><h3>Run metrics</h3><div class=bd><div class=kv><span>Grounding</span><b>${Math.round(b.grounding_rate*100)}%</b>${b.llm?`<span>Engine</span><b>Real LLM: ${esc(b.llm.models.join(', '))}</b><span>Latency (measured)</span><b>${b.modeled_latency_s} s</b><span>LLM cost</span><b>USD ${b.llm.cost_usd.toFixed(4)} / ${b.llm.tokens} tokens</b>`:`<span>Engine</span><b>Simulated scorers</b><span>Modeled latency</span><b>${b.modeled_latency_s} s</b><span>Modeled cost</span><b>${b.modeled_cost_units} units</b>`}<span>Routing</span><b>${esc(b.route.reason)}</b><span>Models</span><b>${esc((b.route.models_used||[]).join(', '))}</b></div></div></div>
 <div class=card><h3>Policy clauses cited</h3><div class=bd>${pol}</div></div></div>
 <div class=card><h3>Evidence &amp; citations</h3><table><tr><th>Finding</th><th>Source</th></tr>${ev}</table></div>
 <div class=card><h3>Analyst sign-off (human decision)</h3><div class=bd>${fin?`<span class="pill p-ok">Finalized</span> <b>${esc(fin.decision.toUpperCase())}</b> by ${esc(fin.analyst_id)} at ${esc(when(fin.ts))} · ${fin.agrees_with_draft?'agrees with draft':'<b>overrode the draft</b>'}${fin.note?'<br><small>Note: '+esc(fin.note)+'</small>':''}`:
 `<div style="display:flex;gap:10px;flex-wrap:wrap;align-items:end"><label>Analyst ID<br><input id=an value="${esc(localStorage.analyst||'')}" placeholder="e.g. jsmith"></label>
 <label>Decision<br><select id=dec>${['approve','decline','escalate'].map(x=>`<option ${x==rec?'selected':''}>${x}</option>`).join('')}</select></label>
 <label style="flex:1">Rationale<br><input id=note style="width:100%" placeholder="Required if you disagree with the draft"></label>
 <button class="b pri" onclick=sign()>Finalize decision</button></div>`}</div></div>
 <details><summary style="cursor:pointer;font-weight:600;margin-bottom:8px">Raw brief</summary><pre>${esc(b.text)}</pre></details>
 <div style="margin-top:10px"><button class=b onclick="brief=null;render()">Re-run with different settings</button></div>`}
const STEPS=['get_alert','get_transactions','get_merchant_risk','get_device_fingerprint','search_policy','search_case_notes'];
async function run(){$('go').disabled=true;t0=Date.now();clearInterval(tick);tick=setInterval(()=>{const s=Math.floor((Date.now()-t0)/1000);$('sla')&&($('sla').textContent=`SLA 00:${String(s).padStart(2,'0')} / 01:00`)},500);
 $('prog').innerHTML=`<div class=card><h3>Agent run</h3><div class=bd><ul class=steps>${STEPS.map(s=>`<li class=run><span class=dot></span><span class=mono>${s}</span></li>`).join('')}</ul></div></div>`;
 const q=new URLSearchParams({alert:cur,version:$('version').value,force:$('force').value,fm:$('fm').value,ft:$('ft').value,llm:$('llm').value});
 const [b]=await Promise.all([j('/api/investigate?'+q),new Promise(r=>setTimeout(r,700))]);clearInterval(tick);
 if(b.error){$('go').disabled=false;$('prog').innerHTML=`<div class=card><div class=bd><span class="pill p-bad">Error</span> ${esc(b.error)}</div></div>`;return}
 brief=b;S.drafts[cur]=1;renderQ();const s=((Date.now()-t0)/1000).toFixed(1);render();$('sla').textContent=`Brief in ${s}s · SLA met`}
async function sign(){const an=$('an').value.trim(),dec=$('dec').value,note=$('note').value;
 if(!an)return toast('Analyst ID is required to finalize.');if(dec!==brief.recommendation&&!note.trim())return toast('Please add a rationale when overriding the draft.');
 localStorage.analyst=an;const r=await j('/api/signoff',{method:'POST',body:JSON.stringify({alert:cur,analyst:an,decision:dec,note})});
 if(r.error)return toast(r.error);toast(`Finalized ${cur}: ${r.decision}`);await init();ctx=await j('/api/context?alert='+cur);render()}
function txns(p){const a=ctx.alert,rows=ctx.transactions;const max=Math.max(a.amount,...rows.map(r=>r.amount));
 const hour=r=>(new Date(a.ts)-new Date(r.ts))/36e5;
 p.innerHTML=`<div class=card><h3><span>Card •••• ${esc(a.card.slice(-4))} · last 30 days (${rows.length} transactions)</span><span>home country ${esc(ctx.home_country)}</span></h3><table><tr><th>Time</th><th>Country</th><th class=r>Amount</th><th style="width:30%">vs. peak</th><th></th></tr>
 <tr class=cur><td>${when(a.ts)}</td><td>${esc(a.country)}</td><td class="r num">${money(a.amount,a.currency)}</td><td><div class=risk style="width:100%"><i style="width:${a.amount/max*100}%;background:#ea580c"></i></div></td><td><span class="pill p-bad">ALERTED</span></td></tr>
 ${rows.map(r=>`<tr class="${hour(r)<=1?'hl':''}"><td>${when(r.ts)}</td><td>${esc(r.country)}${r.country!=ctx.home_country?' <span class="pill p-warn">foreign</span>':''}</td><td class="r num">${money(r.amount,a.currency)}</td><td><div class=risk style="width:100%"><i style="width:${r.amount/max*100}%;background:#64748b"></i></div></td><td>${hour(r)<=1?'<span class="pill p-bad">≤1h before</span>':''}</td></tr>`).join('')}</table></div>
 <small style="color:var(--mut)">Data minimisation: names, addresses, e-mail and full card numbers are never loaded into the console or the agent.</small>`}
function entities(p){const d=ctx.device,m=ctx.merchant,col=v=>v>=60?'#dc2626':v>=35?'#f59e0b':'#10b981';
 p.innerHTML=`<div class=two><div class=card><h3>Device fingerprint</h3><div class=bd><div class=kv><span>First seen</span><b>${d.first_seen_days} day(s) ago ${d.first_seen_days<3?'<span class="pill p-bad">new</span>':''}</b>
 <span>Linked cards</span><b>${d.linked_cards} ${d.linked_cards>=4?'<span class="pill p-bad">high</span>':''}</b><span>Emulator</span><b>${d.emulator?'<span class="pill p-bad">Yes</span>':'No'}</b><span>VPN / proxy</span><b>${d.vpn?'<span class="pill p-warn">Yes</span>':'No'}</b></div></div></div>
 <div class=card><h3>Merchant risk</h3><div class=bd><div class=kv><span>Merchant</span><b>${esc(ctx.alert.merchant)}</b><span>Category</span><b>${esc(m.category)}</b>
 <span>Risk score</span><b><span class=risk><i style="width:${m.risk_score}%;background:${col(m.risk_score)}"></i></span> ${m.risk_score}/100</b><span>Chargeback rate</span><b class=num>${(m.chargeback_rate*100).toFixed(2)}%</b></div></div></div></div>`}
function audit(p){p.innerHTML=`<div class=card><h3>Tool-call log for this alert</h3>${ctx.calls.length?`<table><tr><th>Call</th><th>Version</th><th>Tool</th><th>Status</th><th class=r>Latency</th><th>Fields returned</th></tr>${ctx.calls.map(c=>`<tr><td class=mono>${esc(c.call_id)}</td><td>${esc(c.version)}</td><td class=mono>${esc(c.tool)}</td><td><span class="pill ${c.status=='OK'?'p-ok':'p-bad'}">${esc(c.status)}</span></td><td class="r num">${c.latency_ms} ms</td><td><small>${esc((c.returned_fields||[]).join(', '))}</small></td></tr>`).join('')}</table>`:'<div class=bd>No tool calls recorded yet. Run an investigation.</div>'}</div>
 <div class=card><h3>Version history</h3><div class=bd><div class=tl>${S.history.map(h=>`<div><b>${esc(h.kind)}</b> ${esc(h.from)} → ${esc(h.to)}<br><small>${esc(when(h.ts))} · ${esc(h.reason)}</small></div>`).join('')||'No version changes.'}</div></div></div>`}
async function act(k,v){if(k==='switch'&&!v)return;const r=await j('/api/'+k,{method:'POST',body:JSON.stringify({version:v})});
 $('sw').value='';await init();toast(r.error||(k=='rollback'?'Rolled back':'Switched')+' · active '+S.active)}
init();
</script></html>
"""


SYS = SyntheticSystems()
LOG = path("logs", "tool_calls.jsonl")


def _record(aid):
    try:
        with open(record_path(aid), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return None


def _calls(aid):
    out = []
    try:
        with open(LOG, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("alert_id") == aid:
                    out.append(r)
    except FileNotFoundError:
        pass
    return out[-24:]


def _render_text(b):
    lines = [f"INVESTIGATION BRIEF  alert={b['alert_id']}  version={b['version']}  mode={b['mode']}",
             f"RECOMMENDATION: {b['recommendation'].upper()}  confidence={b['confidence']}  status={b['status']}", "EVIDENCE:"]
    lines += [f" - {c['text']}  [{', '.join(c['evidence'])}]" for c in b["claims"]]
    return "\n".join(lines)


def _context(aid):
    a = SYS.get_alert(aid)
    card = a["card_id"]
    rows = SYS.get_transactions(card, 30, a["timestamp"])["transactions"]
    rows.sort(key=lambda r: r["ts"], reverse=True)
    rec = _record(aid) or {}
    draft = rec.get("draft")
    if draft:
        draft = {k: v for k, v in draft.items() if k != "tool_calls"}
        draft["text"] = _render_text(draft)
    return {"alert": {"id": aid, "card": card, "amount": a["amount"], "currency": a["currency"], "merchant": a["merchant_name"],
                      "country": a["country"], "rule": a["rule_triggered"], "score": a["rule_score"], "ts": a["timestamp"],
                      "memo": a.get("memo", "")},
            "home_country": SYS.cards[card]["home_country"],   # no name / email / address is ever sent to the browser
            "transactions": rows, "device": SYS.get_device(a["device_id"]), "merchant": SYS.get_merchant(a["merchant_id"]),
            "calls": _calls(aid), "draft": draft, "final": rec.get("final")}


class H(BaseHTTPRequestHandler):
    def _send(self, obj, code=200, ctype="application/json"):
        body = obj.encode() if isinstance(obj, str) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/":
            return self._send(PAGE, ctype="text/html")
        if u.path == "/api/state":
            fin, drafts = {}, {}
            for a in load_json("data", "alerts.json"):
                r = _record(a["alert_id"])
                if r:
                    drafts[a["alert_id"]] = 1
                    if r.get("final"):
                        fin[a["alert_id"]] = r["final"]["decision"]
            S0 = load_settings()
            return self._send({"active": vm.get_active(), "finalized": fin, "llm": {"available": OR.available(), "models": model_ids(S0)}, "drafts": drafts, "history": vm.read_history()[-12:][::-1],
                               "alerts": [{"id": a["alert_id"], "merchant": a["merchant_name"], "amount": a["amount"],
                                           "currency": a["currency"], "rule": a["rule_triggered"], "score": a["rule_score"],
                                           "country": a["country"], "ts": a["timestamp"]}
                                          for a in load_json("data", "alerts.json")]})
        if u.path == "/api/context":
            try:
                return self._send(_context(q["alert"]))
            except Exception as e:
                return self._send({"error": f"{type(e).__name__}: {e}"})
        if u.path == "/api/investigate":
            faults = {}
            if q.get("ft"):
                t, _, k = q["ft"].partition("=")
                faults[t] = k
            if q.get("fm"):
                faults["model"] = "all" if q["fm"] == "all" else [q["fm"]]
            try:
                b = investigate(q["alert"], version=q.get("version") or None, faults=faults,
                                force_model=q.get("force") or None, timeout_s=0.5 if faults else None, save=True, use_llm=q.get("llm") == "1",
                                log_path=path("logs", "tool_calls.jsonl"))
                out = {k: v for k, v in b.items() if k != "tool_calls"}
                out["steps_log"] = [{"tool": t["tool"], "status": t["status"], "attempts": t["attempts"], "latency_ms": t["latency_ms"]}
                                    for t in b.get("tool_calls", [])]
                return self._send(out)
            except Exception as e:  # keep the demo page alive
                return self._send({"error": f"{type(e).__name__}: {e}"})
        self._send({"error": "not found"}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0) or "{}")
        try:
            if self.path == "/api/signoff":
                return self._send(finalize(body["alert"], body["analyst"], body["decision"], body.get("note") or "via web ui"))
            if self.path == "/api/switch":
                return self._send(vm.set_active(body["version"], "web ui switch"))
            if self.path == "/api/rollback":
                return self._send(vm.rollback("web ui rollback"))
        except Exception as e:
            return self._send({"error": f"{type(e).__name__}: {e}"})
        self._send({"error": "not found"}, 404)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    print(f"Serving on http://127.0.0.1:{a.port}  (Ctrl+C to stop)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()
