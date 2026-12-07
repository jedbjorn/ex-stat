"""Claude Code / Claude desktop.

Sessions: <claude dir>/projects/<folder-slug>/<session-id>.jsonl, one JSON record per line.
Sub-agent transcripts sit beside a session in <session-id>/subagents/agent-*.jsonl.

Things that are easy to get wrong:
- An assistant message is written once per content block, every line carrying the same
  message id and usage. Usage is counted once per message id.
- The `cost-state` record holds the harness's own running totals; it is the cross-check.
  It also counts background requests that never appear as messages (titles, compaction
  summaries), so it can be higher than the conversation: that difference is overhead.
- A `user` record is not always a person: tool results, slash commands, interruption
  markers, compaction summaries and background-task notices all arrive as `user`.
"""
from __future__ import annotations

import collections
import datetime as dt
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
    SessionNotFound,
    ToolCall,
    Turn,
)
from ..util import clean_prompt, from_iso, read_jsonl, secs, summarize_args, text_of
from .base import Adapter, count

# Record types that carry nothing ex-stat reports. Listed so that a type nobody has seen
# before stands out as unparsed instead of being silently skipped.
IGNORED = {
    "queue-operation", "attachment", "data-flow-records", "last-prompt", "agent-name",
    "file-history-snapshot", "file-history-delta", "atis-latch", "api-request-shape",
    "api-request-blob", "api-request-route", "tools-used", "session-owner", "derived-from",
    "pr-link", "mode", "permission-mode", "summary", "fork-context-ref", "relocated",
}
SYSTEM_IGNORED = {"stop_hook_summary", "turn_duration", "local_command", "informational"}
ASSISTANT_BLOCKS = {"thinking", "redacted_thinking", "text", "tool_use", "server_tool_use",
                    "web_search_tool_result", "web_fetch_tool_result", "code_execution_tool_result",
                    "tool_reference", "mcp_tool_use", "mcp_tool_result", "container_upload"}
USER_BLOCKS = {"text", "tool_result", "image", "document"}
# Text the harness itself puts in a `user` record. None of it is a prompt.
NOT_A_PROMPT = ("<command-name>", "<command-message>", "<local-command-stdout>",
                "<local-command-stderr>", "<local-command-caveat>", "<bash-input>", "<bash-stdout>",
                "<bash-stderr>", "<user-memory-input>")
INTERRUPT_MARK = "[Request interrupted by user"
STOP_REASONS = {"end_turn": COMPLETED, "stop_sequence": COMPLETED, "max_tokens": OUTPUT_LIMIT,
                "model_context_window_exceeded": OUTPUT_LIMIT}
HEAD_BYTES = 6_000_000      # how far into a file `discover` looks for the first prompt


