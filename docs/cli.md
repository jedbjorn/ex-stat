# Command line

`ex-stat` runs headless. It never prompts, never pages, and never colours its output. Results go to
stdout; progress lines, warnings and errors go to stderr. `ex-stat --help` and `ex-stat <command> --help`
say the same as this page in short.

```
ex-stat list   [--harness claude|codex|opencode|kimi] [--since YYYY-MM-DD] [--limit N] [--json]
ex-stat report <session-id>... [-o <folder>] [--no-open] [--json]
ex-stat skill  install [--target claude|codex|opencode|kimi] [--json]
ex-stat ui     [--no-open]
ex-stat --version
```

`ex-stat` with no command prints the help and exits 0.

## Session ids

Every id starts with its harness: `claude:<id>`, `codex:<id>`, `opencode:<id>`, `kimi:<id>`. Ids from
different harnesses can be mixed in one `report`. After the prefix, any unique start of the id will do:
`claude:7c1d9e52` is enough when no other Claude session starts with those characters.

## list

Lists recent sessions of each harness, newest first.

| Option | Meaning |
|---|---|
| `--harness NAME` | Only this harness. The others are left out of the output entirely. |
| `--since YYYY-MM-DD` | Only sessions started on or after that day, from midnight local time. |
| `--limit N` | Sessions per harness. Default 20, at least 1. |
| `--json` | Print JSON instead of text. |

A session with no prompt in it is not listed. Neither are sub-agent threads, Codex review threads or
Kimi's title-writing sessions.

Text output, one block per harness:

```
Claude: 1 session
  claude:7c1d9e52-3b0a-4f6e-9a41-5d2c8e7b1f03
      Dec 05 22:04 · claude-opus-5 · Build the landing page from the brief in docs/brief.md and check it…
Codex: not found on this machine
```

The time is local. A harness whose data is there but cannot be read shows the reason instead of a
count, for example an OpenCode database from before version 2.0.

`--json` prints:

```json
{
  "harnesses": [
    {"name": "claude", "label": "Claude", "found": true, "problem": null, "sessions": 1}
  ],
  "sessions": [
    {
      "id": "claude:7c1d9e52-3b0a-4f6e-9a41-5d2c8e7b1f03",
      "harness": "claude",
      "harness_label": "Claude",
      "model": "claude-opus-5",
      "started": "2026-12-05T21:04:11Z",
      "prompt": "Build the landing page from the brief in docs/brief.md and check it in the browser.",
      "title": null,
      "working_dir": "C:\\Work\\landing",
      "size": 48213
    }
  ]
}
```

`started` is UTC. `prompt` is the first prompt on one line, cut at 300 characters. `size` is the
session's size on disk in bytes (for OpenCode, the bytes of its stored messages). `model`, `title` and `working_dir` are `null` when the log does not have them.

## report

Parses the sessions and writes `report.html`, `report.json` and `report.csv` into one folder. Each chat
is one column, in the order the ids were given. An id given twice is parsed once.

| Option | Meaning |
|---|---|
| `-o`, `--output <folder>` | Write into this folder. It is created if needed; report files already in it are replaced. |
| `--no-open` | Do not open the report in the browser. |
| `--json` | Print JSON instead of the three paths. |

