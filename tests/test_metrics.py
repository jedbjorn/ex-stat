"""The numbers derived from a normalized Session."""
from __future__ import annotations

import datetime as dt
import tempfile
import unittest
from pathlib import Path

import synth
from ex_stat import metrics
from ex_stat.adapters.claude import ClaudeAdapter
from ex_stat.adapters.codex import CodexAdapter
from ex_stat.adapters.kimi import KimiAdapter
from ex_stat.adapters.opencode import OpenCodeAdapter
from ex_stat.model import Event, Request, Session, ToolCall, Turn


def t(seconds: float) -> dt.datetime:
    return synth.at(seconds)


def session(**kw) -> Session:
    return Session(harness="claude", session_id="claude:x", **kw)


class Time(unittest.TestCase):
    def test_idle_time_between_prompts_is_not_counted(self):
        s = session(turns=[Turn(t(0), t(10), "a", "completed"), Turn(t(1000), t(1030), "b", "completed")],
                    tool_calls=[ToolCall(t(1005), "Bash", category="shell", duration=4)],
                    requests=[Request(t(9), output=100), Request(t(1029), output=260)])
        m = metrics.compute(s)
        self.assertEqual(m["time"]["active_seconds"], 40)
        self.assertEqual(m["time"]["longest_turn_seconds"], 30)
        self.assertEqual(m["time"]["tool_seconds"], 4)
        self.assertEqual(m["time"]["model_seconds"], 36)
        self.assertEqual(m["time"]["first_tool_call_seconds"], 15)       # 10s of turn one + 5s into turn two
        self.assertEqual(m["time"]["seconds_per_request"], 18)
        self.assertEqual(m["time"]["output_tokens_per_second"], 10)

    def test_overlapping_tool_calls_are_counted_once(self):
        s = session(turns=[Turn(t(0), t(100), "a")],
                    tool_calls=[ToolCall(t(10), "a", duration=20), ToolCall(t(10), "b", duration=30),
                                ToolCall(t(60), "c", duration=5), ToolCall(t(70), "d", duration=None)],
                    tool_spans=[(t(62), t(70))])
        self.assertEqual(metrics.compute(s)["time"]["tool_seconds"], 30 + 10)

    def test_subagent_calls_do_not_add_tool_time(self):
        s = session(turns=[Turn(t(0), t(100), "a")],
                    tool_calls=[ToolCall(t(10), "Agent", category="subagent", duration=50),
                                ToolCall(t(20), "Read", category="file_read", duration=80, subagent=True)])
        self.assertEqual(metrics.compute(s)["time"]["tool_seconds"], 50)

    def test_empty_session(self):
        m = metrics.compute(session())
        self.assertEqual(m["time"]["active_seconds"], 0)
        self.assertIsNone(m["time"]["output_tokens_per_second"])
        self.assertIsNone(m["tokens"]["largest_request"])
        self.assertIsNone(m["visual"]["first_image_seconds"])


class Tokens(unittest.TestCase):
    def test_not_reported_stays_none(self):
        s = session(requests=[Request(t(1), input=10, cache_read=90, output=5)])
        m = metrics.compute(s)
        self.assertIsNone(m["tokens"]["reasoning"])
        self.assertIsNone(m["tokens"]["cost_usd"])
        self.assertIsNone(m["tokens"]["overhead_tokens"])
        self.assertEqual(m["tokens"]["total"], 105)
        self.assertEqual(m["tokens"]["largest_request"], 100)
        self.assertEqual(set(m["not_reported"]), {"reasoning tokens", "cost", "time per model request",
                                                  "effort setting"})

    def test_cross_check(self):
        s = session(requests=[Request(t(1), input=10, output=5)],
                    harness_totals=dict(input=10, cache_read=0, cache_write=0, output=5, source="x"))
        self.assertTrue(metrics.compute(s)["cross_check"]["matches"])
        s.harness_totals["output"] = 9
        c = metrics.compute(s)["cross_check"]
        self.assertFalse(c["matches"])
        self.assertEqual(c["difference"], {"output": -4})

    def test_cross_check_with_overhead(self):
        s = session(requests=[Request(t(1), input=10, output=5)],
                    harness_totals=dict(input=12, cache_read=0, cache_write=0, output=9, source="x",
                                        includes_overhead=True))
        c = metrics.compute(s)["cross_check"]
        self.assertEqual((c["matches"], c["overhead_tokens"], c["difference"]), (True, 6, {}))
        s.harness_totals["input"] = 8                        # lower than parsed: that is not overhead
        c = metrics.compute(s)["cross_check"]
        self.assertEqual((c["matches"], c["difference"]), (False, {"input": 2, "output": -4}))


