"""The command line. Headless: it never prompts, never pages, never colours piped output.

Exit codes: 0 ok, 1 failed, 2 bad arguments, 3 session not found, 4 report written with warnings.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import webbrowser
from pathlib import Path

from . import __version__, core
from .adapters import NAMES
from .model import AmbiguousSession, SessionNotFound

OK, FAILED, BAD_ARGS, NOT_FOUND, WARNINGS = 0, 1, 2, 3, 4

DESCRIPTION = """\
ex-stat compares AI chat sessions found on this machine: time, tokens, tool calls,
failures, web research and visual checks, one column per chat.

It reads the session logs of Claude, Codex, OpenCode and Kimi. It is read-only and
local: it never changes a harness's data and never sends anything anywhere.
"""

EPILOG = """\
typical use:
  ex-stat list --json                      find sessions; pick them by model and start time
  ex-stat report claude:e04f42f5 codex:01a247ed --json --no-open
                                           write the report; prints the paths of the files
  then read report.json: it holds every number that is in report.html

session ids are namespaced by harness (claude:<id>, codex:<id>, opencode:<id>, kimi:<id>)
and ids from different harnesses can be mixed in one report. A unique prefix of an id is
accepted. A number a harness does not log is null in JSON ("not reported" in the HTML),
never 0.

exit codes:
  0  ok
  1  failed (the message on stderr says why)
  2  bad arguments
  3  session not found
  4  report written, with warnings: some log records were not recognised or a chat could
     not be parsed, so totals may be incomplete (see "warnings" in the output)
"""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(BAD_ARGS, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="ex-stat", description=DESCRIPTION, epilog=EPILOG,
                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"ex-stat {__version__}")
    sub = p.add_subparsers(dest="command", metavar="<command>", parser_class=_Parser)

    ls = sub.add_parser("list", help="list recent chat sessions, newest first",
                        description="List recent chat sessions of each harness, newest first.")
    ls.add_argument("--harness", choices=NAMES, help="only this harness")
    ls.add_argument("--since", metavar="YYYY-MM-DD", help="only sessions started on or after this date")
    ls.add_argument("--limit", type=int, default=20, metavar="N", help="sessions per harness (default 20)")
    ls.add_argument("--json", action="store_true", help="print JSON: {harnesses: [...], sessions: [...]}")

    rp = sub.add_parser("report", help="write the comparison report for one or more sessions",
                        description="Parse the sessions and write report.html, report.json and report.csv "
                                    "into one folder.")
    rp.add_argument("sessions", nargs="+", metavar="<session-id>", help="for example claude:e04f42f5")
    rp.add_argument("-o", "--output", metavar="<folder>",
                    help="folder to write into (default: a new dated folder in Documents/ex-stat)")
    rp.add_argument("--no-open", action="store_true", help="do not open the report in the browser")
    rp.add_argument("--json", action="store_true",
                    help="print JSON: {folder, html, json, csv, sessions: [...], warnings: [...]}")

    sk = sub.add_parser("skill", help="install the ex-stat skill for AI agents",
                        description="Manage the SKILL.md that tells an AI agent how to use ex-stat.")
    sk_sub = sk.add_subparsers(dest="skill_command", metavar="<action>", parser_class=_Parser)
    inst = sk_sub.add_parser("install", help="copy SKILL.md into a harness's skills folder",
                             description="Copy SKILL.md into the skills folder of each harness found on this "
                                         "machine, or of one harness with --target.")
    inst.add_argument("--target", choices=NAMES, help="only this harness")
    inst.add_argument("--json", action="store_true", help="print JSON: {installed: [...], skipped: [...]}")

    ui = sub.add_parser("ui", help="open the picker in the browser",
                        description="Start the local picker (the same thing the Start menu shortcut opens).")
    ui.add_argument("--no-open", action="store_true", help="start the server without opening a browser")
    return p


def _since(text: str | None) -> dt.datetime | None:
    if not text:
        return None
    try:
        day = dt.date.fromisoformat(text)
    except ValueError:
        raise SystemExit(_fail(BAD_ARGS, f"--since must be a date like 2026-12-01, not '{text}'")) from None
    return dt.datetime(day.year, day.month, day.day).astimezone()      # midnight, local time


def _fail(code: int, message: str) -> int:
    print(f"ex-stat: {message}", file=sys.stderr)
    return code


def _out(data) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


# ---------------------------------------------------------------------- commands
def cmd_list(args) -> int:
    if args.limit < 1:
        return _fail(BAD_ARGS, "--limit must be at least 1")
    data = core.list_sessions(harness=args.harness, since=_since(args.since), limit=args.limit)
    if args.json:
        _out(data)
        return OK
    for h in data["harnesses"]:
        if not h["found"]:
            print(f"{h['label']}: not found on this machine")
            continue
        if h["problem"]:
            print(f"{h['label']}: {h['problem']}")
            continue
        print(f"{h['label']}: {h['sessions']} session{'' if h['sessions'] == 1 else 's'}")
        for s in data["sessions"]:
            if s["harness"] == h["name"]:
                print(f"  {s['id']}\n      {core.entry_text(s)}")
    return OK


def cmd_report(args) -> int:
    def progress(fraction: float, label: str) -> None:
        print(f"[{fraction * 100:3.0f}%] {label}", file=sys.stderr, flush=True)

    try:
        result = core.build_report(args.sessions, out_dir=Path(args.output) if args.output else None,
                                   progress=progress)
    except SessionNotFound as e:
        return _fail(NOT_FOUND, str(e))
    except AmbiguousSession as e:
        return _fail(BAD_ARGS, str(e))
    except core.ReportError as e:
        return _fail(FAILED, str(e))
    except OSError as e:
        return _fail(FAILED, f"could not write the report: {e}")
    if args.json:
        _out(result.as_dict())
    else:
        print(result.html)
        print(result.json)
        print(result.csv)
    for w in result.warnings:
        print(f"ex-stat: warning: {w}", file=sys.stderr)
    if not args.no_open:
        webbrowser.open(result.html.resolve().as_uri())
    return WARNINGS if result.warnings else OK


def cmd_skill(args) -> int:
    from . import skill

    results = skill.install(args.target)
    if args.json:
        _out(results)
    else:
        for r in results["installed"]:
            print(f"{r['label']}: installed {r['path']}")
        for r in results["skipped"]:
            print(f"{r['label']}: skipped ({r['reason']})")
    if not results["installed"]:
        return _fail(FAILED, "the skill was not installed anywhere")
    return OK


def cmd_ui(args) -> int:
    from .ui import app

    return app.run(open_browser=not args.no_open)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return OK
    if args.command == "skill" and not args.skill_command:
        parser.parse_args(["skill", "--help"])
    handler = {"list": cmd_list, "report": cmd_report, "skill": cmd_skill, "ui": cmd_ui}[args.command]
    try:
        return handler(args)
    except BrokenPipeError:
        return OK
    except KeyboardInterrupt:
        return _fail(FAILED, "interrupted")


if __name__ == "__main__":
    sys.exit(main())
