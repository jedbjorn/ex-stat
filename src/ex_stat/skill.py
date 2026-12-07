"""The skill shipped with ex-stat: a short SKILL.md that tells an AI agent how to use the CLI.

`ex-stat skill install` copies it into the user-level skills folder of each harness found
on the machine. This is the one place ex-stat writes into a harness's folder, and only
when asked to.
"""
from __future__ import annotations

import os
from pathlib import Path

from . import paths

NAME = "ex-stat"

SKILL_MD = """\
---
name: ex-stat
description: Compare AI chat sessions on this machine (Claude, Codex, OpenCode, Kimi) side by side - time, tokens, tool calls, failures, web research, visual checks. Use when asked to compare benchmark runs or models, to report what a model did in a chat session, or to get token, time or tool-call numbers for a session.
---

# ex-stat

`ex-stat` is a command-line tool that reads the chat session logs the AI harnesses keep on
this machine and writes a side-by-side comparison, one column per chat. It is read-only
and local. It reports what happened in each chat, not how good the result is, and it knows
nothing about the task itself.

## Steps

1. List the sessions and pick the ones to compare by **model and start time**. The first
   prompt alone is not enough: benchmark runs usually open with the same prompt.

   ```
   ex-stat list --json
   ex-stat list --json --harness codex --since 2026-12-01 --limit 50
   ```

   Each session has `id`, `harness`, `model`, `started` (UTC), `prompt` (start of the
   first prompt) and `title`. `harnesses` says which harnesses were found on the machine.

2. Build the report. Ids are namespaced by harness and can be mixed in one call.

   ```
   ex-stat report claude:e04f42f5 codex:01a247ed opencode:ses_db26 --json --no-open
   ```

   It prints the paths it wrote: `html`, `json`, `csv`, and a `warnings` list. Pass
   `--no-open` unless the user wants the report opened in their browser, and `-o <folder>`
   to choose where it goes.

3. Read `report.json` for the numbers. It holds everything that is in the HTML. Do not
   scrape the HTML. Each entry of `sessions` has `identity`, `prompts`, `time`, `tokens`,
   `tools`, `visual`, `web`, `outcome`, `timeline`, `not_reported` and `warnings`.

4. Tell the user where `report.html` is, and relay every warning.

## Reading the numbers

- `null` means the harness does not log that number. Say "not reported". Never show it as 0.
- Times are seconds. "Active" time runs from a prompt until the model stopped; idle time
  between prompts is not counted.
- `tokens.input` is uncached input in every harness. `tokens.reasoning` is part of
  `tokens.output`, not added to it. `tokens.overhead_tokens` are requests the harness made
  outside the conversation and are not in any total.
- `tokens.cost_usd` is only what the harness itself logged; ex-stat does not price tokens.
- `output_tokens_per_second` is approximate.
- The whole chat is parsed. `prompts` lists every prompt with its own time, so a short
  warm-up prompt and the real task are both there: pick the one the user means.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | failed; the reason is on stderr |
| 2 | bad arguments |
| 3 | session not found; run `ex-stat list --json` again |
| 4 | the report was written, with warnings: some log records were not recognised or a chat could not be parsed, so totals may be incomplete. Use the report, and pass the warnings on. |

Progress lines go to stderr; stdout holds only the result. `ex-stat --help` has the full reference.
"""


def targets() -> dict[str, tuple[str, Path, Path]]:
    """harness name -> (label, folder that must exist for the harness to be there, skills folder)."""
    home = paths.home()
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    kimi_home = paths.kimi_dir() / "daimon-share" / "daimon" / "runtime" / "kimi-code" / "home"
    return {
        "claude": ("Claude", paths.claude_dir(), paths.claude_dir() / "skills"),
        "codex": ("Codex", paths.codex_dir(), paths.codex_dir() / "skills"),
        "opencode": ("OpenCode", config / "opencode", config / "opencode" / "skills"),
        "kimi": ("Kimi", kimi_home, kimi_home / "skills"),
    }


def install(target: str | None = None) -> dict:
    """Write SKILL.md for one harness, or for every harness found. Returns what was done."""
    installed, skipped = [], []
    for name, (label, root, skills) in targets().items():
        if target and name != target:
            continue
        if not root.is_dir():
            skipped.append(dict(harness=name, label=label, reason=f"not found on this machine ({root})"))
            continue
        path = skills / NAME / "SKILL.md"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(SKILL_MD, encoding="utf-8", newline="\n")
        except OSError as e:
            skipped.append(dict(harness=name, label=label, reason=f"could not write {path}: {e}"))
            continue
        installed.append(dict(harness=name, label=label, path=str(path)))
    return dict(installed=installed, skipped=skipped)
