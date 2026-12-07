# ex-stat — spec (draft 4, 2026-12-07)

Point it at one or more AI chat sessions on this machine, press run, get a side-by-side HTML comparison of
what each model did: time, tokens, tool calls, failures, web research, visual checks.

It is the generic first pass you run before a deeper, bench-specific dive. It knows nothing about the
task (Revit, Blender, a web page) — only what every chat log has in common.

Status: the design written before the code, kept for the reasons behind it. Version 0.1.0 implements it.
Where this and the code disagree, the code and the rest of [the documentation](README.md) are right. Known
differences: the command line also has `ex-stat ui` and exit code 1 (failed), and Kimi conversations are
found through each conversation folder's `state.json`, not `conversations.sqlite`.

## 1. Goals and non-goals

**Goals**
- Manual and simple: run a bench however you like, open the tool, pick the chats, press Parse.
- Pick sessions from a list, not by hunting for files.
- Usable by an LLM agent through the command line, with a skill shipped alongside (section 8).
- One self-contained HTML report, one column per chat, same layout as the Eiffel Tower report.
- Supports Claude, Codex, OpenCode and Kimi on Windows in v1.
- Read-only and local. Never modifies a harness's data, never sends anything anywhere.
- Honest about gaps: a number a harness does not log shows as "not reported", never as 0.

**Non-goals (v1)**
- No quality scoring or ranking of the result. It reports what happened, not how good the output is.
- No task-specific stats (elements created, scripts run in Revit). Those come from the tool under test,
  not the chat, and belong in an add-on (section 10).
- No live monitoring of a running session.
- No MCP server. The tool is one-shot and stateless — files in, files out — so a CLI covers it.
- No choosing "which prompt is the task". The whole session is parsed and the report shows every
  prompt with its own time, so the task turn is visible without the user marking it.
- No Mac/Linux build yet, but nothing in the design may assume Windows except the default paths.

## 2. User flow

1. Run the bench in whatever harnesses you want. ex-stat is not involved.
2. Start ex-stat from the Start menu. The picker opens in the browser, with one dropdown per harness
   found on the machine.
3. Each dropdown lists that harness's recent chats, newest first. Tick one or more, from one or more
   harnesses.
4. Press **Parse**. A progress bar shows which chat is being processed ("Parsing chat 2 of 5").
5. The comparison HTML opens in a new tab; `report.json` and `report.csv` are written next to it.
6. Close the picker tab when done. The app shuts itself down five minutes later.

**What a dropdown entry shows.** The first 80 or so characters of the chat's first prompt, truncated,
plus the model and the start time:

```
Dec 05 21:04 · claude-opus-5 · Build the landing page from the brief in docs/brief.md and check it…
```

The model and time are not optional decoration. In the Eiffel Tower bench six of the seven chats
opened with the same warm-up line, and identical prompts are the normal case when benchmarking — so
the prompt text alone would give a list of identical entries.

## 3. Harnesses in v1

All four store sessions in undocumented, internal formats. Paths and record shapes below were verified
on 2026-12-07 against the versions shown; treat them as the starting point, not a contract.

| Harness | Verified version | Where sessions live (Windows) | Format |
|---|---|---|---|
| Claude (Claude Code / Claude desktop) | Claude Code 2.1.334 | `%USERPROFILE%\.claude\projects\<folder-slug>\<session-id>.jsonl` | JSON lines |
| Codex (CLI / desktop) | 0.173.0-alpha.4.1 | `%USERPROFILE%\.codex\sessions\YYYY\MM\DD\rollout-*.jsonl` | JSON lines |
| OpenCode | 2.4.5 | `%USERPROFILE%\.local\share\opencode\opencode.db` | SQLite (live, WAL) |
| Kimi desktop | 3.2.31 (wire protocol 1.5) | `%APPDATA%\kimi-desktop\daimon-share\daimon\runtime\kimi-code\home\sessions\<wd>\<conv>\agents\main\wire.jsonl` | JSON lines |

Format notes that cost time to discover:

- **Claude.** Each assistant message is written once per content block with the same `message.id`;
  sum usage per message id, not per line. A `cost-state` record holds session totals and estimated
  cost — use it as a cross-check. Titles are in `custom-title` records. Effort is in the request's
  `output_config`. Tool failures are `tool_result.is_error`. Images arrive as `image` blocks in results.
- **Codex.** `session_index.jsonl` maps ids to thread names. `token_usage_record.thread_token_usage` is
  cumulative; `input_tokens` *includes* cached tokens. Tool work runs inside JavaScript "exec" cells, so
  the real tool calls are the `item_completed` events (`McpToolCall`, `CommandExecution`, `ImageView`,
  `Extension` for web search). `task_complete` gives turn duration.
- **OpenCode.** Tables `session_v2` (title, model, totals), `session_message` (user / assistant / idle /
  synthetic), `session_part` (tool / reasoning / text). In code mode the `execute` tool wraps the real
  calls, listed in `state.metadata.toolCalls`. Session totals include background compaction requests
  that are not in the conversation — report those separately. Open the database read-only.
  **The same file has `credential` and `account` tables: never query them.**
