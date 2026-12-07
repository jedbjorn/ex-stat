"""The comparison report: one self-contained HTML file, one column per chat.

No external assets, light and dark from the system setting. Layout follows the Eiffel
Tower benchmark report: side tabs, a table per metric group, collapsible detail lists.
"""
from __future__ import annotations

import datetime as dt
import html
import re

from .. import categories as cat

DASH = "—"
NOT_REPORTED = "not reported"
PROMPT_LIMIT = 3000
END_LABELS = {"completed": "completed", "interrupted": "interrupted", "output_limit": "hit the output limit",
              "unknown": "not recorded"}
EVENT_LABELS = {"compaction": "context compacted", "output_limit": "output limit hit", "retry": "request retried"}

CSS = """
:root{--bg:#f6f7f9;--panel:#fff;--fg:#1a1d21;--muted:#5d6673;--line:#dfe3e8;--head:#eef0f3;--accent:#1f5fbf;
--accent-bg:#e8f0fc;--sub:#fafbfc;--warn:#8a5300;--warn-bg:#fff4dc;--size:15px}
@media (prefers-color-scheme:dark){:root{--bg:#14171a;--panel:#1c2024;--fg:#e8eaed;--muted:#9aa3ad;--line:#30363d;
--head:#22272d;--accent:#7fb0ff;--accent-bg:#1d2b40;--sub:#181b1f;--warn:#f0c674;--warn-bg:#3a2f14}}
*{box-sizing:border-box}
html,body{margin:0;height:100%}
body{background:var(--bg);color:var(--fg);font:var(--size)/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
display:grid;grid-template-columns:270px 1fr;grid-template-rows:100vh}
nav{border-right:1px solid var(--line);background:var(--panel);overflow-y:auto;padding:18px 10px}
nav h1{font-size:15px;margin:0 8px 4px;line-height:1.3}
nav p{font-size:12px;color:var(--muted);margin:0 8px 14px}
nav button.tab{display:block;width:100%;text-align:left;font:inherit;font-size:15px;color:var(--fg);background:none;
border:0;border-radius:6px;padding:8px 10px;cursor:pointer}
nav button.tab:hover{background:var(--bg)}
nav button.tab[aria-current="true"]{background:var(--accent-bg);color:var(--accent);font-weight:600}
nav .group{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin:14px 10px 4px}
nav .tools{margin:16px 8px 0;display:flex;gap:6px;align-items:center;font-size:12px;color:var(--muted)}
nav .tools button{font:inherit;font-size:13px;padding:3px 9px;border:1px solid var(--line);border-radius:5px;
background:none;color:var(--fg);cursor:pointer}
nav .gen{margin:18px 8px 0;font-size:11px;color:var(--muted)}
main{overflow-y:auto;padding:34px 40px 80px}
section{scroll-margin-top:40px}
.js section{display:none} .js section.on{display:block}
h2{font-size:1.75em;margin:0 0 4px;line-height:1.2}
h3{font-size:1.05em;margin:26px 0 8px;color:var(--accent)}
p{margin:6px 0 12px}
.hint{color:var(--muted);font-size:.93em;max-width:900px;margin:0 0 18px}
ul.hint{padding-left:1.2em} ul.hint li{margin:6px 0}
.warn{background:var(--warn-bg);color:var(--warn);border-radius:8px;padding:10px 14px;max-width:900px;margin:0 0 18px}
.warn b{font-weight:600}
a{color:var(--accent);text-decoration:none} a:hover{text-decoration:underline}
.wrap{overflow-x:auto;border:1px solid var(--line);border-radius:8px;background:var(--panel)}
table{border-collapse:collapse;width:100%;min-width:640px;table-layout:fixed;font-variant-numeric:tabular-nums}
table.log{table-layout:auto;min-width:0}
th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:right;vertical-align:top;white-space:nowrap}
tr:last-child td,tr:last-child th{border-bottom:0}
thead th{background:var(--head);font-weight:600;white-space:normal;vertical-align:bottom;overflow-wrap:anywhere}
thead th small{display:block;font-weight:400;color:var(--muted)}
tbody th{text-align:left;font-weight:500;position:sticky;left:0;background:var(--panel);white-space:normal}
thead th:first-child{position:sticky;left:0;text-align:left;width:250px}
tbody th.sub{padding-left:28px;color:var(--muted);font-weight:400}
tbody tr.head th,tbody tr.head td{background:var(--sub);font-weight:600}
td.txt{white-space:normal;text-align:right;overflow-wrap:anywhere;font-size:.9em}
td.na{color:var(--muted)}
details{border:1px solid var(--line);border-radius:8px;margin:8px 0;background:var(--panel)}
summary{cursor:pointer;padding:10px 14px;font-weight:600}
summary small{font-weight:400;color:var(--muted);margin-left:8px}
details .wrap{border:0;border-top:1px solid var(--line);border-radius:0}
details ol{margin:0;padding:10px 14px 12px 40px;border-top:1px solid var(--line);font-size:.93em}
details li{margin:3px 0;overflow-wrap:anywhere}
table.log th,table.log td{text-align:left;white-space:normal;font-size:.93em;padding:6px 12px;overflow-wrap:anywhere}
table.log td.num{text-align:right;white-space:nowrap}
table.log td.nw,table.log thead th{white-space:nowrap;overflow-wrap:normal}
table.log thead th:first-child{width:auto;position:static}
table.log td.pre{white-space:pre-wrap}
table.log tr.event td{color:var(--muted);font-style:italic}
.ok{color:var(--muted)} .fail{font-weight:600}
dl{max-width:900px;margin:0} dt{font-weight:600;margin-top:16px} dd{margin:2px 0 0}
code{font:.87em ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:var(--head);padding:1px 5px;
border-radius:4px}
@media (max-width:820px){
body{grid-template-columns:1fr;grid-template-rows:auto 1fr}
nav{border-right:0;border-bottom:1px solid var(--line);display:flex;overflow-x:auto;padding:8px;gap:4px}
nav h1,nav p,nav .group,nav .tools,nav .gen{display:none}
nav button.tab{width:auto;white-space:nowrap}
main{padding:22px 16px 60px}}
@media print{body{display:block} nav{display:none} main{overflow:visible;padding:0}
.js section{display:block;margin-bottom:32px} details{break-inside:avoid}}
"""

