"""The report pipeline and the command line, end to end on synthetic sessions."""
from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import synth
from ex_stat import cli, core


class Env(unittest.TestCase):
    """A machine with one synthetic session per harness."""

    extra_claude: tuple = ()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        env = {
            "EX_STAT_CLAUDE_DIR": str(synth.claude(self.tmp / "claude", extra_rows=list(self.extra_claude))),
            "EX_STAT_CODEX_DIR": str(synth.codex(self.tmp / "codex")),
            "EX_STAT_OPENCODE_DB": str(synth.opencode(self.tmp / "opencode" / "opencode.db")),
            "EX_STAT_KIMI_DIR": str(synth.kimi(self.tmp / "kimi")),
            "EX_STAT_REPORTS_DIR": str(self.tmp / "reports"),
        }
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        opener = mock.patch("webbrowser.open")
        self.browser = opener.start()
        self.addCleanup(opener.stop)
        self.ids = [f"claude:{synth.CLAUDE_ID}", f"codex:{synth.CODEX_ID}", f"opencode:{synth.OPENCODE_ID}",
                    f"kimi:{synth.KIMI_ID}"]

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(list(argv))
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()


class Listing(Env):
    def test_list_json(self):
        code, out, _ = self.run_cli("list", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual([(h["name"], h["found"], h["sessions"]) for h in data["harnesses"]],
                         [("claude", True, 1), ("codex", True, 1), ("opencode", True, 1), ("kimi", True, 1)])
        self.assertEqual(sorted(s["id"] for s in data["sessions"]), sorted(self.ids))
        first = data["sessions"][0]
        self.assertEqual(set(first), {"id", "harness", "harness_label", "model", "started", "prompt", "title",
                                      "working_dir", "size"})
        self.assertEqual(first["started"], "2026-01-10T10:00:00Z")

    def test_list_text_shows_time_model_and_prompt(self):
        code, out, _ = self.run_cli("list", "--harness", "claude")
        self.assertEqual(code, 0)
        self.assertIn(f"claude:{synth.CLAUDE_ID}", out)
        self.assertIn("· claude-test-1 · Can you connect to the widget MCP?", out)
        self.assertNotIn("Codex", out)

    def test_since(self):
        code, out, _ = self.run_cli("list", "--json", "--since", "2030-01-01")
        self.assertEqual((code, json.loads(out)["sessions"]), (0, []))

    def test_missing_harness_is_reported_not_an_error(self):
        os.environ["EX_STAT_CODEX_DIR"] = str(self.tmp / "nowhere")
        code, out, _ = self.run_cli("list", "--json")
        codex = next(h for h in json.loads(out)["harnesses"] if h["name"] == "codex")
        self.assertEqual((code, codex["found"], codex["sessions"]), (0, False, 0))

    def test_old_opencode_database(self):
        os.environ["EX_STAT_OPENCODE_DB"] = str(synth.opencode_v1(self.tmp / "old.db"))
        code, out, _ = self.run_cli("list")
        self.assertEqual(code, 0)
        self.assertIn("OpenCode: this OpenCode database is from a version before 2.0", out)

    def test_entry_text_is_truncated(self):
        text = core.entry_text(dict(started="2026-01-10T10:00:00Z", model="m", prompt="word " * 60))
        self.assertTrue(text.endswith("…"))
        self.assertLessEqual(len(text.split(" · ", 2)[2]), core.PREVIEW_CHARS)


class Report(Env):
    def test_writes_three_files_and_reports_their_paths(self):
        out_dir = self.tmp / "out"
        code, out, err = self.run_cli("report", *self.ids, "-o", str(out_dir), "--no-open", "--json")
        self.assertEqual(code, 0, err)
        result = json.loads(out)                              # stdout is JSON and nothing else
        self.assertEqual(result["html"], str(out_dir / "report.html"))
        self.assertEqual([s["ok"] for s in result["sessions"]], [True] * 4)
        self.assertEqual(result["warnings"], [])
        for name in ("report.html", "report.json", "report.csv"):
            self.assertTrue((out_dir / name).is_file())
        self.assertIn("Parsing chat 2 of 4 — Codex", err)     # progress goes to stderr
        self.assertIn("Building report", err)
        self.browser.assert_not_called()

    def test_report_json_holds_the_numbers(self):
        out_dir = self.tmp / "out"
        self.run_cli("report", *self.ids, "-o", str(out_dir), "--no-open")
        report = json.loads((out_dir / "report.json").read_text(encoding="utf-8"))
        self.assertEqual([m["identity"]["harness"] for m in report["sessions"]],
                         ["claude", "codex", "opencode", "kimi"])
        by = {m["identity"]["harness"]: m for m in report["sessions"]}
        self.assertEqual(by["codex"]["tokens"]["cache_read"], synth.CODEX_TOTALS["cache_read"])
        self.assertEqual(by["codex"]["tokens"]["reasoning"], 10)
        self.assertIsNone(by["kimi"]["tokens"]["reasoning"])               # not reported: null, never 0
        self.assertIsNone(by["kimi"]["tokens"]["cost_usd"])
        self.assertEqual(by["opencode"]["tokens"]["overhead_tokens"], synth.OPENCODE_OVERHEAD)
        self.assertEqual(len(by["claude"]["timeline"]), 5)
        self.assertEqual(report["failures"], [])

    def test_html(self):
        out_dir = self.tmp / "out"
        self.run_cli("report", *self.ids, "-o", str(out_dir), "--no-open")
        page = (out_dir / "report.html").read_text(encoding="utf-8")
        self.assertIn("not reported", page)
        for text in ("At a glance", "Prompts", "Timeline", "widget (MCP server)", "Build the widget and check it.",
                     "claude-test-1", "widget build flags"):
            self.assertIn(text, page)
        for external in ('src="http', 'href="http', "@import", "url(http"):
            self.assertNotIn(external, page)                  # self-contained
        self.assertIn("prefers-color-scheme:dark", page)

    def test_csv_has_one_row_per_chat_and_blank_for_not_reported(self):
        out_dir = self.tmp / "out"
        self.run_cli("report", *self.ids, "-o", str(out_dir), "--no-open")
        with open(out_dir / "report.csv", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 4)
        kimi = next(r for r in rows if r["harness"] == "kimi")
        self.assertEqual((kimi["tokens_reasoning"], kimi["cost_usd"]), ("", ""))
        self.assertEqual(kimi["tokens_output"], str(synth.KIMI_TOTALS["output"]))

    def test_default_folder_and_opening(self):
        code, out, _ = self.run_cli("report", self.ids[0])
        self.assertEqual(code, 0)
        html = Path(out.splitlines()[0])
        self.assertEqual(html.parent.parent, self.tmp / "reports")
        self.browser.assert_called_once_with(html.resolve().as_uri())

    def test_prefix_ids_and_duplicates(self):
        code, out, _ = self.run_cli("report", "claude:1111", "claude:1111", "--no-open", "--json",
                                    "-o", str(self.tmp / "o"))
        self.assertEqual((code, len(json.loads(out)["sessions"])), (0, 1))

    def test_progress_fractions_rise_to_one(self):
        seen = []
        core.build_report(self.ids, out_dir=self.tmp / "o", progress=lambda f, label: seen.append((f, label)))
        fractions = [f for f, _ in seen]
        self.assertEqual(fractions, sorted(fractions))
        self.assertEqual((fractions[0], fractions[-1]), (0, 1.0))
        self.assertEqual([label for _, label in seen][-2:], ["Building report", "Done"])


class ExitCodes(Env):
    def test_no_command_prints_help(self):
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("exit codes:", out)

    def test_bad_arguments(self):
        for argv in (["report"], ["list", "--harness", "nope"], ["list", "--since", "yesterday"],
                     ["list", "--limit", "0"], ["frobnicate"]):
            code, out, err = self.run_cli(*argv)
            self.assertEqual(code, 2, argv)
            self.assertEqual(out, "")
            self.assertTrue(err.strip())

    def test_session_not_found(self):
        for sid in ("claude:ffffffff", "nonsense", "kimi:conv-nope"):
            code, out, err = self.run_cli("report", sid, "--no-open", "--json")
            self.assertEqual((code, out), (3, ""), sid)
            self.assertIn("ex-stat:", err)

    def test_session_of_a_harness_that_is_not_there(self):
        os.environ["EX_STAT_CODEX_DIR"] = str(self.tmp / "nowhere")
        code, out, err = self.run_cli("report", self.ids[1], "--no-open", "--json")
        self.assertEqual((code, out), (3, ""))
        self.assertIn("Codex has no session data on this machine", err)

    def test_one_bad_id_stops_before_anything_is_written(self):
        code, _, _ = self.run_cli("report", self.ids[0], "codex:ffff", "--no-open", "-o", str(self.tmp / "o"))
        self.assertEqual(code, 3)
        self.assertFalse((self.tmp / "o").exists())


class Warnings(Env):
    extra_claude = ({"type": "brand-new-record"},)

    def test_unrecognised_records_give_exit_4_and_the_report_is_still_written(self):
        out_dir = self.tmp / "out"
        code, out, err = self.run_cli("report", self.ids[0], "-o", str(out_dir), "--no-open", "--json")
        self.assertEqual(code, 4)
        result = json.loads(out)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("brand-new-record", result["warnings"][0])
        self.assertIn("warning:", err)
        page = (out_dir / "report.html").read_text(encoding="utf-8")
        self.assertIn("Records ex-stat did not recognise", page)
        self.assertIn("1 warning", page)

    def test_a_chat_that_fails_to_parse_does_not_stop_the_others(self):
        with mock.patch("ex_stat.adapters.codex.CodexAdapter.load", side_effect=ValueError("boom")):
            code, out, _ = self.run_cli("report", self.ids[1], self.ids[2], "-o", str(self.tmp / "o"),
                                        "--no-open", "--json")
        self.assertEqual(code, 4)
        result = json.loads(out)
        self.assertEqual([s["ok"] for s in result["sessions"]], [False, True])
        self.assertIn("boom", result["sessions"][0]["error"])
        report = json.loads((self.tmp / "o" / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(len(report["sessions"]), 1)
        self.assertEqual(report["failures"][0]["id"], self.ids[1])
        self.assertIn("Chats that could not be parsed", (self.tmp / "o" / "report.html").read_text(encoding="utf-8"))

    def test_nothing_parsed_is_a_failure(self):
        with mock.patch("ex_stat.adapters.codex.CodexAdapter.load", side_effect=ValueError("boom")):
            code, out, err = self.run_cli("report", self.ids[1], "--no-open", "--json")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("none of the chats could be parsed", err)


if __name__ == "__main__":
    unittest.main()
