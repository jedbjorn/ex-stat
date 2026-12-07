"""Each adapter against a small synthetic session in the harness's real format."""
from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

import synth
from ex_stat.adapters.claude import ClaudeAdapter
from ex_stat.adapters.codex import CodexAdapter
from ex_stat.adapters.kimi import KimiAdapter
from ex_stat.adapters.opencode import OpenCodeAdapter
from ex_stat.model import AmbiguousSession, SessionNotFound

# Every file a test opens while RECORD is a list is appended to it.
RECORD: list | None = None


def _audit(event, args):
    if RECORD is not None and event in ("open", "sqlite3.connect") and args and isinstance(args[0], (str, bytes)):
        RECORD.append(str(args[0]))


sys.addaudithook(_audit)


def totals(session) -> dict:
    out = {k: sum(getattr(q, k) for q in session.requests) for k in ("input", "cache_read", "cache_write", "output")}
    reasoning = [q.reasoning for q in session.requests if q.reasoning is not None]
    if reasoning:
        out["reasoning"] = sum(reasoning)
    return out


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)


class Claude(Base):
    def load(self, **kw):
        return ClaudeAdapter(synth.claude(self.tmp, **kw)).load(synth.CLAUDE_ID)

    def test_identity(self):
        s = self.load()
        self.assertEqual(s.session_id, f"claude:{synth.CLAUDE_ID}")
        self.assertEqual(s.model_id, "claude-test-1")
        self.assertEqual(s.provider, "anthropic")
        self.assertEqual(s.effort, "high")
        self.assertEqual(s.harness_version, "Claude Code 2.1.334 (claude-desktop)")
        self.assertEqual(s.title, "Widget build")           # the last custom title wins
        self.assertEqual(s.working_dir, "C:\\Work\\Widgets")

    def test_usage_is_counted_once_per_message_not_per_line(self):
        s = self.load()
        self.assertEqual(len(s.requests), 5)                 # eight assistant lines, five messages
        self.assertEqual(totals(s), synth.CLAUDE_TOTALS)
        self.assertEqual(s.harness_totals["output"], synth.CLAUDE_TOTALS["output"])
        self.assertEqual(s.cost_usd, 0.4321)

    def test_background_requests_in_cost_state_become_overhead(self):
        s = self.load()
        self.assertIsNone(s.overhead_tokens)                  # totals agree exactly
        usage = {"claude-test-1": {"inputTokens": synth.CLAUDE_TOTALS["input"] + 40,
                                   "outputTokens": synth.CLAUDE_TOTALS["output"] + 2,
                                   "cacheReadInputTokens": synth.CLAUDE_TOTALS["cache_read"],
                                   "cacheCreationInputTokens": synth.CLAUDE_TOTALS["cache_write"]}}
        s = self.load(extra_rows=[{"type": "cost-state", "totalCostUSD": 0.5, "modelUsage": usage}])
        self.assertEqual(s.overhead_tokens, 42)
        self.assertEqual(totals(s), synth.CLAUDE_TOTALS)      # the conversation's own numbers are unchanged

    def test_request_duration_runs_from_the_api_request_to_the_last_line(self):
        s = self.load()
        self.assertEqual([q.duration for q in s.requests], [1.0, 1.0, 1.9, 2.9, 7.9])

    def test_turns(self):
        s = self.load()
        self.assertEqual([t.prompt for t in s.turns],
                         ["Can you connect to the widget MCP?", "Build the widget and check it."])
        self.assertEqual([t.end_reason for t in s.turns], ["completed", "completed"])
        self.assertEqual([(t.end - t.start).total_seconds() for t in s.turns], [3.3, 20.0])

    def test_tool_calls(self):
        s = self.load()
        got = [(c.server, c.name, c.category, c.ok, c.returned_image) for c in s.tool_calls]
        self.assertEqual(got, [
            ("widget", "get_session", "mcp", True, False),
            ("widget", "capture_view", "mcp", True, True),
            (None, "Bash", "shell", False, False),
            (None, "WebSearch", "web_search", True, False),
            (None, "update_plan", "planning", True, False),   # a harness-bundled MCP server
        ])
        bash = s.tool_calls[2]
        self.assertEqual(bash.summary, "widget --build")
        self.assertIn("no such widget", bash.error)
        self.assertEqual(bash.duration, 5.0)
        self.assertEqual(s.tool_calls[3].queries, ["widget build flags"])
        self.assertEqual(s.unparsed, {})

    def test_things_that_look_like_prompts_but_are_not(self):
        extra = [
            synth._c_user(90, "<command-name>/model</command-name>"),
            synth._c_user(91, "<local-command-stdout>ok</local-command-stdout>"),
            synth._c_user(92, "Wake up", isMeta=True),
            synth._c_user(93, "This session is being continued from a previous conversation.", isCompactSummary=True),
            {"type": "system", "subtype": "compact_boundary", "timestamp": synth.iso(93),
             "compactMetadata": {"trigger": "auto", "preTokens": 400000, "postTokens": 20000}},
            synth._c_user(100, "third prompt"),
            synth._c_assistant(101, "msg_9", None, [{"type": "tool_use", "id": "toolu_9", "name": "Read",
                                                     "input": {"file_path": "a.txt"}}], synth._c_usage(1, 0, 0, 1, 0)),
            synth._c_user(102, [{"type": "text", "text": "[Request interrupted by user for tool use]"}]),
            synth._c_user(200, "<task-notification>done</task-notification>",
                          origin={"kind": "task-notification"}, turnOrigin="task_notification"),
        ]
        s = self.load(extra_rows=extra)
        self.assertEqual([(t.prompt[:12], t.origin, t.end_reason) for t in s.turns[2:]],
                         [("third prompt", "user", "interrupted"), ("<task-notifi", "auto", "unknown")])
        self.assertEqual([e.kind for e in s.events], ["compaction"])
        self.assertIsNone(s.tool_calls[-1].ok)               # cut off: no result was ever logged

    def test_unknown_records_are_counted_not_dropped_silently(self):
        s = self.load(extra_rows=[{"type": "brand-new-record"}, {"type": "brand-new-record"},
                                  {"type": "system", "subtype": "new_subtype"}])
        self.assertEqual(s.unparsed, {"brand-new-record": 2, "system: new_subtype": 1})

    def test_bookkeeping_records_are_not_warnings(self):
        s = self.load(extra_rows=[{"type": "relocated", "relocatedCwd": "C:\\work", "sessionId": synth.CLAUDE_ID}])
        self.assertEqual(s.unparsed, {})

    def test_subagent_tokens_and_calls_are_included_and_marked(self):
        s = self.load(subagent=True)
        self.assertEqual(len(s.requests), 6)
        self.assertEqual(sum(q.subagent for q in s.requests), 1)
        sub = [c for c in s.tool_calls if c.subagent]
        self.assertEqual([(c.name, c.url) for c in sub], [("WebFetch", "https://example.com/widgets")])
        self.assertEqual(len(s.turns), 2)                    # a sub-agent's brief is not a prompt

    def test_discover(self):
        a = ClaudeAdapter(synth.claude(self.tmp))
        (info,) = a.discover()
        self.assertEqual(info.id, f"claude:{synth.CLAUDE_ID}")
        self.assertEqual(info.model, "claude-test-1")
        self.assertEqual(info.prompt, "Can you connect to the widget MCP?")
        self.assertEqual(info.started, synth.at(0))
        self.assertEqual(a.discover(since=synth.at(10**8)), [])

    def test_id_prefix(self):
        a = ClaudeAdapter(synth.claude(self.tmp))
        self.assertEqual(a.load("1111").session_id, f"claude:{synth.CLAUDE_ID}")
        with self.assertRaises(SessionNotFound):
            a.load("ffff")
        synth.write_jsonl(self.tmp / "projects" / "x" / "11112222-0000.jsonl", [])
        with self.assertRaises(AmbiguousSession):
            a.load("1111")

    def test_absent(self):
        a = ClaudeAdapter(self.tmp / "nowhere")
        self.assertFalse(a.available())
        self.assertEqual(a.discover(), [])