# Side tabs: one button per <section>, built from its data-title / data-group. Left and right arrows change tab.
JS = """
(function(){
document.documentElement.classList.add('js');
var nav=document.getElementById('nav'),main=document.getElementById('main');
var sections=Array.prototype.slice.call(document.querySelectorAll('main section'));
var buttons=[],group='';
sections.forEach(function(s,i){
  var g=s.dataset.group;
  if(g&&g!==group){group=g;var h=document.createElement('div');h.className='group';h.textContent=g;nav.appendChild(h);}
  var b=document.createElement('button');b.className='tab';b.type='button';b.textContent=s.dataset.title;
  b.addEventListener('click',function(){show(i,true);});
  nav.appendChild(b);buttons.push(b);
});
var tools=document.createElement('div');tools.className='tools';
tools.innerHTML='Text <button type="button" data-d="-1">A\\u2212</button><button type="button" data-d="1">A+</button>';
nav.appendChild(tools);
var gen=document.getElementById('gen');if(gen)nav.appendChild(gen);
var size=15;
tools.addEventListener('click',function(e){
  var d=e.target.dataset.d;if(!d)return;
  size=Math.max(12,Math.min(26,size+Number(d)));
  document.documentElement.style.setProperty('--size',size+'px');
});
var current=0;
function show(i,setHash){
  current=(i+sections.length)%sections.length;
  sections.forEach(function(s,k){s.classList.toggle('on',k===current);});
  buttons.forEach(function(b,k){b.setAttribute('aria-current',k===current?'true':'false');});
  main.scrollTop=0;
  buttons[current].scrollIntoView({block:'nearest',inline:'nearest'});
  if(setHash)history.replaceState(null,'','#'+sections[current].id);
}
function fromHash(){
  var id=location.hash.slice(1),i=sections.findIndex(function(s){return s.id===id;});
  show(i<0?0:i,false);
}
window.addEventListener('hashchange',fromHash);
document.addEventListener('keydown',function(e){
  if(e.altKey||e.ctrlKey||e.metaKey)return;
  var t=e.target&&e.target.tagName;if(t==='INPUT'||t==='TEXTAREA')return;
  if(e.key==='ArrowRight')show(current+1,true);
  if(e.key==='ArrowLeft')show(current-1,true);
});
fromHash();
})();
"""


# ---------------------------------------------------------------- formatting
def esc(v) -> str:
    return html.escape(str(v), quote=True)


