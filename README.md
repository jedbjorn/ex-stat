# ex-stat

Point it at one or more AI chat sessions on your machine and get a side-by-side comparison of what each
model did: time, tokens, tool calls, failures, web research and visual checks. One column per chat.

It is for people who run the same task in several models or harnesses and want to see what happened in
each run. It is the generic first pass before a deeper, task-specific dive. It knows nothing about the task
(Revit, Blender, a web page), only what every chat log has in common. It reports what happened, not how
good the result is.

- **Harnesses:** Claude (Claude Code and Claude desktop), Codex (CLI and desktop), OpenCode 2.x, Kimi desktop.
- **Read-only and local.** It never changes a harness's session data and never sends anything anywhere.
- **Honest about gaps.** A number a harness does not log shows as "not reported", never as 0.
- **Standard library only.** Python 3.12 or newer, no dependencies.

![The At a glance table of a report comparing four synthetic chats](docs/images/report.png)

## Install

**Windows.** Download `ex-stat-setup-<version>.exe` from the
[latest release](https://github.com/jedbjorn/ex-stat/releases/latest) and run it. It needs no admin rights.
It installs to `%LOCALAPPDATA%\Programs\ex-stat`, adds **ex-stat** to the Start menu, and by default puts
`ex-stat` on your `PATH` (open a new terminal to pick that up). The installer and both programs are
code-signed; [docs/releasing.md](docs/releasing.md#checking-a-download) says how to check a download.

**From source, anywhere Python 3.12+ runs**, with [uv](https://docs.astral.sh/uv/):

```
uv tool install git+https://github.com/jedbjorn/ex-stat
```

That installs `ex-stat` (the command line) and `ex-stat-ui` (the picker). Or clone the repository and run
`uv run ex-stat ...` inside it. CI tests ex-stat on Windows and Linux; the installer is Windows only.

## Quick start

Run a benchmark however you like, in whatever harnesses you like. Then:

**With the picker.** Start ex-stat from the Start menu, or run `ex-stat ui`. A page opens in your browser
with one dropdown per harness found on the machine, each listing its recent chats, newest first. Tick the
chats to compare, from one harness or several, and press **Parse**. The report opens in a new tab. The app
closes itself five minutes after you close the page.

![The picker with one chat ticked in each of the four harnesses](docs/images/picker.png)

**From the command line.**

```
$ ex-stat list --harness claude --limit 2
Claude: 2 sessions
  claude:7c1d9e52-3b0a-4f6e-9a41-5d2c8e7b1f03
      Dec 05 22:04 · claude-opus-5 · Build the landing page from the brief in docs/brief.md and check it…
  claude:b84f0a16-92cd-4e37-8f5b-0c6a1d3e9a72
      Dec 05 21:59 · claude-haiku-5-5 · Build the landing page from the brief in docs/brief.md and check it…

$ ex-stat report claude:7c1d9e52 claude:b84f0a16
```

Session ids are namespaced by harness (`claude:`, `codex:`, `opencode:`, `kimi:`), so ids from different
harnesses can be mixed in one report. A unique prefix of an id is enough. The list shows the model and the
start time next to the first prompt because benchmark runs usually open with the same prompt.

`report` writes three files into a new dated folder in `Documents/ex-stat` (or the folder given with `-o`),
prints their paths, and opens the HTML in your browser unless you pass `--no-open`:

| File | What it is |
|---|---|
| `report.html` | The comparison. One self-contained file, light and dark, no external assets. |
| `report.json` | Every number in the HTML, plus the full tool-call timeline. |
| `report.csv` | One row per chat, the headline numbers. |

The [command line reference](docs/cli.md) has every option and the JSON shapes.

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
- **Notes**: which numbers each harness did not report, how the totals compare with the harness's own
  totals, and any log records ex-stat did not recognise.

[How the numbers are defined](docs/metrics.md) says what counts as a request, a tool call and a failure.

## Supported harnesses

| Harness | Not in its logs, so shown as "not reported" |
|---|---|
| Claude (Claude Code, Claude desktop) | Nothing as a rule. Reasoning tokens, cost or time per request only when a particular log lacks them. |
| Codex (CLI, desktop) | Cost; time per model request; output-limit hits; retries. |
| OpenCode 2.x | Reasoning tokens when the provider reports none; cost when every message's cost is 0; compactions; retries. OpenCode 1.x databases are not read. |
| Kimi desktop | Reasoning tokens; cost; retries. |

The effort setting shows "not reported" for any chat whose log does not record one. Sub-agent work is
counted for Claude only. Codex, OpenCode and Kimi keep it in separate logs that ex-stat does not read yet. [Supported harnesses](docs/harnesses.md) has where each one keeps its sessions, how to
point ex-stat at a copy of another machine's logs, and what is read from each.

These session formats are undocumented and change without notice. When ex-stat meets a record type it
does not know, it counts it, says so in the report, and exits with code 4, rather than quietly producing
wrong totals. Please [report it](https://github.com/jedbjorn/ex-stat/issues/new/choose): the record type
name is enough to start, and no chat content is needed.

## Privacy

- ex-stat only reads. It never writes to a harness's session data.
- It opens the OpenCode database read-only and never queries its `credential` and `account` tables.
- It never reads Kimi's token and key files.
- Nothing is sent anywhere. The picker listens on `127.0.0.1` only and answers only requests that carry
  the random token it put in the page's address.
- It writes the report files, the picker's lock and log files, and, only when you run
  `ex-stat skill install`, one `SKILL.md` per harness.

A report contains your prompts, the tool calls with their arguments, search queries and the working
folder. Treat it like the chats it came from before you share it.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | failed; the message on stderr says why |
| 2 | bad arguments, including an id prefix that matches more than one session |
| 3 | session not found |
| 4 | report written, with warnings: some log records were not recognised or a chat could not be parsed |

## For AI agents

The command line is the automation surface: it runs headless and never prompts. `ex-stat --help` explains
it in full. `ex-stat skill install` adds a short skill that tells an agent to run `list --json`, pick
sessions by model and start time, run `report --json --no-open`, read `report.json`, and pass on every
warning. Progress goes to stderr, so stdout stays clean JSON.

## Documentation

| Document | What it covers |
|---|---|
| [Command line](docs/cli.md) | Every command and option, the JSON output, exit codes, the agent skill |
| [Metrics](docs/metrics.md) | What each number means, and "not reported" versus 0 |
| [Supported harnesses](docs/harnesses.md) | Where each harness keeps its sessions, the `EX_STAT_*` overrides, what is read |
| [Adapters](docs/adapters.md) | Adding or fixing a harness adapter, and reporting an unrecognised record |
| [Troubleshooting](docs/troubleshooting.md) | Missing harnesses and chats, error messages, the picker |
| [Releasing](docs/releasing.md) | How the signed Windows installer is built, and checking a download |
| [Release notes](docs/releases/) | What changed in each version |
| [Design](docs/spec.md) | The original design and the reasons behind it |

## Contributing

Issues and focused pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). Never attach real
chat logs or reports to an issue; the templates say what to send instead. Security problems go through
[SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) · Copyright © 2026 Designs/OS