Without `-o`, the report goes into a new folder named for the current local time, such as
`2026-12-07_154210`, inside `Documents/ex-stat` (`EX_STAT_REPORTS_DIR` moves it; see
[Supported harnesses](harnesses.md#environment-variables)). On Windows, `Documents` is the real Documents
folder, also when it has been moved, for example to OneDrive.

Progress goes to stderr, one line per step:

```
[  0%] Parsing chat 1 of 2 — Claude · 7c1d9e52
[ 61%] Parsing chat 2 of 2 — Claude · b84f0a16
[ 92%] Building report
[100%] Done
```

Then stdout has the paths of `report.html`, `report.json` and `report.csv`, one per line. With `--json`:

```json
{
  "folder": "C:\\Users\\you\\Documents\\ex-stat\\2026-12-07_154210",
  "html": "C:\\Users\\you\\Documents\\ex-stat\\2026-12-07_154210\\report.html",
  "json": "C:\\Users\\you\\Documents\\ex-stat\\2026-12-07_154210\\report.json",
  "csv": "C:\\Users\\you\\Documents\\ex-stat\\2026-12-07_154210\\report.csv",
  "sessions": [
    {"id": "claude:7c1d9e52-3b0a-4f6e-9a41-5d2c8e7b1f03", "ok": true, "warnings": [], "error": null}
  ],
  "warnings": []
}
```

Each warning is also printed on stderr as `ex-stat: warning: <id>: <text>`.

What stops a report, and what does not:

- An id with no harness prefix, an id that matches no session, or an id of a harness that has no data on
  this machine: exit 3. An id prefix that matches more than one session: exit 2, and the message lists
  the matches. In all of these nothing is written.
- A chat that fails to parse does not stop the others. It is left out of the tables, named in the
  report's Notes, and listed in `warnings`; the exit code is 4. If no chat could be parsed, nothing is
  written and the exit code is 1.
- Records ex-stat does not recognise: the report is written, the session's warning names each record
  type and how often it was skipped, and the exit code is 4. See [Adapters](adapters.md#unrecognised-records).

### report.json

```
{ex_stat, generated_at, timezone, sessions: [...], failures: [{id, error}]}
```

`ex_stat` is the version that wrote it, `generated_at` is UTC, and `timezone` is the offset the HTML's
local times use. Each entry of `sessions` has:

| Key | What it holds |
|---|---|
| `id` | The namespaced session id. |
| `identity` | Harness, harness version, model id, provider, effort, title, working folder, start and end. |
| `prompts` | Every prompt: time, text, seconds worked, how it ended, and whether a person or the harness started it. |
| `time` | Active, tool and model time, longest prompt, time to first tool call, requests, speed. |
| `tokens` | Input, cache read, cache write, output, reasoning, total, largest request, compactions, cost, overhead. |
| `tools` | Calls and failures, grouped by MCP server and by kind of work, and the longest failure run. |
| `visual` | Images that reached the model, and the work before and after the first one. |
| `web` | Searches, the queries, pages opened, time of the first lookup. |
| `outcome` | Prompts, follow-ups, how prompts ended, output-limit hits, retries. |
| `events` | Compactions, output-limit hits and retries, with times. |
| `timeline` | Every tool call in order: time, tool, server, kind, result, duration, summary, error. |
| `cross_check` | The parsed token totals against the harness's own totals, where it keeps any; else `null`. |
| `not_reported` | The numbers this harness did not log for this chat. |
| `unparsed` | Record types ex-stat did not recognise, with counts. |
| `warnings`, `notes` | Warnings, and remarks from the parser. |

Times are in seconds. A number the harness does not log is `null`, never 0. [Metrics](metrics.md)
defines each number.

### report.csv

One row per chat, the headline numbers only, with a header row. A number the harness does not log is
an empty cell. `report.json` has everything the CSV has and more.

## skill install

Writes a short `SKILL.md` that tells an AI agent how to use ex-stat: list sessions with `--json`, pick
them by model and start time, run `report --json --no-open`, read `report.json`, and pass every warning
on to the user.

| Option | Meaning |
|---|---|
| `--target NAME` | Only this harness. Without it, every harness found on the machine. |
| `--json` | Print `{installed: [{harness, label, path}], skipped: [{harness, label, reason}]}`. |

| Harness | Written to | Counted as found when this folder exists |
|---|---|---|
| Claude | `~/.claude/skills/ex-stat/SKILL.md` | `~/.claude` |
| Codex | `~/.codex/skills/ex-stat/SKILL.md` | `~/.codex` |
| OpenCode | `~/.config/opencode/skills/ex-stat/SKILL.md` | `~/.config/opencode` |
| Kimi | `<kimi-desktop folder>/daimon-share/daimon/runtime/kimi-code/home/skills/ex-stat/SKILL.md` | `.../kimi-code/home` |

`EX_STAT_CLAUDE_DIR`, `EX_STAT_CODEX_DIR` and `EX_STAT_KIMI_DIR` move these the same way they move the
session folders, and `XDG_CONFIG_HOME` replaces `~/.config` for OpenCode. The `~/.config` path is used on
Windows too. An existing `SKILL.md` at that path is replaced. This is the only command that writes into a
harness's folder, and it never touches session data. It exits 1 if the skill was installed nowhere.

`ex-stat skill` with no action prints its help.

## ui

Starts the picker, the same thing the Start menu shortcut opens, and opens it in the default browser.

| Option | Meaning |
|---|---|
| `--no-open` | Start the server without opening a browser. The page address is printed. |

The picker is a small server on `127.0.0.1`, on a free port. The page address carries a random token,
and the server refuses any request without it. Each dropdown lists the 30 most recent chats of one
harness; **Show older chats** loads more. **Parse** runs the same code as `ex-stat report` and opens the
report in a new tab, so the picker tab stays open for another run.

The page reports in every 15 seconds. The app exits when it has heard nothing for five minutes, and
never while a parse is running. Running `ex-stat ui` again while it is up re-opens the running picker
instead of starting a second one.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | failed; the message on stderr says why |
| 2 | bad arguments, including an id prefix that matches more than one session |
| 3 | session not found |
| 4 | report written, with warnings: some log records were not recognised or a chat could not be parsed, so totals may be incomplete |