class Codex(Base):
    def load(self, **kw):
        return CodexAdapter(synth.codex(self.tmp, **kw)).load(synth.CODEX_ID)

    def test_identity(self):
        s = self.load()
        self.assertEqual((s.model_id, s.provider, s.effort), ("gpt-test-1", "openai", "high"))
        self.assertEqual(s.harness_version, "Codex Desktop 0.173.0")
        self.assertEqual(s.title, "Widget build")

    def test_cached_tokens_are_taken_out_of_input(self):
        s = self.load()
        self.assertEqual(totals(s), synth.CODEX_TOTALS)
        self.assertEqual(s.requests[0].input, 200)           # 1000 logged, 800 of them cached
        self.assertEqual({k: s.harness_totals[k] for k in ("input", "cache_read", "output")},
                         {k: synth.CODEX_TOTALS[k] for k in ("input", "cache_read", "output")})

    def test_turns(self):
        s = self.load()
        self.assertEqual([t.prompt for t in s.turns], ["Build the widget\nand check it.", "Now paint it."])
        self.assertEqual([t.end_reason for t in s.turns], ["completed", "interrupted"])
        self.assertEqual([(t.end - t.start).total_seconds() for t in s.turns], [11.9, 3.0])

    def test_real_calls_are_the_items_not_the_exec_cells(self):
        s = self.load()
        got = [(c.server, c.name, c.category, c.ok, c.returned_image) for c in s.tool_calls]
        self.assertEqual(got, [
            (None, "code cell (no tool call)", "code_cell", True, False),
            ("widget-server", "get_session", "mcp", True, False),     # widget_server, spelled one way
            ("widget-server", "capture_view", "mcp", True, True),
            (None, "shell", "shell", False, False),
            (None, "web.search", "web_search", True, False),
            (None, "view_image", "image_view", True, True),
        ])
        self.assertEqual(s.tool_calls[1].duration, 1.5)
        self.assertEqual(s.tool_calls[4].queries, ["widget flags", "widget docs"])
        self.assertEqual(s.tool_calls[3].summary, "widget --build")
        self.assertEqual(s.unparsed, {})

    def test_unknown_records(self):
        s = self.load(extra_rows=[synth._x(200, "event_msg", {"type": "something_new"}),
                                  synth._x_item(201, "t2", {"type": "HologramCall"}),
                                  synth._x(202, "compacted", {})])
        self.assertEqual(s.unparsed, {"event_msg: something_new": 1, "item: HologramCall": 1})
        self.assertEqual([e.kind for e in s.events], ["compaction"])

    def test_discover_lists_user_threads_only(self):
        (info,) = CodexAdapter(synth.codex(self.tmp)).discover()
        self.assertEqual(info.id, f"codex:{synth.CODEX_ID}")
        self.assertEqual((info.model, info.title), ("gpt-test-1", "Widget build"))
        self.assertEqual(info.prompt, "Build the widget\nand check it.")


