# Contributing to ex-stat

Issues and focused pull requests are welcome. For a larger change, open an issue first so we can agree
on the approach before you write it.

## Never share real chats

Session logs are private conversations. Do not put a real chat log, a report made from one, a prompt, a
session id or a path from a real session in an issue, a pull request, a test or a fixture. Tests use
synthetic sessions with invented values ([tests/synth.py](tests/synth.py)). When ex-stat misreads a log,
the issue templates ask for the record type names and, at most, the shape of a record with its values
removed; [docs/adapters.md](docs/adapters.md#reporting-an-unrecognised-record) shows how.

## Set up

You need [uv](https://docs.astral.sh/uv/). It installs a suitable Python (3.12 or newer) if you have none.

```
git clone https://github.com/jedbjorn/ex-stat
cd ex-stat
uv run python -W error -m unittest discover -s tests      # tests
uv run ruff check .                                       # lint
uv run ex-stat --help
```

CI runs the same two checks on Windows and Linux, with Python 3.12 and 3.14. Both must pass.

To try a change by hand without touching your own chats, write synthetic sessions to a scratch folder
with the builders in `tests/synth.py` and point the `EX_STAT_*` variables at it
([docs/harnesses.md](docs/harnesses.md#environment-variables)).

## What a change must keep

- **Standard library only** at runtime. `dependencies` in `pyproject.toml` stays empty.
- **Read-only and local.** Nothing writes to a harness's session data or sends anything anywhere. The
  [safety rules](docs/harnesses.md#safety-rules) apply to every adapter.
- **"not reported", never 0.** A number a harness does not log is `None` in the code, `null` in JSON.
- **A stable command line.** Agents and scripts depend on the `--json` shapes and the exit codes. Add
  keys rather than rename or remove them.
- **Pinned actions.** Every GitHub Action in a workflow is pinned to a full commit SHA;
  `tests/test_packaging.py` checks it.

Adding or fixing a harness adapter is covered in [docs/adapters.md](docs/adapters.md).

## Pull requests

- One change per pull request, with tests for new behaviour.
- Update the docs in the same pull request when behaviour changes: the [README](README.md) and
  [docs/](docs/README.md).
- Write the way the docs are written: plain words, short sentences.

Releases are made by the maintainer from version tags; see [docs/releasing.md](docs/releasing.md). Each
release's notes are in [docs/releases/](docs/releases/).

## License

By contributing you agree that your contribution is licensed under the [MIT License](LICENSE).

Taking part in this project means following the [Code of Conduct](CODE_OF_CONDUCT.md).
