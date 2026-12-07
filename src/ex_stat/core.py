"""The two things ex-stat does: list sessions, and build a report from some of them.

The command line and the picker both call these functions and nothing else.
"""
from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__, metrics, paths
from .adapters import all_adapters, find_adapter
from .adapters.base import Adapter
from .model import SessionInfo, SessionNotFound
from .render import csv_out
from .render import html as html_out
from .util import iso, one_line

PREVIEW_CHARS = 80
BUILD_SHARE = 0.08      # part of the progress bar kept for the final "Building report" step

# progress(fraction done so far, label of the step now starting)
Progress = Callable[[float, str], None]


class ReportError(Exception):
    """No report could be written."""


# ---------------------------------------------------------------------- list
def list_sessions(harness: str | None = None, since: dt.datetime | None = None, limit: int | None = 20,
                  adapters: list[Adapter] | None = None) -> dict:
    """Recent sessions of each harness, newest first, `limit` per harness."""
    adapters = adapters if adapters is not None else all_adapters()
    harnesses, sessions = [], []
    for a in adapters:
        if harness and a.name != harness:
            continue
        found = a.available()
        problem = a.problem() if found else None
        infos: list[SessionInfo] = []
        if found and not problem:
            try:
                infos = a.discover(since=since, limit=limit)
            except Exception as e:
                problem = f"its sessions could not be listed ({type(e).__name__}: {e})"
        harnesses.append(dict(name=a.name, label=a.label, found=found, problem=problem, sessions=len(infos)))
        sessions += [info_dict(i, a.label) for i in infos]
    return dict(harnesses=harnesses, sessions=sessions)


def info_dict(i: SessionInfo, label: str) -> dict:
    return dict(id=i.id, harness=i.harness, harness_label=label, model=i.model, started=iso(i.started),
                prompt=one_line(i.prompt, 300), title=i.title, working_dir=i.working_dir, size=i.size)


def entry_text(info: dict) -> str:
    """How a session reads in a list: "Dec 05 21:04 · claude-opus-5 · Build the landing page from…"."""
    when = html_out.local(info["started"]) if info.get("started") else "unknown time"
    return f'{when} · {info.get("model") or "unknown model"} · {one_line(info.get("prompt") or "", PREVIEW_CHARS)}'


# ---------------------------------------------------------------------- report
@dataclass
class ReportResult:
    folder: Path
    html: Path
    json: Path
    csv: Path
    sessions: list[dict] = field(default_factory=list)      # {id, ok, warnings, error}
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return dict(folder=str(self.folder), html=str(self.html), json=str(self.json), csv=str(self.csv),
                    sessions=self.sessions, warnings=self.warnings)


def new_report_folder(base: Path | None = None) -> Path:
    base = base or paths.reports_dir()
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    folder = base / stamp
    n = 2
    while folder.exists():
        folder = base / f"{stamp}-{n}"
        n += 1
    return folder


def build_report(session_ids: list[str], out_dir: Path | None = None, progress: Progress | None = None,
                 labels: dict[str, str] | None = None, adapters: list[Adapter] | None = None) -> ReportResult:
    """Parse the sessions and write report.html, report.json and report.csv.

    Raises SessionNotFound / AmbiguousSession if an id is wrong; nothing is written in that case.
    A session that fails to parse does not stop the others; it is listed in the report.
    """
    if not session_ids:
        raise ReportError("no sessions were given")
    adapters = adapters if adapters is not None else all_adapters()
    progress = progress or (lambda fraction, label: None)
    labels = labels or {}

    jobs = []
    seen = set()
    for sid in session_ids:
        adapter, local = find_adapter(sid, adapters)
        if not adapter.available():
            raise SessionNotFound(f"{sid}: {adapter.label} has no session data on this machine")
        if sid in seen:
            continue
        seen.add(sid)
        jobs.append((sid, adapter, local, max(adapter.size(local), 1)))

    total = sum(j[3] for j in jobs)
    done = 0
    parsed, failures, statuses = [], [], []
    for i, (sid, adapter, local, weight) in enumerate(jobs, 1):
        what = labels.get(sid) or f"{adapter.label} · {local[:12]}"
        progress((1 - BUILD_SHARE) * done / total, f"Parsing chat {i} of {len(jobs)} — {what}")
        try:
            m = metrics.compute(adapter.load(local))
            parsed.append(m)
            statuses.append(dict(id=m["id"], ok=True, warnings=m["warnings"], error=None))
        except LookupError:
            raise
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
            failures.append(dict(id=sid, error=error))
            statuses.append(dict(id=sid, ok=False, warnings=[], error=error))
        done += weight
    if not parsed:
        raise ReportError("none of the chats could be parsed: " + "; ".join(f'{f["id"]} ({f["error"]})'
                                                                             for f in failures))

    progress(1 - BUILD_SHARE, "Building report")
    now = dt.datetime.now().astimezone()
    report = dict(
        ex_stat=__version__,
        generated_at=iso(now),
        timezone=f"UTC{now:%z}"[:6] + ":" + f"{now:%z}"[3:],
        sessions=parsed,
        failures=failures,
    )
    folder = Path(out_dir) if out_dir else new_report_folder()
    folder.mkdir(parents=True, exist_ok=True)
    result = ReportResult(folder=folder, html=folder / "report.html", json=folder / "report.json",
                          csv=folder / "report.csv", sessions=statuses)
    result.json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    result.csv.write_text(csv_out.render(report), encoding="utf-8", newline="")
    result.html.write_text(html_out.render(report), encoding="utf-8")
    result.warnings = [f'{m["id"]}: {w}' for m in parsed for w in m["warnings"]] + \
                      [f'{f["id"]}: could not be parsed ({f["error"]})' for f in failures]
    progress(1.0, "Done")
    return result
