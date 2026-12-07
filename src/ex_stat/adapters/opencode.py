"""OpenCode 2.x.

Everything is in one live SQLite database (WAL mode), opened read-only. Three tables are
read and no others: session_v2, session_message, session_part. The same file also holds
`credential` and `account` tables; nothing here may ever query them.

Things that are easy to get wrong:
- In code mode the `execute` tool is a wrapper. The real calls are listed in
  state.metadata.toolCalls and share the cell's start and finish time.
- The totals on session_v2 include background compaction requests that are not messages
  in the conversation. The difference is reported as overhead, not as conversation tokens.
- OpenCode 1.x used different tables (session / message / part). It is not supported.
"""
from __future__ import annotations

import contextlib
import json
import sqlite3
from pathlib import Path

from .. import paths
from ..categories import CODE_CELL, classify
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
from ..util import clean_prompt, from_ms, secs, summarize_args, text_of
from .base import Adapter, count

TABLES = ("session_v2", "session_message", "session_part")      # the only tables ever read
OUTCOMES = {"succeeded": COMPLETED, "success": COMPLETED, "completed": COMPLETED,
            "interrupted": INTERRUPTED, "aborted": INTERRUPTED, "cancelled": INTERRUPTED,
            "canceled": INTERRUPTED}
NESTED_OK = ("completed", "success", None)