- **Kimi.** `...\agents\main\sessions\hosted-logical\conversations.sqlite` maps each conversation to its
  session folder; titles are in `kimi-agent\conversation-titles.json`. `wire.jsonl` has `turn.prompt`,
  `turn.ended`, `usage.record`, and loop events (`tool.call`, `tool.result`, `step.end`). Context
  compaction appears as `full_compaction.*`. **Token and key files sit nearby: never read them.**

## 4. Architecture

```
adapters/ (one per harness)  ->  normalized Session  ->  metrics  ->  renderers (HTML, JSON, CSV)
   discover()  list sessions
   load(id)    parse one session
```

Everything after the adapter is harness-agnostic. Adding a harness means writing one adapter.

**Normalized Session** (what every adapter must produce):

- `harness`, `harness_version`, `session_id`, `title`, `working_dir`
- `model_id`, `provider`, `effort` (may be null)
- `turns[]`: `start`, `end`, `prompt`, `end_reason` (completed / interrupted / output limit / unknown)
- `requests[]`: `time`, `input`, `cache_read`, `cache_write`, `output`, `reasoning` (null if not
  reported), `duration` (null if not logged)
- `tool_calls[]`: `time`, `name`, `server` (MCP server or null), `category`, `ok`, `duration`,
  `returned_image`, plus `query` / `url` for web tools
- `events[]`: compactions, output-limit continues, retries
- `cost_usd` (only if the harness logged one), `overhead_tokens` (requests outside the conversation)
- `unparsed`: count of records the adapter did not recognise, by type

`unparsed` matters: these formats change without notice, and a silent miss would produce wrong totals.
The report shows a warning when a session has unrecognised record types.

## 5. Metrics (all task-agnostic)

**Identity** — harness and version, model id, provider, effort setting, title, start time.

**Prompts** — every user prompt with its time and how long the model worked on it.

**Time** — time per prompt; longest turn; total active time; time waiting on tools; model time (the remainder); time to
first tool call; number of model requests; average model time per request; output tokens per second
(labelled approximate).

**Tokens** — uncached input, cache read, cache write, output, reasoning (if reported), total; largest
single request; context compactions; cost if logged; overhead tokens if any.

**Tool calls** — calls and failures per tool. Grouped two ways: by MCP server (so "drive-it",
"blender", "playwright" each get their own block automatically), and by category for the harness's
built-in tools: shell, file read/search, file write/edit, web search, web page fetch, image view,
planning/notes, tool discovery, sub-agents. Longest run of consecutive failures.

**Visual checks** — images that actually reached the model, from any tool; when the first one came;
how much work happened before and after it.

**Web research** — search calls, the queries themselves, pages opened; time of first lookup.

**Outcome signals** — how each turn ended, number of follow-ups, output-limit hits.

Known cross-harness differences the report must state rather than hide: reasoning tokens are only
reported by some harnesses; cost only by some; cached input is counted inside `input` by Codex and
outside it by the others (the adapter normalises this).

## 6. Report

- One self-contained HTML file, no external assets, light and dark.
- "At a glance" table first, then one section per metric group, one column per chat.
- Collapsible per-chat timeline: every tool call in order, with result and duration.
- Collapsible lists of search queries and image checks.
- Auto-generated notes: which numbers each harness did not report, any unparsed-record warnings.
- `report.json` (full data) and `report.csv` (one row per chat) written alongside.

## 7. Interface and packaging

**Language.** Python (3.12+), standard library only. `sqlite3` and `http.server` are built in, and the
four parsers already exist and are verified (section 9).

**Two front ends, one core.** The picker and the CLI call the same code; the picker is a thin layer
over `list` and `report`.

**Two executables from the same code**, because a Windows exe is either a console program or a
windowed one, not both:

- `ex-stat.exe` — console program, the CLI (section 8). This is what agents and scripts call.
- `ex-stat-ui.exe` — windowed program with no console window. This is what the Start menu launches.

**Picker.** `ex-stat-ui.exe` starts a small server on `127.0.0.1` (random free port) and opens the
picker page in the default browser. No GUI toolkit, and it carries over to Mac/Linux unchanged.

**Progress bar.** Parsing runs as a background job in the app; the page polls it a few times a second.

- The bar shows real progress, in steps: one step per chat, then a final "Building report" step. The
  label names the current step: `Parsing chat 2 of 5 — Codex · gpt-6.2-sol`.
- Steps are weighted by each chat's size on disk (file bytes; row count for OpenCode), so one long chat
  among short ones does not make the bar sit at 20% and then jump. No second-by-second estimate.
- Never padded with artificial delays. Measured on the Eiffel Tower bench: the existing parsers get
  through all seven chats (24 MB of logs) in under 0.2 seconds, so for typical chats the bar will fill
  almost at once. It is there for very long sessions, slow disks and a cold first launch.
- A chat that fails to parse does not stop the job: the bar continues, and the failure is listed on the
  page and in the report notes.
- The CLI prints the same steps as plain lines on stderr, so `--json` output on stdout stays clean.

**Auto-close.** The app exits by itself five minutes after the picker page is closed.

