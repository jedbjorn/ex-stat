"""Kimi desktop (kimi-code runtime, wire protocol 1.5).

Sessions: <kimi dir>/daimon-share/daimon/runtime/kimi-code/home/sessions/<wd>/<conv>/
    state.json                  id, working folder, created time, conversation key
    agents/main/wire.jsonl      the event log
Titles: <kimi dir>/kimi-agent/conversation-titles.json, keyed by conversation key.

Only those three file names are ever opened. Token and key files sit elsewhere under the
same application folder and are never read.

Things that are easy to get wrong:
- Beside each conversation folder is a `ctitle-*` folder: a separate little session that
  asks the model for a title. Its tokens are overhead, not conversation.
- Tool calls are `context.append_loop_event` records (tool.call / tool.result), paired by
  toolCallId. `interaction.*` records repeat some of them for the desktop app; ignored.
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import paths
from ..categories import classify
from ..model import (
    COMPACTION,
    COMPLETED,
    INTERRUPTED,
    OUTPUT_LIMIT,
    OUTPUT_LIMIT_HIT,
    RETRY,
    UNKNOWN,
    Event,
    Request,
    Session,
    SessionInfo,
    ToolCall,
    Turn,
)
from ..util import clean_prompt, from_ms, read_jsonl, summarize_args, text_of
from .base import Adapter, count

IGNORED = {
    "environment.set_binding", "changeNotifier.snapshot", "permission.set_mode", "tools.set_active_tools",
    "tools.register_user_tool", "mcp.tools_discovered", "context.append_message", "tools.settled",
    "tool_select.initialized", "llm.tools_snapshot", "daimon.conversation.inlineUi.versions",
    "prompt.completed", "tools.update_store", "interaction.request", "interaction.resolved",
    "full_compaction.begin", "tools.unregister_user_tool", "mcp.server_status", "tool_select.tools_changed",
    "permission.record_approval_result",
}
IGNORED_PREFIXES = ("token_counting.", "file_history.")
LOOP_IGNORED = {"step.begin", "content.part"}
REASONS = {"completed": COMPLETED, "interrupted": INTERRUPTED, "cancelled": INTERRUPTED,
           "canceled": INTERRUPTED, "aborted": INTERRUPTED, "max_tokens": OUTPUT_LIMIT, "length": OUTPUT_LIMIT}
LIMIT_FINISH = ("max_tokens", "length")
HEAD_LINES = 400


class KimiAdapter(Adapter):
    name = "kimi"
    label = "Kimi"

    def __init__(self, root: Path | None = None, sessions: Path | None = None, titles: Path | None = None):
        root = Path(root) if root else paths.kimi_dir()
        self.sessions = Path(sessions) if sessions else (
            root / "daimon-share" / "daimon" / "runtime" / "kimi-code" / "home" / "sessions")
        self.titles_file = Path(titles) if titles else root / "kimi-agent" / "conversation-titles.json"

    def available(self) -> bool:
        return self.sessions.is_dir()

    def _folders(self) -> dict[str, Path]:
        """Conversation id -> its folder. Title-generation sessions are left out."""
        out = {}
        if self.available():
            for wire in self.sessions.glob("*/*/agents/main/wire.jsonl"):
                folder = wire.parents[2]
                if not folder.name.startswith("ctitle-"):
                    out[folder.name] = folder
        return out

    def _titles(self) -> dict[str, str]:
        try:
            data = json.loads(self.titles_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}

    def size(self, local_id: str) -> int:
        try:
            folders = self._folders()
            return (folders[self.pick(local_id, list(folders))] / "agents" / "main" / "wire.jsonl").stat().st_size
        except (LookupError, OSError):
            return 0

    # ------------------------------------------------------------------ discover
    def discover(self, since=None, limit=None):
        rows = []
        for cid, folder in self._folders().items():
            state = _state(folder)
            created = from_ms(state.get("createdAt"))
            if created is None:
                try:
                    created = from_ms((folder / "agents" / "main" / "wire.jsonl").stat().st_mtime * 1000)
                except OSError:
                    continue
            if since and created < since:
                continue
            rows.append((created, cid, folder, state))
        rows.sort(key=lambda r: r[0], reverse=True)
        titles = self._titles()
        out = []
        for created, cid, folder, state in rows:
            wire = folder / "agents" / "main" / "wire.jsonl"
            info = SessionInfo(id=self.full_id(cid), harness=self.name, started=created,
                               working_dir=state.get("cwd"), size=wire.stat().st_size,
                               title=titles.get((state.get("custom") or {}).get("conversationKey")))
            for n, r in enumerate(read_jsonl(wire)):
                if n > HEAD_LINES or (info.prompt and info.model):
                    break
                if r.get("type") == "profile.bind":
                    info.model = info.model or r.get("modelAlias")
                elif r.get("type") == "turn.prompt" and not info.prompt:
                    info.prompt = _prompt(r)
                    info.started = from_ms(r.get("time")) or info.started
            if not info.prompt:
                continue
            out.append(info)
            if limit and len(out) >= limit:
                break
        return out

    # ------------------------------------------------------------------ load
    def load(self, local_id: str) -> Session:
        folders = self._folders()
        cid = self.pick(local_id, list(folders))
        folder = folders[cid]
        state = _state(folder)
        key = (state.get("custom") or {}).get("conversationKey")
        s = Session(harness=self.name, session_id=self.full_id(cid), provider="moonshot",
                    working_dir=state.get("cwd"), title=self._titles().get(key) if key else None,
                    unrecorded_events=frozenset({RETRY}))
        cur: Turn | None = None
        calls: dict[str, ToolCall] = {}
        last_time = None
        compaction_detail = ""
        for r in read_jsonl(folder / "agents" / "main" / "wire.jsonl", s.unparsed):
            ty = r.get("type") or "?"
            t = from_ms(r.get("time")) if isinstance(r.get("time"), (int, float)) else None
            last_time = t or last_time
            if ty == "metadata":
                s.harness_version = f"Kimi desktop (wire protocol {r.get('protocol_version')})"
            elif ty == "profile.bind":
                s.model_id = r.get("modelAlias") or s.model_id
                s.effort = r.get("thinkingEffort") or s.effort
            elif ty == "config.update":
                s.effort = r.get("thinkingEffort") or s.effort
            elif ty == "turn.prompt":
                if cur and cur.end is None:
                    cur.end = t
                origin = (r.get("origin") or {}).get("kind")
                cur = Turn(start=t, prompt=_prompt(r), origin="user" if origin in (None, "user") else "auto")
                s.turns.append(cur)
            elif ty == "turn.ended":
                if cur:
                    cur.end = t
                    cur.end_reason = REASONS.get(r.get("reason"), UNKNOWN)
            elif ty == "usage.record":
                u = r.get("usage") or {}
                s.requests.append(Request(
                    time=t, input=u.get("inputOther", 0) or 0, cache_read=u.get("inputCacheRead", 0) or 0,
                    cache_write=u.get("inputCacheCreation", 0) or 0, output=u.get("output", 0) or 0))
            elif ty == "context.apply_compaction":
                before, after = r.get("tokensBefore"), r.get("tokensAfter")
                if isinstance(before, int) and isinstance(after, int):
                    compaction_detail = f"{before:,} to {after:,} tokens"
            elif ty == "full_compaction.complete":
                s.events.append(Event(time=t, kind=COMPACTION, detail=compaction_detail))
                compaction_detail = ""
            elif ty == "context.append_loop_event":
                self._loop_event(s, r.get("event") or {}, t, calls)
            elif ty in IGNORED or ty.startswith(IGNORED_PREFIXES):
                pass
            else:
                count(s.unparsed, ty)
        for turn in s.turns:
            if turn.end is None:
                turn.end = last_time
        others = [p.name for p in (folder / "agents").iterdir() if p.is_dir() and p.name != "main"] \
            if (folder / "agents").is_dir() else []
        if others:
            s.notes.append(f"{len(others)} sub-agent log(s) in this Kimi session were not read "
                           f"({', '.join(sorted(others)[:4])}); their tokens and tool calls are not counted.")
        overhead = _title_session_tokens(folder, key)
        if overhead:
            s.overhead_tokens = overhead
        return s

    def _loop_event(self, s: Session, e: dict, t, calls: dict[str, ToolCall]) -> None:
        ety = e.get("type")
        if ety == "tool.call":
            name, server, cat = classify(e.get("name") or "?")
            args = e.get("args") or {}
            call = ToolCall(time=t, name=name, server=server, category=cat, ok=None, summary=summarize_args(args))
            if isinstance(args, dict):
                if cat == "web_search" and isinstance(args.get("query"), str):
                    call.queries = [args["query"]]
                if isinstance(args.get("url"), str):
                    call.url = args["url"]
            calls[e.get("toolCallId")] = call
            s.tool_calls.append(call)
        elif ety == "tool.result":
            call = calls.get(e.get("toolCallId"))
            if call is None:
                return
            res = e.get("result") or {}
            call.ok = not (res.get("isError") or res.get("error"))
            if isinstance(res.get("durationMs"), (int, float)):
                call.duration = res["durationMs"] / 1000
            out = res.get("output")
            call.returned_image = isinstance(out, list) and any(
                isinstance(o, dict) and o.get("type") == "image_url" for o in out)
            if not call.ok:
                call.error = text_of(res.get("error") or out)
        elif ety == "step.end":
            first, stream = e.get("llmFirstTokenLatencyMs"), e.get("llmStreamDurationMs")
            if isinstance(first, (int, float)) and isinstance(stream, (int, float)):
                for q in reversed(s.requests):          # the request this step just finished
                    if q.duration is None:
                        q.duration = round((first + stream) / 1000, 3)
                    break
            if e.get("finishReason") in LIMIT_FINISH or e.get("rawFinishReason") in LIMIT_FINISH:
                s.events.append(Event(time=t, kind=OUTPUT_LIMIT_HIT, detail="response hit the output limit"))
        elif ety not in LOOP_IGNORED:
            count(s.unparsed, f"loop event: {ety}")


def _state(folder: Path) -> dict:
    try:
        data = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _prompt(r: dict) -> str:
    return clean_prompt(" ".join(p.get("text", "") for p in r.get("input") or [] if isinstance(p, dict)))


def _title_session_tokens(folder: Path, key: str | None) -> int:
    """Tokens spent by the sibling session that only generated this conversation's title."""
    if not key:
        return 0
    total = 0
    for sibling in folder.parent.glob("ctitle-*"):
        if (_state(sibling).get("custom") or {}).get("runId") != key:
            continue
        wire = sibling / "agents" / "main" / "wire.jsonl"
        if not wire.is_file():
            continue
        for r in read_jsonl(wire):
            if r.get("type") == "usage.record":
                u = r.get("usage") or {}
                total += sum(u.get(k, 0) or 0 for k in ("inputOther", "inputCacheRead", "inputCacheCreation", "output"))
    return total