class OpenCodeAdapter(Adapter):
    name = "opencode"
    label = "OpenCode"

    def __init__(self, db: Path | None = None):
        self.db_path = Path(db) if db else paths.opencode_db()

    def available(self) -> bool:
        return self.db_path.is_file()

    @contextlib.contextmanager
    def _open(self):
        """A read-only connection, closed on the way out (a `with` on the connection alone would not)."""
        # mode=ro, not immutable: the database is live and recent rows are still in the WAL.
        db = sqlite3.connect(self.db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        try:
            yield db
        finally:
            db.close()

    def problem(self) -> str | None:
        if not self.available():
            return None
        try:
            with self._open() as db:
                found = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
        except sqlite3.Error as e:
            return f"the OpenCode database could not be opened ({e})"
        if not set(TABLES) <= found:
            return ("this OpenCode database is from a version before 2.0, which stores chats "
                    "differently; ex-stat reads OpenCode 2.x")
        return None

    def _ids(self, db) -> list[str]:
        return [r[0] for r in db.execute("select id from session_v2")]

    def size(self, local_id: str) -> int:
        if self.problem():
            return 0
        try:
            with self._open() as db:
                sid = self.pick(local_id, self._ids(db))
                # Bytes of stored rows, so a database chat weighs the same as a log file of that size.
                n = db.execute(
                    "select (select coalesce(sum(length(data)), 0) from session_message where session_id=?) + "
                    "(select coalesce(sum(length(data)), 0) from session_part where session_id=?)",
                    (sid, sid)).fetchone()[0]
            return int(n)
        except (LookupError, sqlite3.Error):
            return 0

    # ------------------------------------------------------------------ discover
    def discover(self, since=None, limit=None):
        if not self.available() or self.problem():
            return []
        sql = ("select id, title, model, directory, time_created from session_v2 "
               "where parent_id is null")
        args: list = []
        if since:
            sql += " and time_created >= ?"
            args.append(int(since.timestamp() * 1000))
        sql += " order by time_created desc"
        out = []
        with self._open() as db:
            for sid, title, model, directory, created in db.execute(sql, args).fetchall():
                row = db.execute("select data from session_message where session_id=? and type='user' "
                                 "order by seq limit 1", (sid,)).fetchone()
                prompt = clean_prompt(_json(row[0]).get("text", "")) if row else ""
                if not prompt:
                    continue
                n = db.execute("select coalesce(sum(length(data)), 0) from session_message where session_id=?",
                               (sid,)).fetchone()[0]
                out.append(SessionInfo(id=self.full_id(sid), harness=self.name, model=_json(model).get("id"),
                                       started=from_ms(created), prompt=prompt, title=title,
                                       working_dir=directory, size=int(n)))
                if limit and len(out) >= limit:
                    break
        return out

    # ------------------------------------------------------------------ load
    def load(self, local_id: str) -> Session:
        problem = self.problem()
        if problem:
            raise LookupError(problem)
        with self._open() as db:
            sid = self.pick(local_id, self._ids(db))
            (title, model, version, directory, s_in, s_out, s_cr, s_cw) = db.execute(
                "select title, model, version, directory, tokens_input, tokens_output, tokens_cache_read, "
                "tokens_cache_write from session_v2 where id=?", (sid,)).fetchone()
            msgs = db.execute("select type, data, time_created from session_message where session_id=? "
                              "order by seq", (sid,)).fetchall()
            parts = db.execute("select type, data, time_created from session_part where session_id=? "
                               "order by time_created, message_id, ordinal", (sid,)).fetchall()
        model = _json(model)
        s = Session(harness=self.name, session_id=self.full_id(sid), title=title, working_dir=directory,
                    harness_version=f"OpenCode {version}" if version else None,
                    model_id=model.get("id"), provider=model.get("providerID"),
                    effort=model.get("variant") or "default",
                    # Compaction runs as a background request that is not a message: see overhead.
                    unrecorded_events=frozenset({COMPACTION, RETRY}))

        cur: Turn | None = None
        last_finish = None
        cost = 0.0
        for typ, data, created in msgs:
            j = _json(data)
            t = from_ms(created)
            if typ == "user":
                if cur and cur.end is None:
                    cur.end = t                     # a prompt queued while the model was still busy
                cur = Turn(start=t, prompt=clean_prompt(j.get("text", "")))
                s.turns.append(cur)
                last_finish = None
            elif typ == "idle":
                if cur:
                    cur.end = t
                    cur.end_reason = OUTCOMES.get(j.get("outcome"), UNKNOWN)
                    if last_finish == "length" and cur.end_reason != INTERRUPTED:
                        cur.end_reason = OUTPUT_LIMIT
            elif typ == "synthetic":
                if "output token limit" in j.get("text", ""):
                    s.events.append(Event(time=t, kind=OUTPUT_LIMIT_HIT, detail="response hit the output limit"))
            elif typ == "assistant":
                u = j.get("tokens") or {}
                c = u.get("cache") or {}
                tm = j.get("time") or {}
                s.requests.append(Request(
                    time=from_ms(tm.get("completed")) or t, input=u.get("input", 0) or 0,
                    cache_read=c.get("read", 0) or 0, cache_write=c.get("write", 0) or 0,
                    output=u.get("output", 0) or 0, reasoning=u.get("reasoning"),
                    duration=secs(from_ms(tm.get("created")), from_ms(tm.get("completed")))))
                cost += j.get("cost") or 0
                last_finish = j.get("finish") or last_finish
            elif typ != "system":                   # instructions the harness injected: not a prompt
                count(s.unparsed, f"message: {typ}")
        end = from_ms(msgs[-1][2]) if msgs else None
        for turn in s.turns:
            if turn.end is None:
                turn.end = end
        if s.requests and not any(q.reasoning for q in s.requests):
            for q in s.requests:
                q.reasoning = None                  # all zero: the provider did not report it

        for typ, data, _created in parts:
            if typ == "tool":
                self._tool(s, _json(data), data)
            elif typ not in ("reasoning", "text"):
                count(s.unparsed, f"part: {typ}")

        s.cost_usd = round(cost, 6) if cost else None
        parsed = sum(q.input + q.output + q.cache_read + q.cache_write for q in s.requests)
        overhead = (s_in + s_out + s_cr + s_cw) - parsed
        if overhead > 0:
            s.overhead_tokens = overhead
        elif overhead < 0:
            s.notes.append(f"OpenCode's own session total is {-overhead:,} tokens lower than the sum of "
                           "its messages.")
        return s

    def _tool(self, s: Session, j: dict, raw: str) -> None:
        st = j.get("state") or {}
        tm = j.get("time") or {}
        start = from_ms(tm.get("ran") or tm.get("created"))
        done = from_ms(tm.get("completed"))
        dur = secs(start, done)
        failed = st.get("status") == "error"
        content = st.get("content") or []
        images = sum(1 for c in content if isinstance(c, dict) and c.get("type") == "file"
                     and str(c.get("mime", "")).startswith("image/"))
        if "does not support image input" in raw:
            images = 0                              # the image was produced but never reached the model
        inp = st.get("input") or {}
        if j.get("name") != "execute":
            name, server, cat = classify(j.get("name") or "?")
            call = ToolCall(time=start, name=name, server=server, category=cat, ok=not failed, duration=dur,
                            returned_image=images > 0, summary=summarize_args(inp),
                            error=text_of(st.get("error") or content) if failed else "")
            if isinstance(inp, dict):
                if cat == "web_search" and isinstance(inp.get("query"), str):
                    call.queries = [inp["query"]]
                if isinstance(inp.get("url"), str):
                    call.url = inp["url"]
            s.tool_calls.append(call)
            return
        nested = (st.get("metadata") or {}).get("toolCalls") or []
        if not nested:
            s.tool_calls.append(ToolCall(
                time=start, name="code cell (no tool call)", category=CODE_CELL, ok=not failed, duration=dur,
                summary=summarize_args(inp.get("code") if isinstance(inp, dict) else inp),
                error=text_of(st.get("error") or content) if failed else ""))
            return
        # The cell's time belongs to the cell. With one call inside it is that call's time;
        # with several it cannot be split, so it is kept as a span instead.
        if len(nested) > 1 and start and done:
            s.tool_spans.append((start, done))
        for n in nested:
            raw_name = str(n.get("tool") or "?")
            server, _, tool = raw_name.partition(".")
            name, server, cat = classify(tool, server) if tool else classify(raw_name)
            ok = n.get("status") in NESTED_OK
            args = n.get("input") or {}
            seen = ok and images > 0             # which call in the cell made the image is not logged
            images -= seen
            call = ToolCall(time=start, name=name, server=server, category=cat, ok=ok,
                            duration=dur if len(nested) == 1 else None, returned_image=seen,
                            summary=summarize_args(args), error="" if ok else text_of(n.get("error") or ""))
            if isinstance(args, dict):
                if cat == "web_search" and isinstance(args.get("query"), str):
                    call.queries = [args["query"]]
                if isinstance(args.get("url"), str):
                    call.url = args["url"]
            s.tool_calls.append(call)


def _json(text) -> dict:
    try:
        v = json.loads(text) if text else {}
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}
