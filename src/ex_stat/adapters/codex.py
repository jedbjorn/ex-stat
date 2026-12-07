"""Codex (CLI and desktop).

Sessions: <codex dir>/sessions/YYYY/MM/DD/rollout-<local time>-<thread id>.jsonl.
<codex dir>/session_index.jsonl maps thread ids to thread names.

Things that are easy to get wrong:
- `token_usage_record.usage.input_tokens` INCLUDES cached tokens; the others do not.
  `thread_token_usage` on the same record is the running thread total: the cross-check.
- The model works through JavaScript "exec" cells. The cell is a wrapper; the real tool
  calls are the `item_completed` events (McpToolCall, CommandExecution, ImageView, ...).
- Guardian reviews and spawned sub-agents are separate rollout files. They are not listed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .. import paths
from ..categories import CODE_CELL, classify
from ..model import (
    COMPACTION,
    COMPLETED,
    INTERRUPTED,
    OUTPUT_LIMIT_HIT,
    RETRY,
    Event,
    Request,
    Session,
    SessionInfo,
    ToolCall,
    Turn,
)
from ..util import clean_prompt, from_iso, from_ms, read_jsonl, secs, summarize_args, text_of
from .base import Adapter, count

# (record type, payload type) pairs that carry nothing ex-stat reports.
IGNORED = {
    ("response_item", "additional_tools"), ("response_item", "message"), ("response_item", "reasoning"),
    ("response_item", "function_call"), ("response_item", "function_call_output"),
    ("response_item", "compaction"), ("response_item", "agent_message"),
    ("response_item", "configuration_update"),
    ("event_msg", "token_count"), ("world_state", None), ("inter_agent_communication_metadata", None),
}
ITEMS_IGNORED = {"AgentMessage", "Reasoning", "SubAgentActivity", "ContextCompaction"}
TOOL_ITEMS = {"McpToolCall", "CommandExecution", "ImageView", "Extension", "FileChange", "CollabAgentToolCall"}
ID_IN_NAME = re.compile(r"rollout-.*?-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.jsonl$")
HEAD_LINES = 400


class CodexAdapter(Adapter):
    name = "codex"
    label = "Codex"

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else paths.codex_dir()

    @property
    def sessions(self) -> Path:
        return self.root / "sessions"

    def available(self) -> bool:
        return self.sessions.is_dir()

    def _files(self) -> dict[str, Path]:
        out = {}
        if self.available():
            for p in self.sessions.rglob("rollout-*.jsonl"):
                m = ID_IN_NAME.search(p.name)
                out[m.group(1) if m else p.stem] = p
        return out

    def _path(self, local_id: str) -> tuple[str, Path]:
        files = self._files()
        sid = self.pick(local_id, list(files))
        return sid, files[sid]

    def size(self, local_id: str) -> int:
        try:
            return self._path(local_id)[1].stat().st_size
        except (LookupError, OSError):
            return 0

    def _titles(self) -> dict[str, str]:
        titles = {}
        index = self.root / "session_index.jsonl"
        if index.is_file():
            for r in read_jsonl(index):
                if r.get("id") and r.get("thread_name"):
                    titles[r["id"]] = r["thread_name"]
        return titles

    # ------------------------------------------------------------------ discover
    def discover(self, since=None, limit=None):
        # File names start with the local start time, so name order is start order.
        files = sorted(self._files().items(), key=lambda kv: kv[1].name, reverse=True)
        titles = self._titles()
        out = []
        for sid, p in files:
            info = self._head(sid, p)
            if info is None:
                continue
            if since and info.started and info.started < since:
                break
            info.title = titles.get(sid)
            out.append(info)
            if limit and len(out) >= limit:
                break
        return out

    def _head(self, sid: str, path: Path) -> SessionInfo | None:
        try:
            size = path.stat().st_size
        except OSError:
            return None
        info = SessionInfo(id=self.full_id(sid), harness=self.name, size=size)
        with open(path, encoding="utf-8", errors="replace") as f:
            for n, line in enumerate(f):
                if n > HEAD_LINES or (info.prompt and info.model):
                    break
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                p = r.get("payload") if isinstance(r.get("payload"), dict) else {}
                kind = r.get("type")
                if kind == "session_meta":
                    if not _is_user_thread(p):
                        return None
                    info.started = from_iso(p.get("timestamp") or r.get("timestamp"))
                    info.working_dir = p.get("cwd")
                elif kind == "turn_context":
                    info.model = info.model or p.get("model")
                elif (p.get("type") == "item_completed" and (p.get("item") or {}).get("type") == "UserMessage"
                      and not info.prompt):
                    info.prompt = _user_text(p["item"])
        return info if info.prompt else None

    # ------------------------------------------------------------------ load
    def load(self, local_id: str) -> Session:
        sid, path = self._path(local_id)
        s = Session(harness=self.name, session_id=self.full_id(sid), title=self._titles().get(sid),
                    unrecorded_events=frozenset({OUTPUT_LIMIT_HIT, RETRY}))
        turns: dict[str, Turn] = {}
        cur: Turn | None = None
        last_time = None
        thread_usage = None
        cells: dict[str, dict] = {}       # open exec cells: call id -> start time, source, tool calls seen
        tool_items = 0
        for r in read_jsonl(path, s.unparsed):
            p = r.get("payload") if isinstance(r.get("payload"), dict) else {}
            kind, ptype = r.get("type"), p.get("type")
            t = from_iso(r.get("timestamp"))
            last_time = t or last_time
            if kind == "session_meta":
                s.harness_version = " ".join(str(x) for x in (p.get("originator"), p.get("cli_version")) if x) or None
                s.working_dir = p.get("cwd")
                s.provider = p.get("model_provider")
            elif kind == "turn_context":
                s.model_id = p.get("model") or s.model_id
                eff = p.get("effort") or p.get("reasoning_effort")
                if isinstance(eff, str):
                    s.effort = eff
            elif kind == "token_usage_record":
                u = p.get("usage") or {}
                cached = u.get("cached_input_tokens", 0) or 0
                s.requests.append(Request(
                    time=t, input=(u.get("input_tokens", 0) or 0) - cached, cache_read=cached,
                    cache_write=u.get("cache_write_input_tokens", 0) or 0, output=u.get("output_tokens", 0) or 0,
                    reasoning=u.get("reasoning_output_tokens")))
                thread_usage = p.get("thread_token_usage") or thread_usage
            elif kind == "compacted":
                s.events.append(Event(time=t, kind=COMPACTION, detail="context compacted"))
            elif kind == "event_msg" and ptype == "task_started":
                cur = Turn(start=t or from_ms((p.get("started_at") or 0) * 1000), origin="auto")
                turns[p.get("turn_id")] = cur
                s.turns.append(cur)
            elif kind == "event_msg" and ptype == "task_complete":
                turn = turns.get(p.get("turn_id")) or cur
                if turn:
                    turn.end, turn.end_reason = t, COMPLETED
            elif kind == "event_msg" and ptype == "turn_aborted":
                turn = turns.get(p.get("turn_id")) or cur
                if turn:
                    turn.end, turn.end_reason = t, INTERRUPTED
            elif kind == "event_msg" and ptype == "thread_settings_applied":
                ts = p.get("thread_settings") or {}
                s.model_id = ts.get("model") or s.model_id
                s.provider = ts.get("model_provider_id") or s.provider
                eff = ts.get("reasoning_effort") or ts.get("effort")
                if isinstance(eff, str):
                    s.effort = eff
            elif kind == "event_msg" and ptype in ("item_completed", "item_started"):
                item = p.get("item") or {}
                ity = item.get("type")
                if ptype == "item_started":
                    pass
                elif ity == "UserMessage":
                    turn = turns.get(p.get("turn_id"))
                    if turn is None:
                        turn = cur = Turn(start=t)
                        s.turns.append(turn)
                    text = _user_text(item)
                    turn.prompt = f"{turn.prompt}\n\n{text}" if turn.prompt else text
                    turn.origin = "user"
                elif ity in TOOL_ITEMS:
                    tool_items += 1
                    s.tool_calls.append(_tool_call(item, p, t))
                elif ity not in ITEMS_IGNORED:
                    count(s.unparsed, f"item: {ity}")
            elif kind == "response_item" and ptype == "custom_tool_call":
                if p.get("name") == "exec":
                    cells[p.get("call_id")] = dict(time=t, source=p.get("input"), before=tool_items)
            elif kind == "response_item" and ptype == "custom_tool_call_output":
                cell = cells.pop(p.get("call_id"), None)
                out = text_of(p.get("output"), 400)
                # A cell that ran to the end without calling any tool still did something
                # (usually listing tools). A cell still running reports back through `wait`.
                if cell and cell["before"] == tool_items and not out.startswith("Script running"):
                    ok = out.startswith("Script completed")
                    s.tool_calls.append(ToolCall(
                        time=cell["time"], name="code cell (no tool call)", category=CODE_CELL, ok=ok,
                        duration=secs(cell["time"], t), summary=summarize_args(cell["source"]),
                        error="" if ok else out))
            elif (kind, ptype) in IGNORED:
                pass
            else:
                count(s.unparsed, f"{kind}: {ptype}" if ptype else str(kind))
        for turn in s.turns:
            if turn.end is None:
                turn.end = last_time
        # A turn the harness opened and nobody prompted, with nothing in it, is noise.
        s.turns = [t for t in s.turns if t.prompt or t.origin == "user" or secs(t.start, t.end)]
        s.tool_calls.sort(key=lambda c: (c.time is None, c.time))
        if thread_usage:
            cached = thread_usage.get("cached_input_tokens", 0) or 0
            s.harness_totals = dict(
                input=(thread_usage.get("input_tokens", 0) or 0) - cached, cache_read=cached,
                cache_write=thread_usage.get("cache_write_input_tokens", 0) or 0,
                output=thread_usage.get("output_tokens", 0) or 0,
                reasoning=thread_usage.get("reasoning_output_tokens"),
                source="Codex's running thread total")
        return s


def _is_user_thread(meta: dict) -> bool:
    if meta.get("thread_source") not in (None, "user"):
        return False
    return not isinstance(meta.get("source"), dict)        # {"subagent": ...}


def _user_text(item: dict) -> str:
    text = " ".join(c.get("text", "") for c in item.get("content") or [] if isinstance(c, dict))
    text = re.sub(r"\\[ \t]*\n", "\n", text)               # Codex stores line breaks as backslash-newline
    return clean_prompt(text)


def _tool_call(item: dict, p: dict, t) -> ToolCall:
    ity = item["type"]
    start = from_ms(p.get("started_at_ms")) or t
    dur = (p["completed_at_ms"] - p["started_at_ms"]) / 1000 \
        if p.get("completed_at_ms") and p.get("started_at_ms") else None
    if ity == "McpToolCall":
        name, server, cat = classify(item.get("tool") or "?", item.get("server") or "unknown")
        d = item.get("duration") or {}
        if d:
            dur = d.get("secs", 0) + d.get("nanos", 0) / 1e9
        result = item.get("result") or {}
        ok = item.get("status") == "completed" and not result.get("isError")
        content = result.get("content") or []
        call = ToolCall(time=start, name=name, server=server, category=cat, ok=ok, duration=dur,
                        summary=summarize_args(item.get("arguments")),
                        returned_image=any(isinstance(c, dict) and c.get("type") == "image" for c in content))
        if not ok:
            call.error = text_of(content) or text_of(item.get("error"))
        return call
    if ity == "CommandExecution":
        name, server, cat = classify("shell")
        parsed = item.get("parsed_cmd") or []
        cmd = parsed[0].get("cmd") if parsed and isinstance(parsed[0], dict) else None
        if not cmd and isinstance(item.get("command"), list) and item["command"]:
            cmd = item["command"][-1]
        ok = item.get("status") != "failed"
        return ToolCall(time=start, name=name, server=server, category=cat, ok=ok, duration=dur,
                        summary=summarize_args(cmd or ""), error="" if ok else text_of(item.get("aggregated_output")))
    if ity == "ImageView":
        name, server, cat = classify("view_image")
        return ToolCall(time=start, name=name, server=server, category=cat, ok=True, duration=dur,
                        returned_image=True, summary=summarize_args(item.get("path") or ""))
    if ity == "Extension":
        kind = item.get("kind") or "extension"
        act = item.get("action") or {}
        if kind == "web.search":
            if act.get("type") == "search":
                name, server, cat = classify("web.search")
                queries = [q for q in (act.get("queries") or [act.get("query") or item.get("query")]) if q]
                return ToolCall(time=start, name=name, server=server, category=cat, ok=True, duration=dur,
                                queries=queries, summary=summarize_args("; ".join(queries)))
            # Anything but a search opens or reads a page: open_page, findInPage, other.
            url = act.get("url")
            if not url:
                first = next((r for r in item.get("results") or [] if isinstance(r, dict) and r.get("url")), None)
                url = first["url"] if first else None
            return ToolCall(time=start, name=f"web.{act.get('type') or 'open_page'}", category="web_fetch",
                            ok=True, duration=dur, url=url,
                            summary=summarize_args(act.get("pattern") or url or ""))
        name, server, cat = classify(kind)
        return ToolCall(time=start, name=name, server=server, category=cat, ok=True, duration=dur,
                        summary=summarize_args(act))
    if ity == "FileChange":
        name, server, cat = classify("apply_patch")
        changes = item.get("changes")
        if isinstance(changes, dict):
            files = list(changes)
        else:
            files = [c.get("path") for c in changes or [] if isinstance(c, dict) and c.get("path")]
        ok = item.get("status") not in ("failed", "declined")
        return ToolCall(time=start, name=name, server=server, category=cat, ok=ok, duration=dur,
                        summary=summarize_args(", ".join(str(f) for f in files)))
    # CollabAgentToolCall
    name, server, cat = classify(item.get("tool") or "spawn_agent")
    return ToolCall(time=start, name=name, server=server, category="subagent",
                    ok=item.get("status") != "failed", duration=dur, summary=summarize_args(item.get("prompt") or ""))

