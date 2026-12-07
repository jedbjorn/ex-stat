# Adapters

An adapter reads one harness's session logs and turns each session into the normalized `Session` in
[`src/ex_stat/model.py`](../src/ex_stat/model.py). Everything after the adapter is harness-agnostic:

```
adapters/ (one per harness)  ->  normalized Session  ->  metrics  ->  renderers (HTML, JSON, CSV)
```

Adding a harness means writing one adapter. Fixing a harness after a format change means changing one
adapter. Read [Supported harnesses](harnesses.md) and [Metrics](metrics.md) first; the design and its
reasons are in the [spec](spec.md).

## The interface

[`src/ex_stat/adapters/base.py`](../src/ex_stat/adapters/base.py):

| Member | What it does |
|---|---|
| `name` | The id prefix and the `--harness` value, such as `claude`. |
| `label` | The name people see, such as `Claude`. |
| `available()` | True when the harness has session data on this machine. |
| `problem()` | Why the data is there but cannot be read (for example an unsupported version), or `None`. |
| `discover(since, limit)` | `SessionInfo` rows, newest first. Must be cheap: read only what a list entry needs. |
| `load(local_id)` | Parse one session. `local_id` is the id without its prefix; `self.pick()` resolves a unique prefix. |
| `size(local_id)` | Bytes on disk, to weight the progress bar. 0 if unknown. |

To add a harness:

1. Write `src/ex_stat/adapters/<name>.py` with an `Adapter` subclass.
2. Add it to `ADAPTERS` in [`src/ex_stat/adapters/__init__.py`](../src/ex_stat/adapters/__init__.py). Its
   `name` then works as an id prefix and as a `--harness` and `--target` choice.
3. Put its default location in [`src/ex_stat/paths.py`](../src/ex_stat/paths.py), the only module that
   knows about operating systems, with an `EX_STAT_<NAME>_...` override.
4. Add its label to `HARNESS_LABELS` in [`src/ex_stat/metrics.py`](../src/ex_stat/metrics.py), and its
   skills folder to `targets()` in [`src/ex_stat/skill.py`](../src/ex_stat/skill.py) if it reads skills.
5. Add its tool names to [`src/ex_stat/categories.py`](../src/ex_stat/categories.py) where they are new.
6. Write a synthetic session and tests (below), and document it in [harnesses.md](harnesses.md).

## Rules for an adapter

