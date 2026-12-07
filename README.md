# ex-stat

Point it at one or more AI chat sessions on your machine and get a side-by-side comparison of what each
model did: time, tokens, tool calls, failures, web research and visual checks. One column per chat.

It is the generic first pass you run before a deeper, task-specific dive. It knows nothing about the task
(Revit, Blender, a web page), only what every chat log has in common. It reports what happened, not how
good the result is.

- **Harnesses:** Claude (Claude Code and Claude desktop), Codex (CLI and desktop), OpenCode 2.x, Kimi desktop.
- **Read-only and local.** It never changes a harness's data and never sends anything anywhere.
- **Honest about gaps.** A number a harness does not log shows as "not reported", never as 0.
- **Standard library only.** Python 3.12 or newer, no dependencies.

## Use it

Run a benchmark however you like, in whatever harnesses you like. Then:

**With the picker.** Start ex-stat from the Start menu (or run `ex-stat ui`). A page opens in your browser
with one dropdown per harness found on the machine, each listing its recent chats, newest first. Tick the
chats to compare and press **Parse**. The report opens in a new tab.

**From the command line.**

```
ex-stat list   [--harness claude|codex|opencode|kimi] [--since 2026-12-01] [--limit 20] [--json]
ex-stat report <session-id>... [-o <folder>] [--no-open] [--json]
ex-stat skill  install [--target claude|codex|opencode|kimi]
ex-stat ui     [--no-open]
```

```
$ ex-stat list --harness claude --limit 2
Claude: 2 sessions
  claude:7c1d9e52-3b0a-4f6e-9a41-5d2c8e7b1f03
      Dec 05 22:04 · claude-opus-5 · Build the landing page from the brief in docs/brief.md and check it…
  claude:b84f0a16-92cd-4e37-8f5b-0c6a1d3e9a72
      Dec 05 21:59 · claude-haiku-5-5 · Build the landing page from the brief in docs/brief.md and check it…

$ ex-stat report claude:7c1d9e52 claude:b84f0a16
```

Session ids are namespaced by harness, so ids from different harnesses can be mixed in one report. A
unique prefix of an id is enough.

Each report is three files in one folder, by default a new dated folder in `Documents/ex-stat`:

| File | What it is |
|---|---|
| `report.html` | The comparison. One self-contained file, light and dark, no external assets. |
| `report.json` | Every number in the HTML, plus the full tool-call timeline. |
| `report.csv` | One row per chat, the headline numbers. |

## What the report shows

- **At a glance**: harness and version, model, effort, start time, and the headline numbers.
- **Prompts**: every prompt in the chat with how long the model worked on it. The whole chat is parsed, so
  you never have to say which prompt was "the task".
- **Time**: active time, time waiting on tools, model time, time to first tool call, requests, output speed.
- **Tokens**: uncached input, cache read, cache write, output, reasoning, the largest request, compactions,
  cost if the harness logged one, and tokens the harness spent outside the conversation.
- **Tool calls**: calls and failures per tool. Each MCP server gets its own block; a harness's own tools
  are grouped by kind of work (shell, file read, file write, web search, ...), so they line up across harnesses.
- **Visual checks**: images that actually reached the model, when the first one came, and how much work
  happened before and after it.
- **Web research**: searches, the queries themselves, pages opened.
- **Outcome signals**: how each prompt ended, follow-ups, output-limit hits.
- **Timeline**: every tool call in order, with its result and duration.
- **Notes**: which numbers each harness did not report, and any log records ex-stat did not recognise.

These session formats are undocumented and change without notice. When ex-stat meets a record type it
does not know, it counts it, says so in the report, and exits with code 4, rather than quietly producing
wrong totals.

## For AI agents

The command line is the automation surface: it runs headless and never prompts. `ex-stat --help` explains
it in full. `ex-stat skill install` adds a short skill for agents that support them.

- `--json` on every command, with a stable shape. Progress goes to stderr, so stdout stays clean JSON.
- `list --json` returns `{harnesses: [...], sessions: [{id, harness, model, started, prompt, ...}]}`.
- `report --json` returns the paths of the files it wrote and any warnings.
- Read `report.json` for the numbers instead of scraping the HTML. Not-reported values are `null`.
- Exit codes: `0` ok, `1` failed, `2` bad arguments, `3` session not found, `4` report written with warnings.

## Where it looks

| Harness | Default location |
|---|---|
| Claude | `~/.claude/projects/<folder>/<session-id>.jsonl` |
| Codex | `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl` |
| OpenCode | `~/.local/share/opencode/opencode.db` (read-only; only the session tables are ever queried) |
| Kimi desktop | `%APPDATA%\kimi-desktop\daimon-share\daimon\runtime\kimi-code\home\sessions\` |

To read a copy of another machine's logs, point ex-stat at it with `EX_STAT_CLAUDE_DIR`,
`EX_STAT_CODEX_DIR`, `EX_STAT_OPENCODE_DB` or `EX_STAT_KIMI_DIR`. `EX_STAT_REPORTS_DIR` moves the default
report folder.

## Install

**Windows:** download the installer from the [latest release](https://github.com/jedbjorn/ex-stat/releases/latest).
It needs no admin rights, adds a Start menu shortcut, and puts `ex-stat` on your `PATH`. The installer and
both programs are signed by AnJ Arch-Tech LLC.

**Anywhere, from source** (Python 3.12+):

```
uv tool install git+https://github.com/jedbjorn/ex-stat      # or: pipx install git+https://...
```

## Develop

```
uv run python -m unittest discover -s tests      # tests
uv run ruff check .                              # lint
uv run ex-stat list
```

The tests build small synthetic sessions in each harness's real format (`tests/synth.py`); no real chat
log is stored in this repository. `tests/test_golden.py` checks the seven Eiffel Tower benchmark sessions
against their known-good numbers when `EX_STAT_GOLDEN_DIR` points at a copy of them, and is skipped otherwise.

Adding a harness means writing one adapter in `src/ex_stat/adapters/` that produces the normalized
`Session` in `src/ex_stat/model.py`. Everything after the adapter is harness-agnostic.

The Windows installer is built and signed by GitHub Actions from a version tag: see
[docs/releasing.md](docs/releasing.md), which also covers building it on your own machine.

The design is in [ex-stat-spec.md](ex-stat-spec.md).

## License

MIT
