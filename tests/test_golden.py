"""Golden tests: the seven Eiffel Tower benchmark sessions and their known-good numbers.

The session logs are real chats and are not in this repository. Point EX_STAT_GOLDEN_DIR at
a copy of the benchmark's `source/eiffel-tower/chats` folder to run these; without it they
are skipped.

    chats/claude/<project>/<session>.jsonl
    chats/codex/sessions/...           chats/codex/session_index.jsonl
    chats/opencode/opencode-sessions.db
    chats/kimi/sessions/<wd>/<conv>/   chats/kimi/kimi-agent/conversation-titles.json

Two independent totals are checked on top of the fixed numbers: Claude's cost-state record
and Codex's running thread total must equal what the adapters add up.
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path

from ex_stat import metrics
from ex_stat.adapters.claude import ClaudeAdapter
from ex_stat.adapters.codex import CodexAdapter
from ex_stat.adapters.kimi import KimiAdapter
from ex_stat.adapters.opencode import OpenCodeAdapter

GOLDEN = os.environ.get("EX_STAT_GOLDEN_DIR")

# Each run is found by its harness and model: the ids of the real chats stay out of the repository.
#        harness,
#        (input, cache read, cache write, output, reasoning), requests, (calls, failed), prompts, images, extras
RUNS = {
    "deepseek": ("opencode", (268201, 14137974, 0, 169512, None), 89, (97, 12), 2, 17,
                 dict(overhead=586, cost=0.1844, compactions=None, model="deepseek-v4.1-flash:1017", active=647.7)),
    "kimi-k3-1-pro": ("kimi", (305115, 5477867, 0, 69166, None), 61, (74, 18), 2, 11,
                      dict(overhead=735, compactions=1, searches=4, pages=1, model="k3d1-agent", active=2140.1)),
    "gpt-sol": ("codex", (120139, 6990336, 0, 34419, 12707), 77, (65, 4), 2, 11,
                dict(searches=4, queries=9, pages=2, model="gpt-6.2-sol", checked=True)),
    "haiku": ("claude", (56, 3302081, 155134, 36023, 19889), 28, (27, 6), 3, 3,
              dict(cost=0.3119, model="claude-haiku-5-5", active=209.0, checked=True)),
    "opus": ("claude", (86, 8351430, 288843, 94611, 47685), 43, (50, 9), 2, 5,
             dict(cost=9.4299, model="claude-opus-5", active=1315.3, checked=True)),
    "qwen4-35b": ("opencode", (263108, 4921626, 0, 134284, None), 45, (48, 7), 2, 6,
                  dict(overhead=164799, compactions=None, model="qwen4-35b-a3b-gguf", active=3636.4)),
    "inkling2-mini": ("opencode", (752423, 5859005, 0, 82263, None), 64, (62, 16), 3, 1,
                      dict(overhead=169212, compactions=None, searches=5, queries=5, model="inkling-2-mini", active=2877.0)),
}


@unittest.skipUnless(GOLDEN, "set EX_STAT_GOLDEN_DIR to the Eiffel Tower chats folder to run the golden tests")
class Golden(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        chats = Path(GOLDEN)

        class CopiedClaude(ClaudeAdapter):          # the copy has no projects/ level
            @property
            def projects(self):
                return chats / "claude"

        cls.adapters = dict(
            claude=CopiedClaude(chats),
            codex=CodexAdapter(chats / "codex"),
            opencode=OpenCodeAdapter(chats / "opencode" / "opencode-sessions.db"),
            kimi=KimiAdapter(sessions=chats / "kimi" / "sessions",
                             titles=chats / "kimi" / "kimi-agent" / "conversation-titles.json"),
        )

    def test_known_good_numbers(self):
        for slug, (harness, tok, requests, calls, prompts, images, extra) in RUNS.items():
            with self.subTest(run=slug):
                m = metrics.compute(self.adapters[harness].load(self.session_of(harness, extra["model"], requests)))
                t = m["tokens"]
                self.assertEqual((t["input"], t["cache_read"], t["cache_write"], t["output"], t["reasoning"]), tok)
                self.assertEqual(m["time"]["requests"], requests)
                self.assertEqual((m["tools"]["calls"], m["tools"]["failed"]), calls)
                self.assertEqual(m["outcome"]["prompts"], prompts)
                self.assertEqual(m["outcome"]["completed"], prompts)
                self.assertEqual(m["visual"]["images"], images)
                self.assertEqual(m["identity"]["model_id"], extra["model"])
                self.assertEqual(t["overhead_tokens"], extra.get("overhead"))
                self.assertEqual(t["compactions"], extra.get("compactions", 0))
                self.assertEqual(m["web"]["searches"], extra.get("searches", 0))
                self.assertEqual(m["web"]["pages_opened"], extra.get("pages", 0))
                if "queries" in extra:
                    self.assertEqual(len(m["web"]["queries"]), extra["queries"])
                if "cost" in extra:
                    self.assertAlmostEqual(t["cost_usd"], extra["cost"], places=4)
                else:
                    self.assertIsNone(t["cost_usd"])
                if "active" in extra:
                    self.assertAlmostEqual(m["time"]["active_seconds"], extra["active"], delta=0.11)
                self.assertEqual(m["unparsed"], {})
                self.assertEqual(m["warnings"], [])
                if extra.get("checked"):
                    self.assertTrue(m["cross_check"]["matches"], m["cross_check"])
                else:
                    self.assertIsNone(m["cross_check"])

    def session_of(self, harness, model, requests):
        """The id of the one chat this harness ran with this model and this many requests."""
        adapter = self.adapters[harness]
        ids = [i.id.partition(":")[2] for i in adapter.discover()]
        ids = [i for i in ids if (m := metrics.compute(adapter.load(i)))["identity"]["model_id"] == model
               and m["time"]["requests"] == requests]
        self.assertEqual(len(ids), 1, f"{harness} chats run with {model}")
        return ids[0]

    def test_listing(self):
        found = {h: [i.id for i in a.discover()] for h, a in self.adapters.items()}
        self.assertEqual({h: len(ids) for h, ids in found.items()}, dict(claude=2, codex=1, opencode=4, kimi=2))
        for _slug, (harness, _tok, requests, *_rest, extra) in RUNS.items():
            self.assertTrue(self.session_of(harness, extra["model"], requests))


if __name__ == "__main__":
    unittest.main()
