# Supported harnesses

ex-stat reads four harnesses. All of them store sessions in undocumented, internal formats that change
without notice. The adapters were written against the versions in the table. When another version
writes something ex-stat does not know, the report says so rather than quietly leaving it out (see
[Adapters](adapters.md#unrecognised-records)).

| Harness | Written against | Format |
|---|---|---|
| Claude (Claude Code and Claude desktop) | Claude Code 2.1.334 | JSON lines, one file per session |
| Codex (CLI and desktop) | 0.173.0-alpha.4.1 | JSON lines, one file per session |
| OpenCode | 2.4.5 | one SQLite database |
| Kimi desktop | 3.2.31, wire protocol 1.5 | JSON lines, one folder per conversation |

## Safety rules

These hold for every adapter, and every change to an adapter must keep them.

- ex-stat never writes to a harness's session data. Log files are opened for reading only.
- The OpenCode database is opened read-only (`mode=ro`). Only the `session_v2`, `session_message` and
  `session_part` tables are read, plus SQLite's list of tables to check the version. The same file holds
  `credential` and `account` tables; ex-stat never queries them.
- From Kimi's folder, ex-stat opens only `state.json` and `agents/main/wire.jsonl` in each conversation
  folder, and `kimi-agent/conversation-titles.json`. It never reads Kimi's token and key files.
- Nothing is sent anywhere.

The one thing ex-stat writes into a harness's folder is the agent skill, and only when you run
`ex-stat skill install` ([command line](cli.md#skill-install)).

## Where each harness keeps its sessions

`~` is your home folder (`%USERPROFILE%` on Windows).

### Claude

- **Sessions:** `~/.claude/projects/<folder>/<session-id>.jsonl`, one file per session.
- **Sub-agents:** `~/.claude/projects/<folder>/<session-id>/subagents/*.jsonl`. Their requests and tool
  calls are counted in the session, marked as sub-agent work.
- **Session id:** the file name without `.jsonl`.
- **Override:** `EX_STAT_CLAUDE_DIR`, the folder that holds `projects/`.
- **Found when** `projects/` exists in that folder.
- **Read when the log has them:** cost and the harness's own token totals (the `cost-state` record),
  the effort setting and request times (`api-request` records), reasoning tokens (per message), titles
  (`custom-title` and `ai-title` records). A log without one of these shows it as "not reported".
- **Listing:** files are taken newest-modified first, and the list is sorted by the time of the first
  prompt.

### Codex

- **Sessions:** `~/.codex/sessions/YYYY/MM/DD/rollout-<time>-<id>.jsonl`.
- **Titles:** `~/.codex/session_index.jsonl`.
- **Session id:** the id at the end of the file name.
- **Override:** `EX_STAT_CODEX_DIR`, the folder that holds `sessions/`.
- **Found when** `sessions/` exists in that folder.
- **Not logged:** cost, and how long each model request took.
- **Not read:** review and sub-agent threads, which Codex writes as separate files. They are not listed
  and their tokens are not in the parent session.
- Codex counts cached tokens inside its input figure. ex-stat subtracts them, so input means uncached
  input as it does for the other harnesses.

### OpenCode

- **Sessions:** one database, `~/.local/share/opencode/opencode.db`, or `$XDG_DATA_HOME/opencode/opencode.db`
  when `XDG_DATA_HOME` is set. OpenCode uses this layout on Windows too.
- **Session id:** the session's id in the database (`ses_...`).
- **Override:** `EX_STAT_OPENCODE_DB`, the database file itself.
- **Found when** the file exists. A database from before OpenCode 2.0 is reported as unsupported and not
  read.
- **Read:** cost per message, request times, the model variant as the effort setting ("default" when
  there is none).
- **Not logged:** reasoning tokens with providers that do not report them (OpenCode stores 0; ex-stat shows
  "not reported" when every request has 0).
- **Not read:** sub-agent sessions, which OpenCode stores as separate sessions with a parent. They are not
  listed and their tokens are not in the parent session. A sub-agent session can still be reported on
  its own by its id.
- The database is live and may be open in OpenCode while ex-stat reads it.

### Kimi desktop

- **Application folder:** `%APPDATA%\kimi-desktop` on Windows, `~/Library/Application Support/kimi-desktop`
  on macOS, `~/.config/kimi-desktop` (or `$XDG_CONFIG_HOME/kimi-desktop`) elsewhere.
- **Sessions:** `<application folder>/daimon-share/daimon/runtime/kimi-code/home/sessions/<folder>/<conversation>/`,
  with the event log in `agents/main/wire.jsonl` and the start time and working folder in `state.json`.
- **Titles:** `<application folder>/kimi-agent/conversation-titles.json`.
- **Session id:** the conversation folder's name.
- **Override:** `EX_STAT_KIMI_DIR`, the application folder (`kimi-desktop`).
- **Found when** the `sessions` folder exists.
- **Not logged:** reasoning tokens and cost.
- **Not read:** sub-agent logs in `agents/` folders other than `main`. When a session has them, the report
  says how many were left out.
- Beside each conversation folder Kimi keeps a small `ctitle-*` session that writes the title. It is not
  listed; its tokens are counted as overhead of the conversation it named.

## Environment variables

| Variable | Points at | Default |
|---|---|---|
| `EX_STAT_CLAUDE_DIR` | the folder that holds `projects/` | `~/.claude` |
| `EX_STAT_CODEX_DIR` | the folder that holds `sessions/` | `~/.codex` |
| `EX_STAT_OPENCODE_DB` | the `opencode.db` file | `~/.local/share/opencode/opencode.db` |
| `EX_STAT_KIMI_DIR` | the `kimi-desktop` application folder | see [Kimi desktop](#kimi-desktop) |
| `EX_STAT_REPORTS_DIR` | where new report folders are made | `Documents/ex-stat` |

A leading `~` in these values is expanded. Use them to read a copy of another machine's logs, or to
point ex-stat at test data. They also move where `ex-stat skill install` writes for Claude, Codex and
Kimi.

`Documents` is the Windows Documents folder (also when it has been moved, for example to OneDrive), the
folder `xdg-user-dir DOCUMENTS` names on Linux, and `~/Documents` otherwise.

The picker keeps a lock file and a log, `ui.lock` and `ui.log`, in `%LOCALAPPDATA%\ex-stat` on Windows,
`~/Library/Application Support/ex-stat` on macOS, and `~/.local/state/ex-stat` (or
`$XDG_STATE_HOME/ex-stat`) elsewhere.
