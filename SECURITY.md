# Security Policy

## Supported versions

The latest released version (`0.5.0`) receives fixes. Older minor versions are not maintained.

## Reporting a vulnerability

Do not open a public issue for a security problem. Use GitHub's private vulnerability reporting
(Security → Report a vulnerability) on the repository, including:

- affected version and command,
- a minimal input that reproduces the issue,
- expected vs. actual behavior.

`preflight.py` is a local fail-loud checker: it reads only the files you pass (or files under
`--dir DIR`), writes no files except the git hook created by `--install-hook`, and makes no
network requests.
