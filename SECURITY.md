# Security

## Reporting a problem

Report security problems privately, through GitHub's private vulnerability reporting: the
**Security** tab of this repository, then **Report a vulnerability**
(<https://github.com/jedbjorn/ex-stat/security/advisories/new>). Do not open a public issue for them.

Please include the ex-stat version (`ex-stat --version`), your operating system, and the steps that show
the problem. Use synthetic data: never attach a real chat log or a report made from one.

## Supported versions

Fixes go into the latest release.

## What counts

ex-stat reads private chat logs, so these are security problems:

- anything that makes ex-stat write to a harness's session data, or send anything off the machine;
- reading what it must not: the OpenCode `credential` and `account` tables, Kimi's token and key files,
  or anything else beyond the session data described in
  [docs/harnesses.md](docs/harnesses.md#safety-rules);
- the picker answering requests from another machine, or without its token;
- content from a chat log running as script in `report.html` or the picker page;
- a problem with the installer or its signature (see [docs/releasing.md](docs/releasing.md)).