- The page sends a heartbeat to the server every 15 seconds. The server exits when it has heard
  nothing for 300 seconds. The timeout is one named constant, so it is easy to tune.
- A heartbeat is used rather than a "tab closed" signal because browsers do not deliver close events
  reliably, and a heartbeat also covers a browser crash or a killed tab.
- The margin is deliberate: browsers slow the timers of background tabs to as little as once a minute,
  and a sleeping laptop sends nothing at all, so a tight timeout would close the app while the picker
  tab is merely in the background.
- The app never exits while a parse job is running, whatever the heartbeat says.
- The report opens in a new tab, so the picker tab — and its heartbeat — stays alive for another run.
- Reports are plain files on disk, so they stay readable after the app has closed.

**Single instance.** Launching again while it is already running re-opens the existing picker page
instead of starting a second server (lock file holding the port).

**Install.** A signed installer (Inno Setup or similar) that:

- puts both exes in `%LOCALAPPDATA%\Programs\ex-stat\` (no admin rights needed),
- adds the **Start menu shortcut** to `ex-stat-ui.exe`,
- adds the folder to the user's `PATH` so `ex-stat` works from any terminal and for agents,
- registers an uninstaller.

Both exes and the installer are code-signed. Build with PyInstaller in one-folder mode behind the
installer: it starts faster than one-file mode, which unpacks itself on every launch.

## 8. Command line and LLM use

The CLI (`ex-stat.exe`) is the automation surface. It runs headless and never prompts.

```
ex-stat list   [--harness claude|codex|opencode|kimi] [--since 2026-12-01] [--limit 20] [--json]
ex-stat report <session-id>... [-o <folder>] [--no-open] [--json]
ex-stat skill  install [--target claude|codex|opencode|kimi]
```

Rules that make it safe for an agent to drive:

- `--json` on every command, with a stable shape. `list --json` returns id, harness, model, start time
  and first-prompt preview per session; `report --json` returns the paths of the files it wrote.
- Session ids are namespaced by harness (`claude:7c1d9e52…`, `opencode:ses_4f2a…`) so ids from
  different harnesses can be mixed in one `report` call.
- Meaningful exit codes: 0 ok, 2 bad arguments, 3 session not found, 4 parsed with warnings
  (unrecognised records — the report is still written).
- `report.json` holds every number in the HTML, so an agent reads that instead of scraping the page.
- No interactive prompts, no pager, no colour codes when output is not a terminal.

**Shipped skill.** A short `SKILL.md` installed by `ex-stat skill install`, telling an agent: what the
tool is for, to run `list --json` first and pick sessions by model and time, to run `report --json`,
to read `report.json` for the numbers, and to relay any warnings. `ex-stat --help` must stand on its
own too, so agents without the skill can still use it.

## 9. Starting material and tests

The Eiffel Tower benchmark already contains working code for most of this:

- `drive-it-benchmarking/analysis/scripts/extract_eiffel_tower.py` — four loaders (Claude, Codex,
  OpenCode, Kimi) that produce turns, tokens, tool calls, visual checks and web lookups.
- `drive-it-benchmarking/analysis/scripts/build_eiffel_tower_report.py` — the HTML renderer.

Golden tests: the seven Eiffel sessions with their known-good numbers. Each harness has an independent
total to check against — Claude's `cost-state`, Codex's `thread_token_usage`, OpenCode's `session_v2`
totals, Kimi's `kimi_work_segment_complete` telemetry line. The Claude and Codex loaders already match
their harness totals exactly.

Those session logs are real chats. Do not commit them to a public repo as fixtures; cut small
synthetic ones from them instead.

## 10. Later

- **Add-ons** for tool-under-test logs, joined to a session by time window. First one: the drive-it run
  log (scripts run, success rate, elements added). This is what turns the generic report back into the
  Eiffel Tower report.
- Mac and Linux default paths.
- More harnesses (Cursor, Gemini CLI, and so on) — one adapter each.
- File-change stats (files written, lines added) for coding and web-page tasks, where the harness logs them.

## 11. Decisions

- Manual flow: bench first, then open the tool, pick chats, press Parse.
- One dropdown per harness; multi-select across harnesses; one comparison report.
- Dropdown entries show the truncated first prompt (plus model and time).
- Picker runs in the browser, launched from the Start menu.
- The local app closes itself five minutes after the picker page is closed (starting value, tunable).
- Parsing shows a real, step-based progress bar (per chat), not a timed estimate.
- LLM access is through the CLI plus a shipped skill. No MCP server.
- Whole session is parsed; no "task prompt" picker.
- Python, packaged as signed Windows executables behind a signed installer.
- Name: `ex-stat`.

## 12. Milestones

1. Adapters and the normalized Session, with golden tests. (Mostly a port of the existing loaders.)
2. Metrics and the HTML/JSON/CSV renderers.
3. CLI: `list` and `report`, with `--json`.
4. Picker on top of the CLI core, with the progress bar, heartbeat auto-close and single-instance
   handling.
5. Signed build and installer for Windows (Start menu shortcut, PATH), and the skill.
