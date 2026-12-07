"""The picker: a small local server and one page in the default browser.

A thin layer over core.list_sessions and core.build_report. No GUI toolkit.

- Listens on 127.0.0.1 only, on a random free port. Every request must carry the token
  that was put in the page's address when the browser was opened.
- Parsing runs as a background job; the page polls it.
- The page sends a heartbeat every 15 seconds. When none has arrived for
  HEARTBEAT_TIMEOUT_SECONDS the app exits, unless a parse job is running.
- A second launch finds the first through a lock file and re-opens its page.
"""
from __future__ import annotations

import contextlib
import json
import os
import secrets
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import __version__, core, paths
from ..model import AmbiguousSession, SessionNotFound
from . import page

# How long the app stays up after the picker page was last heard from. Browsers slow the
# timers of background tabs to as little as once a minute, so this must stay well above that.
HEARTBEAT_TIMEOUT_SECONDS = 300
HEARTBEAT_INTERVAL_SECONDS = 15     # how often the page reports in
WATCHDOG_TICK_SECONDS = 1.0
SLEEP_GAP_SECONDS = 10.0            # a watchdog tick this late means the machine was asleep
LIST_LIMIT = 30
MAX_BODY = 1_000_000
TOKEN_HEADER = "X-Ex-Stat-Token"    # noqa: S105 - a header name


class Job:
    """One parse run. Read and written under App.lock."""

    def __init__(self, ids: list[str]):
        self.ids = ids
        self.state = "running"          # running, done, failed
        self.fraction = 0.0
        self.label = "Starting"
        self.result: dict | None = None
        self.error: str | None = None

    def as_dict(self) -> dict:
        return dict(state=self.state, fraction=round(self.fraction, 4), label=self.label, result=self.result,
                    error=self.error, chats=len(self.ids))


class App:
    def __init__(self, timeout: float = HEARTBEAT_TIMEOUT_SECONDS, open_reports: bool = True):
        self.timeout = timeout
        self.open_reports = open_reports
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.job: Job | None = None
        self.labels: dict[str, str] = {}
        self.last_heartbeat = time.monotonic()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self))
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.stopped = threading.Event()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={self.token}"

    # ------------------------------------------------------------------ lifecycle
    def serve(self) -> None:
        """Run until the page has been silent for too long. Blocks."""
        watchdog = threading.Thread(target=self._watch, name="ex-stat-watchdog", daemon=True)
        watchdog.start()
        try:
            self.server.serve_forever(poll_interval=0.2)
        finally:
            self.stopped.set()
            self.server.server_close()

    def stop(self) -> None:
        self.stopped.set()
        threading.Thread(target=self.server.shutdown, daemon=True).start()

    def heartbeat(self) -> None:
        with self.lock:
            self.last_heartbeat = time.monotonic()

    def _watch(self) -> None:
        previous = time.monotonic()
        while not self.stopped.wait(WATCHDOG_TICK_SECONDS):
            now = time.monotonic()
            with self.lock:
                gap = now - previous
                if gap > SLEEP_GAP_SECONDS:
                    self.last_heartbeat += gap      # asleep, not gone: a sleeping laptop sends nothing
                busy = self.job is not None and self.job.state == "running"
                if busy:
                    self.last_heartbeat = max(self.last_heartbeat, now - self.timeout + HEARTBEAT_INTERVAL_SECONDS)
                silent = now - self.last_heartbeat
            previous = now
            if not busy and silent > self.timeout:
                log(f"no heartbeat for {silent:.0f}s: closing")
                self.stop()
                return

    # ------------------------------------------------------------------ actions
    def sessions(self, limit: int) -> dict:
        data = core.list_sessions(limit=limit)
        for s in data["sessions"]:
            s["text"] = core.entry_text(s)
        with self.lock:
            self.labels.update({s["id"]: f'{s["harness_label"]} · {s["model"] or "unknown model"}'
                                for s in data["sessions"]})
        data["limit"] = limit
        return data

    def start_job(self, ids: list[str]) -> tuple[int, dict]:
        with self.lock:
            if self.job is not None and self.job.state == "running":
                return 409, dict(error="a parse job is already running")
            job = self.job = Job(ids)
            labels = dict(self.labels)
        threading.Thread(target=self._run, args=(job, labels), name="ex-stat-parse", daemon=True).start()
        return 202, job.as_dict()

    def _run(self, job: Job, labels: dict[str, str]) -> None:
        def progress(fraction: float, label: str) -> None:
            with self.lock:
                job.fraction, job.label = fraction, label

        try:
            result = core.build_report(job.ids, progress=progress, labels=labels)
        except (SessionNotFound, AmbiguousSession, core.ReportError, OSError) as e:
            with self.lock:
                job.state, job.error = "failed", str(e)
            return
        except Exception as e:
            log(f"parse job crashed: {type(e).__name__}: {e}")
            with self.lock:
                job.state, job.error = "failed", f"{type(e).__name__}: {e}"
            return
        opened = self.open_report(result.html) if self.open_reports else False
        with self.lock:
            job.result = dict(result.as_dict(), opened=opened)
            job.fraction, job.label, job.state = 1.0, "Done", "done"

    def open_report(self, html: Path) -> bool:
        """Open the report in a new browser tab. It is a plain file, readable after the app closes."""
        try:
            return bool(webbrowser.open_new_tab(Path(html).resolve().as_uri()))
        except (webbrowser.Error, OSError) as e:
            log(f"could not open the report: {e}")
            return False

    def reopen(self) -> tuple[int, dict]:
        with self.lock:
            html = self.job.result["html"] if self.job and self.job.result else None
        if not html:
            return 404, dict(error="there is no report to open yet")
        return 200, dict(opened=self.open_report(Path(html)))

    def job_status(self) -> dict:
        with self.lock:
            return self.job.as_dict() if self.job else dict(state="idle")