- **Never write, never send.** Open files for reading only, and databases read-only. Read only the files
  and tables the adapter needs, and never anything that holds credentials. The
  [safety rules](harnesses.md#safety-rules) are not optional.
- **Close what you open**, with `with` blocks. An unclosed handle could keep a harness's data locked.
  The tests run with `-W error`; a file or database left open shows up in their output as a
  `ResourceWarning`, but that does not fail the run, so read the output.
- **`None` means not logged.** A value the harness does not log is `None`, never 0. Only a count of
  things that did not happen is 0. For the three event kinds (compaction, output-limit hit, retry),
  name the ones the harness never logs in `Session.unrecorded_events`, so their counts read
  "not reported".
- **Normalise.** `Request.input` is uncached input, whatever the harness calls it. Reasoning tokens are
  part of output. Times are timezone-aware.
- **Classify tool calls** with `categories.classify()`, so MCP servers and kinds of work line up with the
  other harnesses. A call with no result in the log has `ok=None`.
- **Mark sub-agent work** with `subagent=True` on its requests and tool calls.
- **Account for every record.** Each record type is either handled, listed in the adapter's ignore list
  with the others that carry nothing ex-stat reports, or counted in `Session.unparsed` with
  `base.count()`. Never skip a record silently.
- **Use the harness's own totals** where it keeps any: put them in `harness_totals` for the cross-check,
  and report requests the harness made outside the conversation as `overhead_tokens`.
- **Say what you could not do** in `Session.notes`. They appear in the report's Notes.

## Tests

The tests build small synthetic sessions in each harness's real on-disk format with
[`tests/synth.py`](../tests/synth.py). The record shapes are cut from real logs; every value in them is
invented. Real chat logs never go into this repository: `.gitignore` excludes `*.jsonl`, `*.db` and
`*.sqlite` for that reason.

For a new or changed adapter, add or extend a builder in `tests/synth.py`, with the totals it adds up to
in a module constant, and assert on them in [`tests/test_adapters.py`](../tests/test_adapters.py).

```
uv run python -W error -m unittest discover -s tests
uv run ruff check .
```

[`tests/test_golden.py`](../tests/test_golden.py) checks seven real benchmark sessions against their
known-good numbers. It needs `EX_STAT_GOLDEN_DIR` pointing at a copy of them, which only the maintainer
has; without it those tests are skipped.

To try the command line or the picker on synthetic sessions, write them to a scratch folder with the
builders and point the `EX_STAT_*` variables at it ([Environment variables](harnesses.md#environment-variables)).

## Unrecognised records

When an adapter meets a record type it does not know, it skips the record and counts it. The report is
still written, the chat gets a warning, and `ex-stat report` exits with code 4:

```
ex-stat: warning: claude:7c1d9e52-...: 2 record(s) of a type ex-stat does not recognise were skipped:
brand-new-record (1), system: brand_new_subtype (1). Totals may be incomplete.
```

The same counts are in `report.json` under `unparsed`, and in the report's Notes. The names say where the
record was:

| Harness | Names |
|---|---|
| Claude | `<type>`, `system: <subtype>`, `assistant block: <type>`, `user block: <type>` |
| Codex | `<type>: <payload type>`, `item: <item type>` |
| OpenCode | `message: <type>`, `part: <type>` |
| Kimi | `<type>`, `loop event: <type>` |
| any JSON lines log | `line that is not JSON` |

"Totals may be incomplete" is meant literally. A new record type may be bookkeeping that carries none of
the numbers ex-stat reports, but ex-stat cannot know that until someone looks.

To fix one: find a record of that type, decide whether it carries something the report shows, and then
either handle it or add it to the adapter's ignore list. Either way, add the record to the synthetic
session and a test, so the next format change is caught.

## Reporting an unrecognised record

Open an issue with the **A harness logged something ex-stat did not understand** template. It asks for:

- the ex-stat version (`ex-stat --version`), the harness and its version, and your operating system;
- the warning line. It holds record type names and counts, nothing from the chat.

That is usually enough. If you can, also send the *shape* of one such record: its keys with every value
replaced by its type. This Python script prints it for the first line of a log file that contains the
text you give, keeping only the values of `type` and `subtype` keys:

```python
# shape.py: python shape.py <log file> <record type>
import json
import sys

KEEP = ("type", "subtype")      # record type names are not chat content


def shape(v, key=None):
    if isinstance(v, dict):
        return {k: shape(x, k) for k, x in v.items()}
    if isinstance(v, list):
        return [shape(x) for x in v[:3]]
    if key in KEEP and isinstance(v, str):
        return v
    return type(v).__name__


path, word = sys.argv[1], sys.argv[2]
with open(path, encoding="utf-8") as f:
    for line in f:
        if word in line:
            print(json.dumps(shape(json.loads(line)), indent=2))
            break
```

For the warning above, `python shape.py <session>.jsonl brand_new_subtype` prints:

```json
{
  "type": "system",
  "subtype": "brand_new_subtype",
  "timestamp": "str"
}
```

[Supported harnesses](harnesses.md#where-each-harness-keeps-its-sessions) says where each log file is.
This works for the JSON lines logs of Claude, Codex and Kimi, not for the OpenCode database; for
OpenCode, the type name and the OpenCode version are enough.

Read the output before you post it. Keys are usually field names, but a harness can also key a record by
file path or other data. Never attach a log file or a report: both hold your prompts and the model's
work.