def n(v) -> str:
    return DASH if v is None else f"{v:,}"


def reported(v) -> str:
    """A count the harness may not log at all."""
    return NOT_REPORTED if v is None else f"{v:,}"


def dur(s) -> str:
    if s is None:
        return DASH
    if 0 < s < 10:
        return f"{s:.1f}s"
    s = round(s)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}h {m:02d}m {sec:02d}s" if h else f"{m}m {sec:02d}s" if m else f"{sec}s"


def usd(v) -> str:
    if v is None:
        return NOT_REPORTED
    return "$0.00" if v == 0 else "under $0.01" if v < 0.005 else f"${v:,.2f}"


def local(iso_s, fmt="%b %d %H:%M") -> str:
    if not iso_s:
        return DASH
    t = dt.datetime.fromisoformat(iso_s.replace("Z", "+00:00")).astimezone()
    return t.strftime(fmt)


def calls_cell(calls, failed) -> str:
    if not calls:
        return DASH
    return f"{calls:,}" if not failed else f"{calls:,} ({failed:,} failed)"


def column_title(m: dict) -> tuple[str, str]:
    ident = m["identity"]
    return ident["model_id"] or "unknown model", f'{ident["harness_label"]} · {local(ident["started"])}'


# ---------------------------------------------------------------- comparison tables
def tables(runs: list[dict]) -> list[tuple[str, str, str | None, list]]:
    """(section id, title, hint, rows). A row is (label, fn) or (label, fn, "head")."""
    I = lambda k: (lambda m: m["identity"][k])                                  # noqa: E741
    T = lambda k: (lambda m: m["time"][k])
    K = lambda k: (lambda m: n(m["tokens"][k]))
    V = lambda k: (lambda m: n(m["visual"][k]))
    O = lambda k: (lambda m: n(m["outcome"][k]))                                # noqa: E741

    overview = [
        ("Harness", lambda m: m["identity"]["harness_version"] or m["identity"]["harness_label"]),
        ("Model ID in the logs", lambda m: I("model_id")(m) or NOT_REPORTED),
        ("Provider", lambda m: I("provider")(m) or NOT_REPORTED),
        ("Effort setting", lambda m: I("effort")(m) or NOT_REPORTED),
        ("Chat title", lambda m: I("title")(m) or DASH),
        ("Started (local time)", lambda m: local(I("started")(m))),
        ("Prompts sent", O("prompts")),
        ("Total active time", lambda m: dur(T("active_seconds")(m))),
        ("Model requests", lambda m: n(T("requests")(m))),
        ("Total tokens", K("total")),
        ("Tool calls", lambda m: calls_cell(m["tools"]["calls"], m["tools"]["failed"])),
        ("Images the model looked at", V("images")),
        ("Web search queries", lambda m: n(len(m["web"]["queries"]))),
        ("Cost logged by the harness", lambda m: usd(m["tokens"]["cost_usd"])),
        ("Warnings", lambda m: n(len(m["warnings"])) if m["warnings"] else "none"),
    ]
    timing = [
        ("Total active time (all prompts)", lambda m: dur(T("active_seconds")(m))),
        ("  of which waiting on tools", lambda m: dur(T("tool_seconds")(m))),
        ("  of which model thinking / writing", lambda m: dur(T("model_seconds")(m))),
        ("Longest single prompt", lambda m: dur(T("longest_turn_seconds")(m))),
        ("Time to first tool call", lambda m: dur(T("first_tool_call_seconds")(m))),
        ("Model requests", lambda m: n(T("requests")(m))),
        ("Average model time per request", lambda m: dur(T("seconds_per_request")(m))),
        ("Output tokens per second (approximate)", lambda m: n(T("output_tokens_per_second")(m))),
    ]
    if any(m["time"]["subagent_requests"] for m in runs):
        timing.insert(6, ("  of which by sub-agents", lambda m: n(T("subagent_requests")(m))))
    tokens = [
        ("Input, not cached", K("input")),
        ("Input, read from cache", K("cache_read")),
        ("Input, written to cache", K("cache_write")),
        ("Output", K("output")),
        ("  of which reasoning", lambda m: reported(m["tokens"]["reasoning"])),
        ("Total", K("total")),
        ("Largest single request (context size)", K("largest_request")),
        ("Context compactions", lambda m: reported(m["tokens"]["compactions"])),
        ("Cost logged by the harness", lambda m: usd(m["tokens"]["cost_usd"])),
        ("Overhead tokens outside the conversation", lambda m: n(m["tokens"]["overhead_tokens"])
         if m["tokens"]["overhead_tokens"] else "none logged"),
    ]
    if any(m["tokens"]["subagent_total"] for m in runs):
        tokens.insert(6, ("  of which used by sub-agents", K("subagent_total")))

    visual = [
        ("Images that reached the model", V("images")),
        ("First image, active time into the chat", lambda m: dur(m["visual"]["first_image_seconds"])),
        ("Tool calls before the first image", V("calls_before_first")),
        ("Tool calls after the first image", V("calls_after_first")),
        ("Tool calls after the last image", V("calls_after_last")),
    ]
    web = [
        ("Web search calls", lambda m: n(m["web"]["searches"])),
        ("Search queries sent", lambda m: n(len(m["web"]["queries"]))),
        ("Web pages opened", lambda m: n(m["web"]["pages_opened"])),
        ("First lookup, active time into the chat", lambda m: dur(m["web"]["first_lookup_seconds"])),
    ]
    outcome = [
        ("Prompts sent", O("prompts")),
        ("Follow-up prompts after the first", O("follow_ups")),
        ("Prompts the model finished", O("completed")),
        ("Prompts interrupted", O("interrupted")),
        ("Prompts that ended on the output limit", O("output_limit")),
        ("Prompts with no recorded ending", O("unknown")),
        ("Output-limit hits", lambda m: reported(m["outcome"]["output_limit_hits"])),
        ("Requests retried after an error", lambda m: reported(m["outcome"]["retries"])),
    ]
    if any(m["outcome"]["automatic_turns"] for m in runs):
        outcome.insert(2, ("  of which started by the harness", O("automatic_turns")))

    return [
        ("overview", "At a glance", None, overview),
        ("time", "Time", "Active time runs from each prompt until the model stopped; time the chat sat idle "
         "between prompts is not counted. Model time is active time minus time waiting on tools.", timing),
        ("tokens", "Tokens", "Counted over the whole chat, every prompt included. Cached input is shown "
         "separately from uncached input for every harness.", tokens),
        ("tools", "Tool calls", "Calls each model made, with failures in brackets. MCP servers get a block "
         "each; a harness's own tools are grouped by the kind of work they do.", tool_rows(runs)),
        ("visual", "Visual checks", "An image counts only if it actually reached the model, whichever tool "
         "returned it.", visual),
        ("web", "Web research", "Searches and page reads the model did on its own.", web),
        ("outcome", "Outcome signals", "How each prompt ended. This says what happened, not how good the "
         "result is.", outcome),
    ]


