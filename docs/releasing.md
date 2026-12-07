# Releasing ex-stat

A release is one Windows installer, `ex-stat-setup-<version>.exe`, plus `SHA256SUMS`, built by GitHub
Actions from a commit on `main`. Only a pushed version tag is signed and published.

## Release workflow

1. Set the version in `pyproject.toml` and in `src/ex_stat/__init__.py`, and write
   `docs/releases/v<version>.md`. Merge to `main` and wait for CI to pass.
2. Optional rehearsal: **Actions → Release → Run workflow** on a branch. It builds the same installer
   unsigned, installs and checks it, and leaves it as the `release` artifact. It publishes nothing.
3. Push the tag: `v<version>-rc.N` for a signed prerelease, `v<version>` for the release. The Version job
   checks the tag against `pyproject.toml`, that the tagged commit is on `main`, and that the release
   notes exist.
4. When the run is green the release is on GitHub with the installer and `SHA256SUMS` attached.

## What the Windows job does

`.github/workflows/_build.yml`, on a GitHub-hosted Windows machine:

1. Runs the tests.
2. **Bundle**: PyInstaller builds one folder with two programs that share one runtime: `ex-stat.exe`
   (console, the command line) and `ex-stat-ui.exe` (windowed, the picker).
3. **Pack**: Inno Setup (a pinned download, checked by SHA-256) packs that folder into the installer.
4. **Verify**: `packaging/windows/verify.ps1` installs it silently, then checks the installed programs
   against the build, the Start menu shortcut, the `PATH` entry, the uninstall entry, the command line
   (`--version`, `list --json`, exit code 3 for a missing session) and the picker (it starts, answers
   only with its token, and a second launch finds the first). It then uninstalls and checks that the
   folder, shortcut, uninstall entry and `PATH` are back as they were.

On a tag the job joins the `signing` environment, exchanges its GitHub OIDC token for Azure Artifact
Signing access, and signs between those steps: the two programs after Bundle, the uninstaller before
Inno Setup embeds it, and the installer after Pack. Each signing step logs in again, because the
credential is short-lived. The Python runtime files keep their own publishers' signatures.

Verify then requires a valid, timestamped Authenticode signature from **AnJ Arch-Tech LLC** on both
programs, the uninstaller and the installer. A manual run requires the same files to be unsigned. The
publisher name is the `$Signer` constant in `packaging/windows/verify.ps1`.

## One-time setup for this repository

The workflows only run in `jedbjorn/ex-stat`. Signing needs, in that repository:

- an environment named `signing`, limited to tags matching `v*`, with these variables:
  `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `SIGNING_ENDPOINT`, `SIGNING_ACCOUNT`,
  `SIGNING_PROFILE`;
- a federated credential on the Entra application that holds the signing role, with the subject
  `repo:jedbjorn@267177294/ex-stat@1487638354:environment:signing`. The account uses immutable OIDC
  subjects, so the owner and repository ids are part of it; read the prefix with
  `gh api repos/jedbjorn/ex-stat/actions/oidc/customization/sub`.

If Azure login returns `AADSTS70021`, the job is not in `signing`, the event is not a pushed `v*` tag, or
that federated credential does not match this repository.

## Checking a download

`Get-AuthenticodeSignature .\ex-stat-setup-<version>.exe` should return `Valid` and show
AnJ Arch-Tech LLC. On Linux or macOS, `sha256sum -c SHA256SUMS` next to the downloaded installer.

## Building on your own Windows machine

```
./packaging/windows/tools.ps1 -Work build\tools        # pinned Inno Setup; add the folder it prints to PATH
./packaging/windows/build.ps1 -Phase All               # unsigned: bundle, pack, install, check, uninstall
```

It needs [uv](https://docs.astral.sh/uv/), or pass `-Python <python.exe>` for a Python that has
PyInstaller. The result is `dist\ex-stat-setup-<version>.exe`. The Verify phase installs and removes a
real copy, so it refuses to run where ex-stat is already installed; use `-Phase Bundle` and `-Phase Pack`
alone there.