class OpenCode(Base):
    def load(self, **kw):
        return OpenCodeAdapter(synth.opencode(self.tmp / "opencode.db", **kw)).load(synth.OPENCODE_ID)

    def test_identity(self):
        s = self.load()
        self.assertEqual((s.model_id, s.provider, s.effort), ("open-test-1", "testprov", "high"))
        self.assertEqual((s.harness_version, s.title), ("OpenCode 2.4.5", "Widget build"))

    def test_tokens_and_overhead(self):
        s = self.load()
        self.assertEqual(totals(s), synth.OPENCODE_TOTALS)   # reasoning is all zero: not reported
        self.assertTrue(all(q.reasoning is None for q in s.requests))
        self.assertEqual(s.overhead_tokens, synth.OPENCODE_OVERHEAD)
        self.assertAlmostEqual(s.cost_usd, 0.0123)
        self.assertEqual([q.duration for q in s.requests], [1.9, 9.9, 18.9])

    def test_turns_and_output_limit(self):
        s = self.load()
        self.assertEqual([t.end_reason for t in s.turns], ["completed", "completed"])
        self.assertEqual([(t.end - t.start).total_seconds() for t in s.turns], [3.0, 31.0])
        self.assertEqual([e.kind for e in s.events], ["output_limit"])

    def test_code_cells(self):
        s = self.load()
        got = [(c.server, c.name, c.category, c.ok, c.returned_image, c.duration) for c in s.tool_calls]
        self.assertEqual(got, [
            (None, "code cell (no tool call)", "code_cell", True, False, 0.5),
            ("widget", "get_session", "mcp", True, True, None),     # the cell's one image, on its first good call
            ("widget", "capture_view", "mcp", False, False, None),
            (None, "shell", "shell", False, False, 1.0),
            (None, "websearch", "web_search", True, False, 1.0),
        ])
        self.assertEqual(s.tool_spans, [(synth.at(62), synth.at(66))])   # the two-call cell's own time
        self.assertEqual(s.unparsed, {})

    def test_unknown_records(self):
        s = self.load(extra_messages=[("hologram", {})])
        self.assertEqual(s.unparsed, {"message: hologram": 1})

    def test_injected_instructions_are_not_prompts_or_warnings(self):
        s = self.load(extra_messages=[("system", {"metadata": {"notice": "instructions"}, "text": "Use the tools."})])
        self.assertEqual(s.unparsed, {})
        self.assertNotIn("Use the tools.", [t.prompt for t in s.turns])

    def test_credential_and_account_tables_are_never_touched(self):
        path = synth.opencode(self.tmp / "opencode.db")
        real = sqlite3.connect

        def guarded(*a, **kw):
            db = real(*a, **kw)

            def authorize(action, arg1, arg2, dbname, source):
                if arg1 in ("credential", "account"):
                    raise AssertionError(f"touched the {arg1} table")
                return sqlite3.SQLITE_OK
            db.set_authorizer(authorize)
            return db

        import ex_stat.adapters.opencode as mod
        mod.sqlite3.connect = guarded
        self.addCleanup(setattr, mod.sqlite3, "connect", real)
        a = OpenCodeAdapter(path)
        self.assertIsNone(a.problem())
        self.assertEqual(len(a.discover()), 1)                # the child session is not listed
        a.load(synth.OPENCODE_ID)
        self.assertGreater(a.size(synth.OPENCODE_ID), 0)

    def test_database_is_opened_read_only(self):
        path = synth.opencode(self.tmp / "opencode.db")
        with OpenCodeAdapter(path)._open() as db, self.assertRaises(sqlite3.OperationalError):
            db.execute("delete from session_v2")

    def test_older_database_is_reported_not_crashed_on(self):
        a = OpenCodeAdapter(synth.opencode_v1(self.tmp / "old.db"))
        self.assertTrue(a.available())
        self.assertIn("before 2.0", a.problem())
        self.assertEqual(a.discover(), [])