def tool_rows(runs: list[dict]) -> list:
    def total(m, key, name, tool=None):
        for b in m["tools"]["servers" if key == "server" else "categories"]:
            if b[key] == name:
                if tool is None:
                    return calls_cell(b["calls"], b["failed"])
                for t in b["tools"]:
                    if t["name"] == tool:
                        return calls_cell(t["calls"], t["failed"])
        return DASH

    rows: list = [("All tool calls", lambda m: calls_cell(m["tools"]["calls"], m["tools"]["failed"]), "head")]
    servers: dict[str, dict[str, int]] = {}
    for m in runs:
        for b in m["tools"]["servers"]:
            seen = servers.setdefault(b["server"], {})
            for t in b["tools"]:
                seen[t["name"]] = seen.get(t["name"], 0) + t["calls"]
    for server in sorted(servers, key=lambda s: -sum(servers[s].values())):
        rows.append((f"{server} (MCP server)", (lambda s: lambda m: total(m, "server", s))(server), "head"))
        for tool in sorted(servers[server], key=lambda t: (-servers[server][t], t)):
            rows.append((f"  {tool}", (lambda s, t: lambda m: total(m, "server", s, t))(server, tool)))
    used = {b["category"] for m in runs for b in m["tools"]["categories"]}
    if used:
        rows.append(("Built-in tools, by kind of work", lambda m: calls_cell(
            sum(b["calls"] for b in m["tools"]["categories"]), sum(b["failed"] for b in m["tools"]["categories"])),
            "head"))
        for kind in [c for c in cat.LABELS if c in used] + sorted(used - set(cat.LABELS)):
            rows.append((f"  {cat.LABELS.get(kind, kind)}", (lambda k: lambda m: total(m, "category", k))(kind)))
    rows.append(("Longest run of consecutive failures", lambda m: n(m["tools"]["longest_failure_run"]), "head"))
    if any(m["tools"]["no_result"] for m in runs):
        rows.append(("Calls with no result logged", lambda m: n(m["tools"]["no_result"])))
    if any(m["tools"]["subagent_calls"] for m in runs):
        rows.append(("Calls made by sub-agents", lambda m: n(m["tools"]["subagent_calls"])))
    return rows