class Tools(unittest.TestCase):
    def calls(self):
        ok = [True, False, False, None, False, True, False]
        return [ToolCall(t(i), "run", server="widget" if i < 5 else None, category="mcp" if i < 5 else "shell", ok=o)
                for i, o in enumerate(ok)]

    def test_grouping_and_failure_run(self):
        m = metrics.compute(session(turns=[Turn(t(0), t(10), "a")], tool_calls=self.calls()))["tools"]
        self.assertEqual((m["calls"], m["failed"], m["no_result"]), (7, 4, 1))
        self.assertEqual(m["longest_failure_run"], 3)        # a call with no result does not break the run
        self.assertEqual([(b["server"], b["calls"], b["failed"]) for b in m["servers"]], [("widget", 5, 3)])
        self.assertEqual([(b["category"], b["calls"], b["failed"]) for b in m["categories"]], [("shell", 2, 1)])

    def test_visual_and_web(self):
        calls = [ToolCall(t(1), "a"), ToolCall(t(2), "shot", returned_image=True, summary="front"),
                 ToolCall(t(3), "b"), ToolCall(t(4), "search", category="web_search", queries=["q1", "q2"]),
                 ToolCall(t(5), "shot", returned_image=True), ToolCall(t(6), "open", category="web_fetch", url="http://x")]
        m = metrics.compute(session(turns=[Turn(t(0), t(10), "a")], tool_calls=calls))
        v = m["visual"]
        self.assertEqual((v["images"], v["first_image_seconds"]), (2, 2))
        self.assertEqual((v["calls_before_first"], v["calls_after_first"], v["calls_after_last"]), (1, 4, 1))
        w = m["web"]
        self.assertEqual((w["searches"], w["queries"], w["pages"], w["first_lookup_seconds"]),
                         (1, ["q1", "q2"], ["http://x"], 4))

    def test_outcome(self):
        s = session(turns=[Turn(t(0), t(1), "a", "completed"), Turn(t(2), t(3), "b", "interrupted"),
                           Turn(t(4), t(5), "c", "output_limit"), Turn(t(6), t(7), "", "unknown", origin="auto")],
                    events=[Event(t(4.5), "output_limit"), Event(t(1), "compaction"), Event(t(2), "retry")])
        m = metrics.compute(s)
        o = m["outcome"]
        self.assertEqual((o["prompts"], o["follow_ups"], o["automatic_turns"]), (4, 3, 1))
        self.assertEqual((o["completed"], o["interrupted"], o["output_limit"], o["unknown"]), (1, 1, 1, 1))
        self.assertEqual((o["output_limit_hits"], o["retries"], m["tokens"]["compactions"]), (1, 1, 1))

    def test_an_event_the_harness_never_logs_is_not_reported_rather_than_zero(self):
        s = session(turns=[Turn(t(0), t(1), "a", "completed")], unrecorded_events=frozenset({"retry", "compaction"}))
        m = metrics.compute(s)
        self.assertIsNone(m["outcome"]["retries"])
        self.assertIsNone(m["tokens"]["compactions"])
        self.assertEqual(m["outcome"]["output_limit_hits"], 0)            # logged by this harness: none happened
        self.assertIn("requests retried after an error", m["not_reported"])
        self.assertIn("context compactions", m["not_reported"])
        self.assertNotIn("output-limit hits", m["not_reported"])


class FromAdapters(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_claude(self):
        m = metrics.compute(ClaudeAdapter(synth.claude(self.tmp)).load(synth.CLAUDE_ID))
        self.assertEqual(m["time"]["active_seconds"], 23.3)
        self.assertEqual(m["time"]["tool_seconds"], 1 + 5 + 2 + 0.5)     # the two parallel calls: 62s to 67s
        self.assertEqual(m["tokens"]["total"], sum(v for k, v in synth.CLAUDE_TOTALS.items() if k != "reasoning"))
        self.assertTrue(m["cross_check"]["matches"])
        self.assertEqual(m["not_reported"], [])
        self.assertEqual(m["warnings"], [])
        self.assertEqual(m["visual"]["first_image_seconds"], 3.3 + 2)

    def test_opencode_cell_time_counts_once(self):
        m = metrics.compute(OpenCodeAdapter(synth.opencode(self.tmp / "o.db")).load(synth.OPENCODE_ID))
        self.assertEqual(m["time"]["tool_seconds"], 0.5 + 4 + 1 + 1)
        self.assertIn("reasoning tokens", m["not_reported"])
        self.assertEqual(m["outcome"]["output_limit_hits"], 1)

    def test_each_harness_says_which_events_it_never_logs(self):
        def events(m):
            return m["tokens"]["compactions"], m["outcome"]["output_limit_hits"], m["outcome"]["retries"]

        def none_of(m):
            return [v is None for v in events(m)]

        claude = metrics.compute(ClaudeAdapter(synth.claude(self.tmp / "c")).load(synth.CLAUDE_ID))
        codex = metrics.compute(CodexAdapter(synth.codex(self.tmp / "x")).load(synth.CODEX_ID))
        opencode = metrics.compute(OpenCodeAdapter(synth.opencode(self.tmp / "o.db")).load(synth.OPENCODE_ID))
        kimi = metrics.compute(KimiAdapter(synth.kimi(self.tmp / "k")).load(synth.KIMI_ID))
        self.assertEqual(none_of(claude), [False, False, False])
        self.assertEqual(none_of(codex), [False, True, True])
        self.assertEqual(none_of(opencode), [True, False, True])
        self.assertEqual(none_of(kimi), [False, False, True])
        self.assertEqual(kimi["tokens"]["compactions"], 1)
        self.assertIn("context compactions", opencode["not_reported"])
        self.assertIn("output-limit hits", codex["not_reported"])
        for m in (codex, opencode, kimi):
            self.assertIn("requests retried after an error", m["not_reported"])


if __name__ == "__main__":
    unittest.main()
