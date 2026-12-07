"""The picker's server: listing, the parse job, the heartbeat, the single-instance lock."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import synth
from ex_stat import skill
from ex_stat.ui import app as ui
from ex_stat.ui import page


class Machine(unittest.TestCase):
    """A machine with one synthetic session per harness, and a picker server on it."""

    timeout = 600.0

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        env = {
            "EX_STAT_CLAUDE_DIR": str(synth.claude(self.tmp / "claude")),
            "EX_STAT_CODEX_DIR": str(synth.codex(self.tmp / "codex")),
            "EX_STAT_OPENCODE_DB": str(synth.opencode(self.tmp / "opencode" / "opencode.db")),
            "EX_STAT_KIMI_DIR": str(synth.kimi(self.tmp / "kimi")),
            "EX_STAT_REPORTS_DIR": str(self.tmp / "reports"),
            "XDG_STATE_HOME": str(self.tmp / "state"), "LOCALAPPDATA": str(self.tmp / "state"),
            "XDG_CONFIG_HOME": str(self.tmp / "config"),
        }
        for p in (mock.patch.dict(os.environ, env), mock.patch("webbrowser.open"),
                  mock.patch("webbrowser.open_new_tab", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        import webbrowser
        self.opened = webbrowser.open_new_tab
        self.app = ui.App(timeout=self.timeout)
        self.thread = threading.Thread(target=self.app.serve, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        self.ids = [f"claude:{synth.CLAUDE_ID}", f"codex:{synth.CODEX_ID}", f"opencode:{synth.OPENCODE_ID}",
                    f"kimi:{synth.KIMI_ID}"]

    def stop(self):
        self.app.stop()
        self.thread.join(5)

    def call(self, path, body=None, token=True, host=None):
        headers = {}
        if token:
            headers[ui.TOKEN_HEADER] = self.app.token
        if host:
            headers["Host"] = host
        data = json.dumps(body).encode() if body is not None else None
        if data:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(f"http://127.0.0.1:{self.app.port}{path}", data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def json(self, path, body=None):
        code, raw = self.call(path, body)
        return code, json.loads(raw)

    def wait_for_job(self):
        for _ in range(200):
            _, job = self.json("/api/job")
            if job["state"] != "running":
                return job
            time.sleep(0.02)
        self.fail("the parse job did not finish")


class Picker(Machine):
    def test_page_needs_the_token(self):
        self.assertEqual(self.call("/", token=False)[0], 403)
        self.assertEqual(self.call("/?t=wrong", token=False)[0], 403)
        code, body = self.call(f"/?t={self.app.token}", token=False)
        self.assertEqual(code, 200)
        self.assertIn(b"<title>ex-stat</title>", body)
        self.assertIn(json.dumps(self.app.token).encode(), body)

    def test_api_needs_the_token_and_the_right_host(self):
        self.assertEqual(self.call("/api/sessions", token=False)[0], 403)
        self.assertEqual(self.call("/api/heartbeat", {}, token=False)[0], 403)
        self.assertEqual(self.call("/api/sessions", host="evil.example:80")[0], 403)     # DNS rebinding
        self.assertEqual(self.call("/api/sessions", host=f"localhost:{self.app.port}")[0], 200)
        self.assertEqual(self.call("/nope")[0], 404)

    def test_sessions(self):
        code, data = self.json("/api/sessions")
        self.assertEqual(code, 200)
        self.assertEqual([h["name"] for h in data["harnesses"] if h["found"]], ["claude", "codex", "opencode", "kimi"])
        self.assertEqual(sorted(s["id"] for s in data["sessions"]), sorted(self.ids))
        claude = next(s for s in data["sessions"] if s["harness"] == "claude")
        self.assertTrue(claude["text"].endswith("· claude-test-1 · Can you connect to the widget MCP?"))

    def test_parse_job_runs_to_the_end_and_opens_the_report(self):
        self.json("/api/sessions")
        code, started = self.json("/api/parse", {"ids": self.ids})
        self.assertEqual((code, started["state"], started["chats"]), (202, "running", 4))
        job = self.wait_for_job()
        self.assertEqual((job["state"], job["fraction"], job["label"]), ("done", 1.0, "Done"))
        result = job["result"]
        self.assertTrue(Path(result["html"]).is_file())
        self.assertTrue(Path(result["json"]).is_file())
        self.assertEqual(Path(result["folder"]).parent, self.tmp / "reports")
        self.assertTrue(result["opened"])
        self.opened.assert_called_once_with(Path(result["html"]).resolve().as_uri())
        self.assertEqual(self.json("/api/open", {})[1], {"opened": True})
        self.assertEqual(self.opened.call_count, 2)

    def test_progress_labels_name_the_harness_and_model(self):
        self.json("/api/sessions")
        seen = []
        real = ui.core.build_report

        def spy(ids, progress=None, labels=None, **kw):
            return real(ids, progress=lambda f, label: (seen.append(label), progress(f, label)), labels=labels, **kw)

        with mock.patch.object(ui.core, "build_report", spy):
            self.json("/api/parse", {"ids": self.ids})
            self.wait_for_job()
        self.assertEqual(seen[1], "Parsing chat 2 of 4 — Codex · gpt-test-1")
        self.assertEqual(seen[-2:], ["Building report", "Done"])

    def test_bad_requests(self):
        self.assertEqual(self.json("/api/parse", {"ids": []})[0], 400)
        self.assertEqual(self.json("/api/parse", {})[0], 400)
        self.assertEqual(self.json("/api/open", {})[0], 404)
        self.json("/api/parse", {"ids": ["claude:does-not-exist"]})
        job = self.wait_for_job()
        self.assertEqual(job["state"], "failed")
        self.assertIn("no Claude session matches", job["error"])

    def test_one_job_at_a_time(self):
        gate = threading.Event()
        real = ui.core.build_report

        def slow(*a, **kw):
            gate.wait(5)
            return real(*a, **kw)

        with mock.patch.object(ui.core, "build_report", slow):
            self.assertEqual(self.json("/api/parse", {"ids": self.ids[:1]})[0], 202)
            self.assertEqual(self.json("/api/parse", {"ids": self.ids[:1]})[0], 409)
            gate.set()
            self.assertEqual(self.wait_for_job()["state"], "done")

    def test_a_chat_that_fails_is_listed_and_the_job_still_finishes(self):
        with mock.patch("ex_stat.adapters.codex.CodexAdapter.load", side_effect=ValueError("boom")):
            self.json("/api/parse", {"ids": self.ids[:2]})
            job = self.wait_for_job()
        self.assertEqual(job["state"], "done")
        self.assertEqual([s["ok"] for s in job["result"]["sessions"]], [True, False])
        self.assertIn("boom", job["result"]["warnings"][0])


class AutoClose(Machine):
    # Short enough to test, long enough that a busy CI runner stalling for a few
    # tenths of a second between two requests does not close the server mid-test.
    timeout = 1.0

    def setUp(self):
        for p in (mock.patch.object(ui, "WATCHDOG_TICK_SECONDS", 0.05),
                  mock.patch.object(ui, "HEARTBEAT_INTERVAL_SECONDS", 0.4)):
            p.start()
            self.addCleanup(p.stop)
        super().setUp()

    def test_exits_when_the_page_goes_silent(self):
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def test_heartbeats_keep_it_alive(self):
        for _ in range(18):
            self.assertEqual(self.json("/api/heartbeat", {})[0], 200)
            time.sleep(0.1)
        self.assertTrue(self.thread.is_alive())               # 1.8s on a 1.0s timeout
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def test_never_exits_while_a_job_is_running(self):
        gate = threading.Event()
        real = ui.core.build_report

        def slow(*a, **kw):
            gate.wait(5)
            return real(*a, **kw)

        with mock.patch.object(ui.core, "build_report", slow):
            self.json("/api/parse", {"ids": self.ids[:1]})
            time.sleep(1.8)                                   # well past the timeout, no heartbeat
            self.assertTrue(self.thread.is_alive())
            gate.set()
            self.assertEqual(self.wait_for_job()["state"], "done")
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())


class SingleInstance(Machine):
    def test_second_launch_reopens_the_first(self):
        self.assertIsNone(ui.running_instance())              # no lock file yet
        ui.write_lock(self.app)
        self.assertEqual(ui.running_instance(), self.app.url)
        import webbrowser
        with mock.patch.object(ui, "App") as second, mock.patch.object(ui, "say"):
            self.assertEqual(ui.run(), 0)
        second.assert_not_called()                            # no second server
        webbrowser.open.assert_called_once_with(self.app.url)

    def test_stale_lock_is_ignored(self):
        ui.lock_path().parent.mkdir(parents=True, exist_ok=True)
        ui.lock_path().write_text(json.dumps(dict(pid=1, port=9, token="x")), encoding="utf-8")
        self.assertIsNone(ui.running_instance())
        ui.lock_path().write_text("not json", encoding="utf-8")
        self.assertIsNone(ui.running_instance())

    def test_lock_is_removed_only_by_its_owner(self):
        ui.write_lock(self.app)
        other = mock.Mock(token="someone-else")
        ui.remove_lock(other)
        self.assertTrue(ui.lock_path().exists())
        ui.remove_lock(self.app)
        self.assertFalse(ui.lock_path().exists())


class Page(unittest.TestCase):
    def test_self_contained(self):
        html = page.render("tok\"en", "1.2.3", 15)
        self.assertIn('TOKEN="tok\\"en"', html)
        self.assertIn("BEAT=15*1000", html)
        self.assertIn("ex-stat 1.2.3", html)
        for external in ('src="http', 'href="http', "@import"):
            self.assertNotIn(external, html)


class Skill(Machine):
    def test_install_for_harnesses_that_are_there(self):
        (self.tmp / "kimi" / "daimon-share" / "daimon" / "runtime" / "kimi-code" / "home").mkdir(
            parents=True, exist_ok=True)
        result = skill.install()
        self.assertEqual([r["harness"] for r in result["installed"]], ["claude", "codex", "kimi"])
        self.assertEqual([r["harness"] for r in result["skipped"]], ["opencode"])     # no ~/.config/opencode here
        path = Path(result["installed"][0]["path"])
        self.assertEqual(path, self.tmp / "claude" / "skills" / "ex-stat" / "SKILL.md")
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nname: ex-stat\ndescription: "))
        for must in ("ex-stat list --json", "ex-stat report", "report.json", "warnings", "model and start time"):
            self.assertIn(must, text)

    def test_install_one_target(self):
        result = skill.install("codex")
        self.assertEqual([r["harness"] for r in result["installed"]], ["codex"])
        self.assertEqual(result["skipped"], [])


if __name__ == "__main__":
    unittest.main()