def html_table(runs: list[dict], rows: list) -> str:
    h = ['<div class="wrap"><table><thead><tr><th></th>']
    for m in runs:
        title, small = column_title(m)
        h.append(f"<th>{esc(title)}<small>{esc(small)}</small></th>")
    h.append("</tr></thead><tbody>")
    for row in rows:
        label, fn = row[0], row[1]
        head = len(row) > 2
        sub = label.startswith("  ")
        row_attr = ' class="head"' if head else ""
        th_attr = ' class="sub"' if sub else ""
        h.append(f"<tr{row_attr}><th{th_attr}>{esc(label.strip())}</th>")
        for m in runs:
            v = str(fn(m))
            cls = "txt" if len(v) > 22 else ""
            if v in (DASH, NOT_REPORTED, "none", "none logged"):
                cls = (cls + " na").strip()
            attr = f' class="{cls}"' if cls else ""
            h.append(f"<td{attr}>{esc(v)}</td>")
        h.append("</tr>")
    h.append("</tbody></table></div>")
    return "".join(h)


# ---------------------------------------------------------------- detail blocks
def name_of(m: dict) -> str:
    title, small = column_title(m)
    return f"{title} ({small})"


def detail_lists(runs, title, items_fn, noun) -> str:
    out = [f"<h3>{esc(title)}</h3>"]
    none = []
    for m in runs:
        items = items_fn(m)
        if not items:
            none.append(name_of(m))
            continue
        out.append(f"<details><summary>{esc(name_of(m))}<small>{len(items):,} {noun}</small></summary><ol>")
        out += [f"<li>{esc(i)}</li>" for i in items]
        out.append("</ol></details>")
    if none:
        out.append(f'<p class="hint">None: {esc("; ".join(none))}.</p>')
    return "".join(out)


def prompts_block(runs) -> str:
    p = ['<h2>Prompts</h2><p class="hint">Every prompt in each chat, in order, with how long the model worked '
         "on it. The whole chat is parsed, so a warm-up prompt and the real task both appear here.</p>"]
    for m in runs:
        rows = m["prompts"]
        p.append(f'<details open><summary>{esc(name_of(m))}<small>{len(rows):,} prompt{"" if len(rows) == 1 else "s"}'
                 '</small></summary><div class="wrap"><table class="log"><thead><tr><th>#</th><th>Sent</th>'
                 "<th>Prompt</th><th>Worked for</th><th>Ended</th></tr></thead><tbody>")
        for r in rows:
            text = re.sub(r"\n\s*\n+", "\n\n", r["prompt"].strip())
            if len(text) > PROMPT_LIMIT:
                text = text[:PROMPT_LIMIT].rstrip() + f" … ({len(r['prompt']) - PROMPT_LIMIT:,} more characters)"
            if r["origin"] == "auto":
                text = "[started by the harness] " + text
            p.append(f'<tr><td class="num">{r["index"]}</td><td class="nw">{local(r["time"], "%b %d %H:%M:%S")}</td>'
                     f'<td class="pre">{esc(text)}</td><td class="num">{dur(r["seconds"])}</td>'
                     f'<td class="nw">{esc(END_LABELS.get(r["end_reason"], r["end_reason"]))}</td></tr>')
        p.append("</tbody></table></div></details>")
    return "".join(p)