def _handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "ex-stat"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):      # the windowed program has no console to write to
            pass

        # ---- plumbing
        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data: dict) -> None:
            self._send(code, json.dumps(data).encode("utf-8"), "application/json; charset=utf-8")

        def _allowed(self, query: dict) -> bool:
            """Only this machine's browser, on the address we handed out, with the token we handed out."""
            host = (self.headers.get("Host") or "").lower()
            if host not in (f"127.0.0.1:{app.port}", f"localhost:{app.port}"):
                return False
            given = self.headers.get(TOKEN_HEADER) or (query.get("t") or [""])[0]
            return secrets.compare_digest(given.encode(), app.token.encode())

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_BODY:
                return {}
            try:
                data = json.loads(self.rfile.read(length))
            except ValueError:
                return {}
            return data if isinstance(data, dict) else {}

        # ---- routes
        def do_GET(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if not self._allowed(query):
                return self._send(403, b"ex-stat: open the picker from the Start menu or with `ex-stat ui`.\n",
                                  "text/plain; charset=utf-8")
            if url.path == "/":
                app.heartbeat()
                body = page.render(app.token, __version__, HEARTBEAT_INTERVAL_SECONDS)
                return self._send(200, body.encode("utf-8"), "text/html; charset=utf-8")
            if url.path == "/api/ping":
                return self._json(200, dict(app="ex-stat", version=__version__))
            if url.path == "/api/sessions":
                try:
                    limit = max(1, min(int((query.get("limit") or [LIST_LIMIT])[0]), 2000))
                except ValueError:
                    limit = LIST_LIMIT
                return self._json(200, app.sessions(limit))
            if url.path == "/api/job":
                return self._json(200, app.job_status())
            return self._json(404, dict(error="not found"))

        def do_POST(self):
            url = urlparse(self.path)
            body = self._body()
            if not self._allowed({}):
                return self._json(403, dict(error="forbidden"))
            if url.path == "/api/heartbeat":
                app.heartbeat()
                return self._json(200, dict(ok=True))
            if url.path == "/api/parse":
                ids = body.get("ids")
                if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
                    return self._json(400, dict(error="no chats were selected"))
                app.heartbeat()
                return self._json(*app.start_job(ids))
            if url.path == "/api/open":
                return self._json(*app.reopen())
            return self._json(404, dict(error="not found"))

    return Handler


# ---------------------------------------------------------------------- single instance
def lock_path() -> Path:
    return paths.state_dir() / "ui.lock"


def running_instance() -> str | None:
    """The page address of an ex-stat picker that is already running, if there is one."""
    try:
        info = json.loads(lock_path().read_text(encoding="utf-8"))
        port, token = int(info["port"]), str(info["token"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    request = urllib.request.Request(f"http://127.0.0.1:{port}/api/ping", headers={TOKEN_HEADER: token})
    try:
        with urllib.request.urlopen(request, timeout=2) as r:  # noqa: S310 - loopback only
            if json.loads(r.read()).get("app") == "ex-stat":
                return f"http://127.0.0.1:{port}/?t={token}"
    except (urllib.error.URLError, OSError, ValueError):
        pass
    return None


def write_lock(app: App) -> None:
    path = lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)      # the token is in here
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(dict(pid=os.getpid(), port=app.port, token=app.token), f)
    os.replace(tmp, path)


def remove_lock(app: App) -> None:
    """Remove the lock file if it is still ours."""
    try:
        if json.loads(lock_path().read_text(encoding="utf-8")).get("token") == app.token:
            lock_path().unlink()
    except (OSError, ValueError):
        pass


# ---------------------------------------------------------------------- entry points
def log(message: str) -> None:
    """Append to the picker's log file. The windowed program has nowhere else to say anything."""
    with contextlib.suppress(OSError):
        path = paths.state_dir() / "ui.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > 500_000:
            path.unlink()
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} [{os.getpid()}] {message}\n")


def say(message: str) -> None:
    if sys.stdout is not None:
        with contextlib.suppress(OSError, ValueError):
            print(message, flush=True)


def run(open_browser: bool = True) -> int:
    existing = running_instance()
    if existing:
        log("already running: re-opening the picker page")
        say(f"ex-stat is already running: {existing}")
        if open_browser:
            webbrowser.open(existing)
        return 0
    app = App()
    write_lock(app)
    log(f"started ex-stat {__version__} on port {app.port}")
    say(f"ex-stat picker: {app.url}\n"
        f"It closes itself {HEARTBEAT_TIMEOUT_SECONDS // 60} minutes after the page is closed.")
    if open_browser:
        threading.Timer(0.2, webbrowser.open, args=(app.url,)).start()
    with contextlib.suppress(ValueError, OSError):      # only possible on the main thread
        signal.signal(signal.SIGTERM, lambda *_: app.stop())
    try:
        app.serve()
    except KeyboardInterrupt:
        pass
    finally:
        remove_lock(app)
        log("stopped")
    return 0


def main() -> None:
    """Entry point of the windowed program (ex-stat-ui): no console, no arguments."""
    try:
        code = run()
    except Exception as e:
        log(f"crashed: {type(e).__name__}: {e}")
        code = 1
    sys.exit(code)


if __name__ == "__main__":
    main()