class ClaudeAdapter(Adapter):
    name = "claude"
    label = "Claude"

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else paths.claude_dir()

    @property
    def projects(self) -> Path:
        return self.root / "projects"

    def available(self) -> bool:
        return self.projects.is_dir()

    def _files(self) -> list[Path]:
        if not self.available():
            return []
        return [p for p in self.projects.glob("*/*.jsonl") if p.is_file()]

    def _path(self, local_id: str) -> Path:
        files = {p.stem: p for p in self._files()}
        return files[self.pick(local_id, list(files))]

    def size(self, local_id: str) -> int:
        try:
            p = self._path(local_id)
        except LookupError:
            return 0
        return p.stat().st_size + sum(s.stat().st_size for s in _subagent_files(p))

    # ------------------------------------------------------------------ discover
    def discover(self, since=None, limit=None):
        files = []
        for p in self._files():
            try:
                st = p.stat()
            except OSError:
                continue
            modified = dt.datetime.fromtimestamp(st.st_mtime, dt.UTC)
            if since and modified < since:
                continue        # a chat started after `since` was necessarily written after it
            files.append((st.st_mtime, st.st_size, p))
        files.sort(reverse=True)
        out = []
        for _mtime, size, p in files:
            info = self._head(p, size)
            if info is None or (since and info.started and info.started < since):
                continue
            out.append(info)
            if limit and len(out) >= limit:
                break
        out.sort(key=lambda i: i.started or dt.datetime.min.replace(tzinfo=dt.UTC), reverse=True)
        return out

    def _head(self, path: Path, size: int) -> SessionInfo | None:
        """First prompt, model and start time, reading no further than needed."""
        info = SessionInfo(id=self.full_id(path.stem), harness=self.name, size=size)
        seen = 0
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                seen += len(line)
                if '"type":"user"' in line or '"type":"assistant"' in line or '"type": "user"' in line \
                        or '"type": "assistant"' in line:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    kind = r.get("type")
                    if kind == "assistant" and not info.model:
                        model = (r.get("message") or {}).get("model")
                        if model and model != "<synthetic>":
                            info.model = model
                    elif kind == "user" and not info.prompt:
                        text = _prompt_text(r)
                        if text and not _is_auto(r):
                            info.prompt = text
                            info.started = from_iso(r.get("timestamp"))
                            info.working_dir = r.get("cwd")
                elif "-title\"" in line and not info.title:       # only if it comes this early in the file
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if r.get("type") in ("custom-title", "ai-title"):
                        info.title = r.get("customTitle") or r.get("aiTitle") or r.get("title")
                if (info.prompt and info.model) or seen > HEAD_BYTES:
                    break
        return info if info.prompt else None

    # ------------------------------------------------------------------ load
    def load(self, local_id: str) -> Session:
        try:
            path = self._path(local_id)
        except KeyError as e:        # pragma: no cover - pick() raises first
            raise SessionNotFound(str(e)) from e
        s = Session(harness=self.name, session_id=self.full_id(path.stem), provider="anthropic")
        main = _Parse(s, subagent=False)
        main.run(path)
        for sub in _subagent_files(path):
            _Parse(s, subagent=True).run(sub)
        s.requests.sort(key=lambda q: (q.time is None, q.time))
        s.tool_calls.sort(key=lambda c: (c.time is None, c.time))
        if main.cost_state:
            s.cost_usd = _number(main.cost_state.get("totalCostUSD"))
            s.harness_totals = _cost_state_totals(main.cost_state)
            # cost-state also counts requests that are not messages in the transcript (writing the
            # title, summarising for compaction). When it is higher on every count, that is overhead.
            extra = {k: s.harness_totals[k] - sum(getattr(q, k) for q in s.requests)
                     for k in ("input", "cache_read", "cache_write", "output")}
            if all(v >= 0 for v in extra.values()) and any(extra.values()):
                s.overhead_tokens = sum(extra.values())
                s.harness_totals["includes_overhead"] = True
        return s


def _subagent_files(session_file: Path) -> list[Path]:
    folder = session_file.with_suffix("") / "subagents"
    return sorted(folder.glob("*.jsonl")) if folder.is_dir() else []


def _number(v):
    return v if isinstance(v, (int, float)) else None


def _cost_state_totals(cs: dict) -> dict:
    tot = dict(input=0, cache_read=0, cache_write=0, output=0, reasoning=0)
    for u in (cs.get("modelUsage") or {}).values():
        tot["input"] += u.get("inputTokens", 0)
        tot["cache_read"] += u.get("cacheReadInputTokens", 0)
        tot["cache_write"] += u.get("cacheCreationInputTokens", 0)
        tot["output"] += u.get("outputTokens", 0)
        tot["reasoning"] += u.get("thinkingTokens", 0)
    tot["source"] = "Claude's cost-state record"
    return tot


def _prompt_text(r: dict) -> str:
    """The text of a `user` record if a prompt could be in it, else ''."""
    if r.get("isMeta") or r.get("isCompactSummary") or r.get("isSidechain"):
        return ""
    content = (r.get("message") or {}).get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        if any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
            return ""
        text = " ".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
    else:
        return ""
    text = clean_prompt(text)
    if not text or text.startswith(NOT_A_PROMPT) or text.startswith(INTERRUPT_MARK):
        return ""
    return text