def timeline_block(runs) -> str:
    p = ['<h2>Timeline</h2><p class="hint">Every tool call each model made, in order, with its result and how '
         "long it took. “Into chat” is active time since the first prompt.</p>"]
    for m in runs:
        t = m["tools"]
        rows = [("call", c["time"] or "", c) for c in m["timeline"]] + \
               [("event", e["time"] or "", e) for e in m["events"]]
        rows.sort(key=lambda r: r[1])
        p.append(f'<details><summary>{esc(name_of(m))}<small>{t["calls"]:,} calls, {t["failed"]:,} failed</small>'
                 '</summary><div class="wrap"><table class="log"><thead><tr><th>#</th><th>Time</th><th>Into chat</th>'
                 "<th>Tool</th><th>Result</th><th>What</th><th>Took</th></tr></thead><tbody>")
        i = 0
        for kind, _when, r in rows:
            if kind == "event":
                p.append(f'<tr class="event"><td></td><td class="num">{local(r["time"], "%H:%M:%S")}</td>'
                         f'<td class="num">{dur(r["seconds"])}</td><td colspan="4">'
                         f'{esc(EVENT_LABELS.get(r["kind"], r["kind"]))}'
                         f'{esc(": " + r["detail"] if r["detail"] else "")}</td></tr>')
                continue
            i += 1
            tool = f'{r["server"]}: {r["tool"]}' if r["server"] else r["tool"]
            if r["subagent"]:
                tool += " (sub-agent)"
            if r["ok"] is None:
                res, cls = "no result", "ok"
            elif r["ok"]:
                res, cls = ("ok, returned an image" if r["image"] else "ok"), "ok"
            else:
                res, cls = "failed" + (f': {r["error"]}' if r["error"] else ""), "fail"
            what = r["summary"]
            if len(r["queries"]) > 1:
                what = "; ".join(r["queries"])
            p.append(f'<tr><td class="num">{i}</td><td class="num">{local(r["time"], "%H:%M:%S")}</td>'
                     f'<td class="num">{dur(r["seconds"])}</td><td>{esc(tool)}</td>'
                     f'<td class="{cls}">{esc(res)}</td><td>{esc(what)}</td>'
                     f'<td class="num">{dur(r["duration"]) if r["duration"] is not None else ""}</td></tr>')
        p.append("</tbody></table></div></details>")
    return "".join(p)


def notes(report: dict) -> list[tuple[str, str]]:
    """(title, html body). Generated from the data, so they say what is true of this report."""
    runs = report["sessions"]
    out = []
    warned = [(m, w) for m in runs for w in m["warnings"]]
    if warned:
        out.append(("Records ex-stat did not recognise",
                    "These chat-log formats are undocumented and change without notice. "
                    + " ".join(f"<b>{esc(name_of(m))}:</b> {esc(w)}" for m, w in warned)))
    if report["failures"]:
        out.append(("Chats that could not be parsed",
                    "They are left out of every table. " + " ".join(
                        f"<b>{esc(f['id'])}:</b> {esc(f['error'])}." for f in report["failures"])))
    gaps = [(m, m["not_reported"]) for m in runs if m["not_reported"]]
    if gaps:
        out.append(("Numbers a harness does not report",
                    "Shown as “not reported”, never as zero. " + " ".join(
                        f"<b>{esc(name_of(m))}:</b> {esc(', '.join(g))}." for m, g in gaps)))
    checks = [(m, m["cross_check"]) for m in runs if m["cross_check"]]
    if checks:
        parts = []
        for m, c in checks:
            if c["matches"] and c["overhead_tokens"]:
                parts.append(f"<b>{esc(name_of(m))}:</b> {esc(c['source'])} is {c['overhead_tokens']:,} tokens "
                             "higher than the conversation, on every count. The harness also counts background "
                             "requests there, so the difference is listed as overhead.")
            elif c["matches"]:
                parts.append(f"<b>{esc(name_of(m))}:</b> token totals match {esc(c['source'])} exactly.")
            else:
                diff = ", ".join(f"{k} {v:+,}" for k, v in c["difference"].items())
                parts.append(f"<b>{esc(name_of(m))}:</b> token totals differ from {esc(c['source'])} ({esc(diff)}; "
                             "parsed minus harness). A chat that was resumed, or is still running, can cause this.")
        without = [name_of(m) for m in runs if not m["cross_check"]]
        if without:
            parts.append(f"No independent total is kept in the log for: {esc('; '.join(without))}.")
        out.append(("Cross-check against the harness's own totals", " ".join(parts)))
    extra = [(m, note) for m in runs for note in m["notes"]]
    if extra:
        out.append(("Remarks from the parsers", " ".join(f"<b>{esc(name_of(m))}:</b> {esc(x)}" for m, x in extra)))
    overhead = [m for m in runs if m["tokens"]["overhead_tokens"]]
    if overhead:
        out.append(("Overhead tokens",
                    "Requests the harness made outside the conversation, such as background context compaction or "
                    "writing the chat's title. They are listed in the Tokens table and are not part of any total. "
                    + " ".join(f"<b>{esc(name_of(m))}:</b> {m['tokens']['overhead_tokens']:,}." for m in overhead)))
    out += [
        ("Where the numbers come from",
         "Only from each harness's own chat log on this machine, read without changing it. ex-stat knows nothing "
         "about the task, so nothing here measures the quality of the result."),
        ("Cached input",
         "Codex counts cached tokens inside its input figure and the other harnesses count them outside it. "
         "ex-stat subtracts them for Codex, so “input, not cached” means the same thing in every column."),
        ("Reasoning tokens",
         "Where a harness reports them they are part of the output count, not added to it."),
        ("Time waiting on tools is approximate",
         "It is measured from each harness's own tool-call timestamps; calls that overlap are counted once. "
         "Model time is the rest of the active time, so “output tokens per second” includes time to first token "
         "and any queueing, not only generation speed."),
        ("Cost",
         "Only a cost the harness itself logged is shown. It is that harness's own estimate, not a bill, and "
         "ex-stat does not price tokens."),
        ("Clock", f"Times are this machine's local time ({esc(report['timezone'])})."),
    ]
    return out