class Kimi(Base):
    def load(self, **kw):
        return KimiAdapter(synth.kimi(self.tmp, **kw)).load(synth.KIMI_ID)

    def test_identity(self):
        s = self.load()
        self.assertEqual((s.model_id, s.effort, s.title), ("kimi-test-1", "high", "Widget build"))
        self.assertEqual(s.harness_version, "Kimi desktop (wire protocol 1.5)")

    def test_tokens(self):
        s = self.load()
        self.assertEqual(totals(s), synth.KIMI_TOTALS)        # the compaction request is in the total
        self.assertEqual(s.overhead_tokens, synth.KIMI_TITLE_TOKENS)
        self.assertEqual(s.requests[0].duration, 1.9)
        self.assertIsNone(s.cost_usd)

    def test_turns_and_events(self):
        s = self.load()
        self.assertEqual([t.prompt for t in s.turns], ["can you connect?", "build it and check it"])
        self.assertEqual([t.end_reason for t in s.turns], ["completed", "completed"])
        self.assertEqual([(e.kind, e.detail) for e in s.events], [("compaction", "200,000 to 20,000 tokens")])

    def test_tool_calls(self):
        s = self.load()
        got = [(c.server, c.name, c.category, c.ok, c.returned_image, c.duration) for c in s.tool_calls]
        self.assertEqual(got, [
            ("widget", "get_session", "mcp", True, False, 1.0),
            ("widget", "capture_view", "mcp", True, True, 2.0),
            (None, "Bash", "shell", False, False, 1.0),
        ])
        self.assertEqual(s.unparsed, {})

    def test_unknown_records(self):
        s = self.load(extra_rows=[{"type": "hologram.begin"}, synth._k_loop(90, {"type": "hologram"})])
        self.assertEqual(s.unparsed, {"hologram.begin": 1, "loop event: hologram": 1})

    def test_bookkeeping_records_are_not_warnings(self):
        s = self.load(extra_rows=[{"type": t} for t in (
            "file_history.tracked", "file_history.checkpoint", "tool_select.tools_changed",
            "permission.record_approval_result")])
        self.assertEqual(s.unparsed, {})

    def test_discover_skips_title_sessions(self):
        (info,) = KimiAdapter(synth.kimi(self.tmp)).discover()
        self.assertEqual((info.id, info.model, info.title), (f"kimi:{synth.KIMI_ID}", "kimi-test-1", "Widget build"))
        self.assertEqual(info.prompt, "can you connect?")

    def test_only_the_three_known_files_are_ever_opened(self):
        global RECORD
        a = KimiAdapter(synth.kimi(self.tmp))
        RECORD = []
        try:
            a.discover()
            a.load(synth.KIMI_ID)
            a.size(synth.KIMI_ID)
        finally:
            opened, RECORD = RECORD, None
        mine = {Path(p).name for p in opened if str(self.tmp) in p}
        self.assertEqual(mine, {"wire.jsonl", "state.json", "conversation-titles.json"})


if __name__ == "__main__":
    unittest.main()
