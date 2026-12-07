"""The picker page: one self-contained HTML document, no external assets."""
from __future__ import annotations

import json

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>ex-stat</title>
<style>
:root{--bg:#f6f7f9;--panel:#fff;--fg:#1a1d21;--muted:#5d6673;--line:#dfe3e8;--head:#eef0f3;--accent:#1f5fbf;
--accent-fg:#fff;--accent-bg:#e8f0fc;--warn:#8a5300;--warn-bg:#fff4dc;--bad:#a4262c;--bad-bg:#fde7e9}
@media (prefers-color-scheme:dark){:root{--bg:#14171a;--panel:#1c2024;--fg:#e8eaed;--muted:#9aa3ad;--line:#30363d;
--head:#22272d;--accent:#7fb0ff;--accent-fg:#10141a;--accent-bg:#1d2b40;--warn:#f0c674;--warn-bg:#3a2f14;
--bad:#ff9aa2;--bad-bg:#3d1c1f}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:980px;margin:0 auto;padding:36px 24px 80px}
h1{font-size:1.7em;margin:0 0 2px}
.lede{color:var(--muted);margin:0 0 26px}
.dd{position:relative;margin:0 0 10px}
.dd-btn{display:flex;width:100%;align-items:center;gap:10px;font:inherit;color:var(--fg);background:var(--panel);
border:1px solid var(--line);border-radius:8px;padding:11px 14px;cursor:pointer;text-align:left}
.dd-btn:hover{border-color:var(--accent)}
.dd-btn:disabled{cursor:default;color:var(--muted)} .dd-btn:disabled:hover{border-color:var(--line)}
.dd-name{font-weight:600;min-width:90px}
.dd-info{color:var(--muted);flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dd-info.on{color:var(--accent);font-weight:600}
.dd-caret{color:var(--muted);transition:transform .12s}
.dd[data-open="true"] .dd-caret{transform:rotate(180deg)}
.dd-panel{position:absolute;z-index:5;left:0;right:0;top:calc(100% + 4px);background:var(--panel);
border:1px solid var(--line);border-radius:8px;box-shadow:0 8px 28px rgba(0,0,0,.18);max-height:420px;overflow-y:auto;
padding:4px}
.row{display:flex;gap:10px;align-items:baseline;padding:7px 10px;border-radius:6px;cursor:pointer;
font-variant-numeric:tabular-nums}
.row:hover{background:var(--bg)}
.row input{flex:none;margin:0;transform:translateY(2px);accent-color:var(--accent)}
.row span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.more{display:block;width:100%;font:inherit;font-size:.93em;color:var(--accent);background:none;border:0;
border-top:1px solid var(--line);margin-top:4px;padding:9px;cursor:pointer}
.empty{color:var(--muted);padding:10px}
#picked{margin:18px 0 0;padding:0;list-style:none}
#picked li{display:flex;gap:10px;align-items:baseline;padding:5px 0;border-bottom:1px solid var(--line)}
#picked .h{color:var(--muted);min-width:80px;font-size:.93em}
#picked .t{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#picked button{font:inherit;border:0;background:none;color:var(--muted);cursor:pointer;padding:0 4px}
#picked button:hover{color:var(--bad)}
.actions{display:flex;gap:12px;align-items:center;margin:22px 0 0}
button.primary{font:inherit;font-weight:600;color:var(--accent-fg);background:var(--accent);border:0;border-radius:8px;
padding:10px 26px;cursor:pointer}
button.primary:disabled{opacity:.45;cursor:default}
button.plain{font:inherit;color:var(--fg);background:none;border:1px solid var(--line);border-radius:8px;
padding:9px 16px;cursor:pointer}
button.plain:hover{border-color:var(--accent)}
#count{color:var(--muted)}
#progress{margin:26px 0 0}
.bar{height:10px;background:var(--head);border-radius:6px;overflow:hidden}
.fill{height:100%;width:0;background:var(--accent);border-radius:6px;transition:width .15s linear}
#plabel{margin:8px 0 0;color:var(--muted);font-variant-numeric:tabular-nums}
.box{margin:22px 0 0;padding:14px 16px;border-radius:8px;background:var(--panel);border:1px solid var(--line)}
.box h2{font-size:1.05em;margin:0 0 6px}
.box p{margin:4px 0}
.box code{font:.87em ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:var(--head);padding:1px 5px;
border-radius:4px;overflow-wrap:anywhere}
.box ul{margin:8px 0 0;padding-left:1.2em} .box li{margin:4px 0;overflow-wrap:anywhere}
.box.warn{background:var(--warn-bg);color:var(--warn);border-color:transparent}
.box.bad{background:var(--bad-bg);color:var(--bad);border-color:transparent}
.note{color:var(--muted);font-size:.93em;margin:14px 0 0}
footer{margin:40px 0 0;color:var(--muted);font-size:.87em}
[hidden]{display:none!important}
</style></head><body><main>
<h1>ex-stat</h1>
<p class="lede">Pick the chats to compare, then press Parse.</p>
<div id="gone" class="box bad" hidden><h2>ex-stat has closed</h2>
<p>Start it again from the Start menu, or run <code>ex-stat ui</code>. Reports already made are still on disk.</p></div>
<div id="harnesses"><p class="empty">Looking for chats…</p></div>
<p id="missing" class="note" hidden></p>
<ul id="picked"></ul>
<div class="actions">
<button id="parse" class="primary" type="button" disabled>Parse</button>
<button id="refresh" class="plain" type="button">Refresh lists</button>
<span id="count"></span>
</div>
<div id="progress" hidden><div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="100">
<div class="fill" id="fill"></div></div><p id="plabel"></p></div>
<div id="result" hidden></div>
<footer>ex-stat __VERSION__ · read-only and local: nothing leaves this machine.
This app closes itself a few minutes after you close this page.</footer>
</main>
<script>
(function(){
'use strict';
var TOKEN=__TOKEN__, BEAT=__BEAT__*1000;
var limit=30, picked=new Map(), open=null, busy=false, gone=false, data=null;
var $=function(id){return document.getElementById(id);};
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}

function api(path,body){
  var opt={headers:{'X-Ex-Stat-Token':TOKEN},cache:'no-store'};
  if(body!==undefined){opt.method='POST';opt.headers['Content-Type']='application/json';opt.body=JSON.stringify(body);}
  return fetch(path,opt).then(function(r){
    return r.json().then(function(j){if(!r.ok)throw Object.assign(new Error(j.error||('error '+r.status)),{http:r.status});return j;});
  },function(){markGone();throw new Error('ex-stat is not running');});
}
function markGone(){gone=true;$('gone').hidden=false;$('parse').disabled=true;$('refresh').disabled=true;}

// ---- lists
function load(){
  return api('/api/sessions?limit='+limit).then(function(d){data=d;draw();});
}
function draw(){
  var box=$('harnesses');box.textContent='';
  var missing=[];
  data.harnesses.forEach(function(h){
    if(!h.found){missing.push(h.label);return;}
    var rows=data.sessions.filter(function(s){return s.harness===h.name;});
    var dd=el('div','dd');dd.dataset.harness=h.name;dd.dataset.open=String(open===h.name);
    var btn=el('button','dd-btn');btn.type='button';btn.setAttribute('aria-expanded',String(open===h.name));
    btn.appendChild(el('span','dd-name',h.label));
    var info=el('span','dd-info');btn.appendChild(info);btn.appendChild(el('span','dd-caret','▾'));
    dd.appendChild(btn);
    if(h.problem){info.textContent='Cannot be read: '+h.problem;btn.disabled=true;box.appendChild(dd);return;}
    var n=rows.filter(function(s){return picked.has(s.id);}).length;
    info.textContent=n?n+' selected':(rows.length?'Choose chats ('+rows.length+' most recent)':'No chats found');
    info.classList.toggle('on',n>0);
    var panel=el('div','dd-panel');panel.hidden=open!==h.name;
    if(!rows.length)panel.appendChild(el('div','empty','No chats found.'));
    rows.forEach(function(s){
      var row=el('label','row');row.title=s.prompt;
      var cb=document.createElement('input');cb.type='checkbox';cb.value=s.id;cb.checked=picked.has(s.id);
      cb.addEventListener('change',function(){
        if(cb.checked)picked.set(s.id,{harness:h.label,text:s.text});else picked.delete(s.id);
        refreshPicked();
        var k=rows.filter(function(x){return picked.has(x.id);}).length;
        info.textContent=k?k+' selected':'Choose chats ('+rows.length+' most recent)';info.classList.toggle('on',k>0);
      });
      row.appendChild(cb);row.appendChild(el('span',null,s.text));panel.appendChild(row);
    });
    if(rows.length>=limit){
      var more=el('button','more','Show older chats');more.type='button';
      more.addEventListener('click',function(){limit=limit*3;more.textContent='Loading…';load();});
      panel.appendChild(more);
    }
    btn.addEventListener('click',function(){open=(open===h.name)?null:h.name;draw();});
    dd.appendChild(panel);box.appendChild(dd);
  });
  if(!box.children.length)box.appendChild(el('p','empty','No supported harness was found on this machine.'));
  $('missing').hidden=!missing.length;
  $('missing').textContent=missing.length?'Not found on this machine: '+missing.join(', ')+'.':'';
  refreshPicked();
}
function refreshPicked(){
  var ul=$('picked');ul.textContent='';
  picked.forEach(function(v,id){
    var li=el('li');li.appendChild(el('span','h',v.harness));li.appendChild(el('span','t',v.text));
    var x=el('button',null,'✕');x.type='button';x.title='Remove';x.setAttribute('aria-label','Remove');
    x.addEventListener('click',function(){picked.delete(id);draw();});
    li.appendChild(x);ul.appendChild(li);
  });
  $('count').textContent=picked.size?picked.size+' chat'+(picked.size===1?'':'s')+' selected':'';
  $('parse').disabled=busy||gone||!picked.size;
}
document.addEventListener('click',function(e){
  if(open&&!e.target.closest('.dd')){open=null;draw();}
});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&open){open=null;draw();}});

// ---- parse job
function setBar(fraction,label){
  var pct=Math.round(fraction*100);
  $('fill').style.width=pct+'%';
  $('fill').parentNode.setAttribute('aria-valuenow',String(pct));
  $('plabel').textContent=label;
}
function poll(){
  api('/api/job').then(function(j){
    if(j.state==='running'){setBar(j.fraction,j.label);setTimeout(poll,250);return;}
    busy=false;refreshPicked();
    if(j.state==='failed'){setBar(j.fraction,'Stopped');showError(j.error);return;}
    if(j.state==='done'){setBar(1,'Done');showResult(j.result);}
  }).catch(function(){busy=false;});
}
function showError(message){
  var box=$('result');box.textContent='';box.className='box bad';box.hidden=false;
  box.appendChild(el('h2',null,'The report could not be made'));box.appendChild(el('p',null,message));
}
function showResult(r){
  var box=$('result');box.textContent='';box.className='box';box.hidden=false;
  box.appendChild(el('h2',null,r.opened?'The report opened in a new tab':'The report is ready'));
  var p=el('p');p.appendChild(document.createTextNode('Saved in '));p.appendChild(el('code',null,r.folder));
  p.appendChild(document.createTextNode(' as report.html, report.json and report.csv.'));box.appendChild(p);
  var again=el('button','plain',r.opened?'Open it again':'Open the report');again.type='button';
  again.style.marginTop='10px';
  again.addEventListener('click',function(){api('/api/open',{}).catch(function(){});});
  box.appendChild(again);
  var bad=r.sessions.filter(function(s){return !s.ok;});
  if(bad.length||r.warnings.length){
    var w=el('div','box warn');
    w.appendChild(el('h2',null,bad.length?bad.length+' chat'+(bad.length===1?'':'s')+' could not be parsed':'Warnings'));
    var ul=el('ul');
    r.warnings.forEach(function(t){ul.appendChild(el('li',null,t));});
    w.appendChild(ul);
    w.appendChild(el('p',null,'The report was still written. Its Notes section lists these too.'));
    box.appendChild(w);
  }
}
$('parse').addEventListener('click',function(){
  if(busy||!picked.size)return;
  busy=true;refreshPicked();$('result').hidden=true;$('progress').hidden=false;setBar(0,'Starting');
  api('/api/parse',{ids:Array.from(picked.keys())}).then(function(){poll();},function(e){
    busy=false;refreshPicked();
    if(e.http===409){poll();return;}
    if(!gone)showError(e.message);
  });
});
$('refresh').addEventListener('click',function(){load().catch(function(){});});

// ---- heartbeat: tells the app this page is still open
function beat(){if(!gone)api('/api/heartbeat',{}).catch(function(){});}
setInterval(beat,BEAT);
document.addEventListener('visibilitychange',function(){if(!document.hidden)beat();});

load().then(function(){
  return api('/api/job').then(function(j){
    if(j.state==='running'){busy=true;refreshPicked();$('progress').hidden=false;poll();}
  });
}).catch(function(e){if(!gone){$('harnesses').textContent='';$('harnesses').appendChild(el('p','empty',e.message));}});
})();
</script></body></html>
"""


def render(token: str, version: str, heartbeat_seconds: int) -> str:
    return (PAGE.replace("__TOKEN__", json.dumps(token))
            .replace("__BEAT__", str(int(heartbeat_seconds)))
            .replace("__VERSION__", version))
