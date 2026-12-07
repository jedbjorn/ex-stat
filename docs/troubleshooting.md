# Troubleshooting

## A harness says "not found on this machine"

ex-stat looks in each harness's default location ([Supported harnesses](harnesses.md)). If the harness
keeps its data somewhere else, or you are reading a copy, set the matching `EX_STAT_*` variable. Run
`ex-stat list` to see what it finds.

## OpenCode: "from a version before 2.0"

OpenCode 1.x stored chats in different tables. ex-stat reads OpenCode 2.x only.

## OpenCode: "could not be opened"

ex-stat opens the database read-only and waits up to five seconds if it is busy. The text in brackets
is SQLite's own error. Check that the file, or the one `EX_STAT_OPENCODE_DB` names, is an OpenCode
database you can read.

## A chat is missing from the list

- It is older than the list goes. `ex-stat list` shows 20 per harness by default; use `--limit` or
  `--since`. In the picker, press **Show older chats** at the bottom of the dropdown.
- It has no prompt in it, for example a chat that was opened and never used.
- It is a sub-agent thread, a Codex review thread or a Kimi title session. These are not listed; see
  [Supported harnesses](harnesses.md).
- It was started after the list was loaded. Press **Refresh lists** in the picker.

## `ex-stat report` exits with 2 or 3

| Message | What to do |
|---|---|
| `'<id>' has no harness prefix` | Write the id as `claude:<id>`, `codex:<id>`, `opencode:<id>` or `kimi:<id>`. |
| `no <harness> session matches '<id>'` | Check the id with `ex-stat list`. |
| `<id>: <harness> has no session data on this machine` | The harness is not where ex-stat looks; see the first section. |
| `'<prefix>' matches N <harness> sessions: ...` (exit 2) | Give more of the id. |

In all of these, nothing is written.

## `ex-stat report` exits with 4

The report was written, with warnings. Either a chat could not be parsed (it is left out of the tables
and named in the Notes) or some log records were of a type ex-stat does not recognise, so totals may be
incomplete. Use the report, and please report the record types: see
[Reporting an unrecognised record](adapters.md#reporting-an-unrecognised-record).

## The totals differ from the harness's own totals

The report's Notes compare the parsed token totals with the totals Claude and Codex keep themselves. A
chat that was resumed, or is still running, can differ. When Claude's totals are higher on every count,
the difference is requests outside the conversation and is shown as overhead, not as a mismatch.

## The picker

- **It closed itself.** That is by design: it exits five minutes after it last heard from the picker
  page. Start it again. Reports already written stay where they are.
- **"open the picker from the Start menu or with `ex-stat ui`"**. The page address carries a token that
  changes with every start, so an old bookmark or a copied address from an earlier run is refused. Start
  ex-stat again; if it is still running, the existing page opens.
- **The report did not open.** The picker shows the folder it was saved in and an **Open it again**
  button. From the command line, the paths are printed; `--no-open` turns opening off.
- **Its log** is `ui.log` in `%LOCALAPPDATA%\ex-stat` on Windows (other systems:
  [Environment variables](harnesses.md#environment-variables)). The windowed program has nowhere else to
  write errors.

## Windows

- **`ex-stat` is not recognised in a terminal.** Open a new terminal after installing; terminals that
  were already open keep the old `PATH`. If it is still missing, the **Add ex-stat to PATH** option was
  unticked during setup: run the installer again and tick it.
- **SmartScreen shows a notice** for a newly published installer. Check the publisher before opening it;
  [docs/releasing.md](releasing.md#checking-a-download) says how to check a download.