def _is_auto(r: dict) -> bool:
    """True when the harness, not a person, wrote this prompt (a background task finished)."""
    origin = r.get("origin")
    kind = origin.get("kind") if isinstance(origin, dict) else None
    return kind not in (None, "human") or r.get("turnOrigin") == "task_notification"


class _Parse:
    """One pass over one transcript file. Sub-agent files add requests and tool calls only."""

    def __init__(self, session: Session, subagent: bool):
        self.s = session
        self.sub = subagent
        self.cur: Turn | None = None
        self.last_stop: str | None = None
        self.limit_msg: str | None = None          # message already counted as an output-limit hit
        self.by_msg: dict[str, dict] = {}          # message id -> usage, time, request ref
        self.api_requests: dict[str, dt.datetime] = {}
        self.calls: dict[str, ToolCall] = {}
        self.efforts: collections.Counter = collections.Counter()
        self.cost_state: dict | None = None

    def run(self, path: Path) -> None:
        s = self.s
        for r in read_jsonl(path, s.unparsed):
            kind = r.get("type")
            t = from_iso(r.get("timestamp"))
            if kind == "assistant":
                self.assistant(r, t)
            elif kind == "user":
                self.user(r, t)
            elif kind == "api-request":
                if r.get("id") and t:
                    self.api_requests[r["id"]] = t
                effort = ((r.get("params") or {}).get("output_config") or {}).get("effort")
                if effort:
                    self.efforts[effort] += 1
            elif kind == "cost-state":
                self.cost_state = r
            elif kind in ("custom-title", "ai-title"):
                title = r.get("customTitle") or r.get("aiTitle") or r.get("title")
                if title and not self.sub and (kind == "custom-title" or not s.title):
                    s.title = title
            elif kind == "system":
                self.system(r, t)
            elif kind in IGNORED:
                pass
            else:
                count(s.unparsed, str(kind))
            if not self.sub and not s.harness_version and r.get("version"):
                entry = r.get("entrypoint")
                s.harness_version = f"Claude Code {r['version']}" + (f" ({entry})" if entry else "")
            if not self.sub and not s.working_dir and r.get("cwd"):
                s.working_dir = r["cwd"]
        self.finish()

    # -------------------------------------------------------------- records
    def assistant(self, r: dict, t) -> None:
        s = self.s
        m = r.get("message") or {}
        model = m.get("model")
        if model == "<synthetic>" or r.get("isApiErrorMessage"):
            return                                   # the harness's own error text, not a request
        if model and not self.sub:
            s.model_id = s.model_id or model
        if r.get("effort"):
            self.efforts[r["effort"]] += 1
        mid = m.get("id") or r.get("uuid")
        # Every line of a message repeats its usage; the last line has the final numbers.
        self.by_msg[mid] = dict(usage=m.get("usage") or {}, time=t, ref=r.get("requestRef"))
        stop = m.get("stop_reason")
        for c in m.get("content") or []:
            ctype = c.get("type")
            if ctype == "tool_use":
                name, server, cat = classify(c.get("name") or "?")
                args = c.get("input") or {}
                call = ToolCall(time=t, name=name, server=server, category=cat, ok=None,
                                summary=summarize_args(args), subagent=self.sub)
                if isinstance(args, dict):
                    if isinstance(args.get("query"), str) and cat == "web_search":
                        call.queries = [args["query"]]
                    if isinstance(args.get("url"), str):
                        call.url = args["url"]
                self.calls[c.get("id")] = call
                s.tool_calls.append(call)
            elif ctype == "server_tool_use":
                name, server, cat = classify(c.get("name") or "?")
                args = c.get("input") or {}
                call = ToolCall(time=t, name=name, server=server, category=cat, ok=True,
                                summary=summarize_args(args), subagent=self.sub)
                if isinstance(args, dict) and isinstance(args.get("query"), str):
                    call.queries = [args["query"]]
                if isinstance(args, dict) and isinstance(args.get("url"), str):
                    call.url = args["url"]
                s.tool_calls.append(call)
            elif ctype not in ASSISTANT_BLOCKS:
                count(s.unparsed, f"assistant block: {ctype}")
        if self.sub:
            return
        if stop == "max_tokens" and self.limit_msg != mid:
            self.limit_msg = mid
            s.events.append(Event(time=t, kind=OUTPUT_LIMIT_HIT, detail="response hit the output limit"))
        if self.cur:
            self.cur.end = t or self.cur.end
            if stop:
                self.last_stop = stop

    def user(self, r: dict, t) -> None:
        s = self.s
        content = (r.get("message") or {}).get("content")
        had_result = False
        if isinstance(content, list):
            for c in content:
                if not isinstance(c, dict):
                    continue
                ctype = c.get("type")
                if ctype == "tool_result":
                    had_result = True
                    call = self.calls.get(c.get("tool_use_id"))
                    if call is None:
                        continue
                    call.ok = not c.get("is_error")
                    call.duration = secs(call.time, t)
                    body = c.get("content")
                    if isinstance(body, list) and any(isinstance(x, dict) and x.get("type") == "image" for x in body):
                        call.returned_image = True
                    if not call.ok:
                        call.error = text_of(body)
                elif ctype not in USER_BLOCKS:
                    count(s.unparsed, f"user block: {ctype}")
        if self.sub:
            return
        if had_result:
            if self.cur:
                self.cur.end = t or self.cur.end
            return
        if r.get("isCompactSummary"):
            return                                   # counted from its compact_boundary record
        raw = content if isinstance(content, str) else " ".join(
            c.get("text", "") for c in content or [] if isinstance(c, dict) and c.get("type") == "text")
        if raw.strip().startswith(INTERRUPT_MARK):
            if self.cur:
                self.cur.end_reason = INTERRUPTED
                self.cur.end = t or self.cur.end
            return
        text = _prompt_text(r)
        if not text or t is None:
            return
        self.close_turn()
        self.cur = Turn(start=t, end=t, prompt=text, origin="auto" if _is_auto(r) else "user")
        s.turns.append(self.cur)

    def system(self, r: dict, t) -> None:
        sub = r.get("subtype")
        if self.sub:
            return
        if sub == "compact_boundary":
            meta = r.get("compactMetadata") or {}
            pre, post = meta.get("preTokens"), meta.get("postTokens")
            detail = f"{meta.get('trigger') or 'compaction'}: {pre:,} to {post:,} tokens" \
                if isinstance(pre, int) and isinstance(post, int) else str(meta.get("trigger") or "")
            self.s.events.append(Event(time=t, kind=COMPACTION, detail=detail))
        elif sub == "api_error":
            err = r.get("error") or {}
            self.s.events.append(Event(time=t, kind=RETRY, detail=str(err.get("formatted") or err.get("status") or "")))
        elif sub not in SYSTEM_IGNORED:
            count(self.s.unparsed, f"system: {sub}")

    # -------------------------------------------------------------- wrap up
    def close_turn(self) -> None:
        if self.cur and self.cur.end_reason == UNKNOWN:
            self.cur.end_reason = STOP_REASONS.get(self.last_stop or "", UNKNOWN)
        self.last_stop = None

    def finish(self) -> None:
        s = self.s
        if not self.sub:
            self.close_turn()
            if self.efforts:
                s.effort = self.efforts.most_common(1)[0][0]
        for u in self.by_msg.values():
            usage = u["usage"]
            details = usage.get("output_tokens_details") or {}
            started = self.api_requests.get(u["ref"]) if u["ref"] else None
            s.requests.append(Request(
                time=u["time"],
                input=usage.get("input_tokens", 0) or 0,
                cache_read=usage.get("cache_read_input_tokens", 0) or 0,
                cache_write=usage.get("cache_creation_input_tokens", 0) or 0,
                output=usage.get("output_tokens", 0) or 0,
                reasoning=details.get("thinking_tokens") if "thinking_tokens" in details else None,
                duration=secs(started, u["time"]),
                subagent=self.sub,
            ))