# ---------------------------------------------------------------- page
def render(report: dict) -> str:
    runs = report["sessions"]
    when = local(report["generated_at"], "%Y-%m-%d %H:%M")
    models = len({m["identity"]["model_id"] for m in runs})
    harnesses = len({m["identity"]["harness"] for m in runs})
    lede = (f'{len(runs)} chat{"" if len(runs) == 1 else "s"}, {models} model{"" if models == 1 else "s"}, '
            f'{harnesses} harness{"" if harnesses == 1 else "es"}.')
    sections = []          # (id, tab title, sidebar group, html)
    problems = sum(len(m["warnings"]) for m in runs) + len(report["failures"])

    for key, title, hint, rows in tables(runs):
        p = [f"<h2>{esc(title)}</h2>"]
        if key == "overview":
            p.append(f'<p class="hint">{esc(lede)} A first, generic pass: what each model did, from what every '
                     "chat log has in common.</p>")
            if problems:
                p.append(f'<p class="warn"><b>{problems} warning{"" if problems == 1 else "s"}.</b> Some records '
                         'were not recognised or a chat could not be parsed, so totals may be incomplete. See '
                         '<a href="#notes">Notes</a>.</p>')
        if hint:
            p.append(f'<p class="hint">{esc(hint)}</p>')
        p.append(html_table(runs, rows))
        if key == "visual":
            p.append(detail_lists(
                runs, "Image checks",
                lambda m: [f'{local(c["time"], "%H:%M:%S")} (+{dur(c["seconds"])}) {c["tool"]}'
                           + (f': {c["summary"]}' if c["summary"] else "") for c in m["visual"]["checks"]], "images"))
        if key == "web":
            p.append(detail_lists(runs, "Search queries", lambda m: m["web"]["queries"], "queries"))
            p.append(detail_lists(runs, "Pages opened", lambda m: m["web"]["pages"], "pages"))
        sections.append((key, title, "Results", "".join(p)))
        if key == "overview":
            sections.append(("prompts", "Prompts", "Results", prompts_block(runs)))

    sections.append(("timeline", "Timeline", "Detail", timeline_block(runs)))
    p = ['<h2>Notes</h2><p class="hint">What the numbers do and do not cover, and anything ex-stat could not '
         "read.</p><dl>"]
    for t, body in notes(report):
        p.append(f"<dt>{esc(t)}</dt><dd>{body}</dd>")
    p.append("</dl>")
    sections.append(("notes", "Notes", "Reference", "".join(p)))

    out = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           f"<title>ex-stat — {len(runs)} chat{'' if len(runs) == 1 else 's'} compared</title>",
           f"<style>{CSS}</style></head><body>",
           '<nav id="nav" aria-label="Sections"><h1>ex-stat: chat comparison</h1>',
           f"<p>{esc(lede)}</p></nav>", '<main id="main">']
    for key, title, group, body in sections:
        out.append(f'<section id="{key}" data-title="{esc(title)}" data-group="{group}">{body}</section>')
    out.append(f'<div class="gen" id="gen">Generated {esc(when)} by ex-stat {esc(report["ex_stat"])}.</div>')
    out.append(f"</main><script>{JS}</script></body></html>")
    return "\n".join(out)
