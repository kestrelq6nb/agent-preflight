# agent-preflight

[![CI](https://github.com/kestrelq6nb/agent-preflight/actions/workflows/ci.yml/badge.svg)](https://github.com/kestrelq6nb/agent-preflight/actions/workflows/ci.yml)
[![Pages](https://github.com/kestrelq6nb/agent-preflight/actions/workflows/pages.yml/badge.svg)](https://github.com/kestrelq6nb/agent-preflight/actions/workflows/pages.yml)

A tiny fail-loud preflight checker for coding-agent file tasks.

[中文说明](README.zh-CN.md) · [Live demo](https://kestrelq6nb.github.io/agent-preflight/demo.html) · [Docs](https://kestrelq6nb.github.io/agent-preflight/)

Most coding-agent failures are not model failures: an unreadable file, a truncated
UTF-8 stream, or invalid JSON silently becomes empty context, and the agent
keeps guessing. `preflight.py` stops the run with a concrete error instead.

## Quickstart

```bash
pip install .                          # or: pipx install . ; exposes `agent-preflight`
agent-preflight README.md tests/test_preflight.py
python preflight.py README.md tests/test_preflight.py
python preflight.py --max-bytes 200000 config.json
python preflight.py --dir src/ --json           # walk a directory recursively
python preflight.py --json README.md tests/test_preflight.py
python preflight.py --install-hook     # git pre-commit hook for staged .py/.json/.jsonl/.toml/.yaml/.yml
python preflight.py --staged           # check staged supported files now (exit 0 when nothing is staged)
python preflight.py --check-links --sarif preflight.sarif docs/*.md  # SARIF 2.1.0 for GitHub code scanning
python preflight.py --check-links --markdown summary.md docs/*.md   # Markdown summary for CI job summaries
python preflight.py --check-links --dir . --exclude 'examples/bad.*' # skip intentional negative fixtures
python preflight.py --check-markers --staged                        # fail on TODO/FIXME/XXX/HACK before handoff
python preflight.py --check-imports CLAUDE.md AGENTS.md              # verify local @path context imports resolve
git diff --cached --name-only -z | python preflight.py --stdin -z  # pipe any file list
```

Exit codes: `0` when every file passes, `2` when any check fails (human-readable details on stderr, or a JSON object on stdout with `--json`). `--sarif PATH` writes a SARIF 2.1.0 report without changing the exit code, so CI can both gate the run and upload annotations with `github/codeql-action/upload-sarif@v3`. `--markdown PATH` writes a PASS/FAIL summary with file and error counts for `$GITHUB_STEP_SUMMARY`.

## Use in a coding-agent pipeline

Run the checker before an agent reads its inputs; a non-zero exit stops the run with the exact path and line instead of feeding empty context to the model:

```bash
python preflight.py AGENTS.md src/config.json || exit 2
```

- Exit `0`: every file passed, hand the files to the agent.
- Exit `2`: at least one file failed; print stderr to the user (or parse stdout with `--json`).

## Checks

| Condition | Result |
|---|---|
| File missing or unreadable | `error: cannot read <path>: ...`, exit `2` |
| Invalid UTF-8 | `error: <path>: invalid UTF-8 at byte N`, exit `2` |
| UTF-16 or UTF-32 file (BOM) | `error: <path>: file is UTF-16 (BOM detected); convert to UTF-8`, exit `2` |
| `.py` syntax error | `error: <path>: syntax error at line N: ...`, exit `2` |
| `.json` parse error | `error: <path>: invalid JSON at line N: ...`, exit `2` |
| `.jsonl` truncated line | `error: <path>: invalid JSONL at line N: ...`, exit `2` |
| `.toml` parse error | `error: <path>: invalid TOML: ...`, exit `2` |
| `.yaml`/`.yml` parse error | `error: <path>: invalid YAML: ...`, exit `2` |
| `.yaml`/`.yml` with custom tags (e.g. MkDocs `!!python/name:...`) | accepted: unknown tags are parsed structurally, no error |
| File decodes as UTF-8 but contains NUL bytes (BOM-less UTF-16/UTF-32) | `error: <path>: file contains NUL bytes (likely UTF-16 or UTF-32 without BOM); convert to UTF-8`, exit `2` |
| Size over `--max-bytes` | `error: <path>: N bytes exceeds limit M`, exit `2` |
| Broken local Markdown link with `--check-links` | `error: <path>: broken local link at line N: <target>`, exit `2` |
| Broken Markdown heading anchor with `--check-links` | `error: <path>: broken anchor at line N: #<slug>`, exit `2` |
| Unfinished marker with `--check-markers` | `error: <path>: unfinished marker TODO at line N`, exit `2` |
| Broken local HTML `href`/`src` with `--check-links` | `error: <path>: broken local asset at line N: <target>`, exit `2` |
| Missing context import with `--check-imports` | `error: <path>: missing context import at line N: @<target>`, exit `2` |

## Example output

```console
$ python preflight.py examples/good.json examples/good.py examples/good.yaml
ok: 2 file(s) passed preflight
$ echo $?
0

$ python preflight.py examples/bad.json
error: examples/bad.json: invalid JSON at line 3: Illegal trailing comma before end of array
$ echo $?
2

$ python preflight.py --json examples/bad.json
{"ok": false, "checked": 1, "errors": ["error: examples/bad.json: invalid JSON at line 3: Illegal trailing comma before end of array"]}
```

## Examples

```bash
python preflight.py examples/good.json examples/good.py   # exit 0
python preflight.py examples/bad.json                     # exit 2, invalid JSON
python preflight.py examples/bad.yaml                     # exit 2, invalid YAML
python preflight.py --dir tests --json                    # exit 0, checked=1
```

`--staged` reads `git diff --cached --name-only --diff-filter=ACMR` inside the repository
and checks only staged `.py`, `.json`, `.jsonl`, `.toml`, `.yaml`, `.yml`, `.md`, `.mdc`, `.html`, and `.htm` files. Outside a git work tree it
exits `2` with an error on stderr instead of passing silently. Note that a fresh CI checkout
has an empty index, so in CI prefer `--dir src` or pass changed files from `git diff` explicitly.

`--stdin` reads paths from standard input (newline-separated, or NUL-separated with `-z`),
so any pipeline that produces a file list can be gated without shell word splitting.
An empty input exits `0` with `checked=0`, matching `--staged`.
`--exclude GLOB` (repeatable) applies uniformly to every file source: `--dir`, `--staged`,
`--stdin`/`-z`, and explicit `FILE` arguments. All three of `--check-links`, `--check-markers`, and `--check-imports`
skip fenced code blocks and inline code spans, so example syntax in docs does not trigger
false positives. `--version` prints `preflight <VERSION>`, and CI assertions can pin that
single VERSION constant so docs and releases cannot drift silently.

The optional pre-commit hook runs the same checks on staged `.py`, `.json`,
`.jsonl`, `.toml`, `.yaml`, `.yml`, `.md`, `.mdc`, `.html`, and `.htm` files
(including `--check-links` on Markdown and HTML), so malformed input never
reaches your agent or your commit history.

With `--check-imports`, `.md` and `.mdc` files (such as `CLAUDE.md`, `AGENTS.md`,
or `.cursor/rules/*.mdc`) are checked for local context imports written as `@path`:
where those imports point and whether they resolve:

- A token after `@` is checked when it starts with `./`, `../`, `/`, or `~/`, ends
  in `.md`, `.mdc`, `.txt`, or `.rst`, or is a `dir/file` path whose leading
  directory exists next to the importing file.
- That rule ignores npm scopes (`@babel/core`), handles (`@alice`), and emails
  (`user@example.com`). Bare extensionless filenames like `@README` are skipped
  too — write `@./README` or `@README.md` to check them explicitly.
- Relative targets resolve next to the importing file, `~/...` resolves under
  your home directory, and a leading `/` resolves under the repository root
  (nearest `.git` directory) unless it is an existing absolute file path.

```bash
python preflight.py --check-imports CLAUDE.md .cursor/rules/project.mdc
```

For Markdown context files (`AGENTS.md`, `docs/*.md`), add `--check-links` to
fail loud on broken relative links and heading anchors, so agents never follow a dead file reference:

```bash
python preflight.py --check-links AGENTS.md docs/*.md
```

## Interactive demo

Open `docs/demo.html` (also published via GitHub Pages) to run the same rules
in the browser against pasted file contents. See `docs/preflight_web.js` and
`tests/test_preflight_web.js`.

For agent-CLI hook recipes (Claude Code, Codex CLI, Cursor) and the three silent
failure patterns this tool guards against, read
[docs/fail-loud-patterns.md](docs/fail-loud-patterns.md).

## MCP server

Let coding agents self-check their own context files through MCP stdio:

```bash
python mcp_server.py
```

The zero-dependency server exposes `preflight_files`; see
[docs/mcp-setup.md](docs/mcp-setup.md) for client configuration and a smoke test.

Published on the official MCP Registry as `io.github.kestrelq6nb/agent-preflight` (since v0.7.23).
Release pages also carry a ready-to-install `agent-preflight.mcpb` bundle for MCPB-aware clients
(Claude Desktop etc.), and `mcpb/manifest.json` in this repository is the bundle manifest.

## GitHub Action

Gate pull requests in any repository with the composite action in `action.yml`:

```yaml
- uses: kestrelq6nb/agent-preflight@v0.7.23
  with:
    paths: "AGENTS.md docs/ .github/workflows/ci.yml"
```

See [docs/reusable-action.md](docs/reusable-action.md) for the full workflow.

## Tests

```bash
python -m unittest discover -s tests -v
node --test tests/test_preflight_web.js
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the contribution checklist.
Security reports: [SECURITY.md](SECURITY.md). Citation metadata: [CITATION.cff](CITATION.cff).

## Where this comes from

- [openai/codex#70803](https://github.com/openai/codex/issues/70803) — a UTF-16 `AGENTS.md` written from PowerShell reaches the model with NULs between the letters, and the run keeps going.
- [google-gemini/gemini-cli#31067](https://github.com/google-gemini/gemini-cli/issues/31067) — `GEMINI.md` and its imports saved as UTF-16 arrive broken.

Both are the same failure mode this checker gates: the file never reaches the model intact, yet nothing stops the run. BOM'd UTF-16/UTF-32 gets an explicit message, and v0.7.23 also rejects the BOM-less case where the bytes decode as UTF-8 but contain NULs.

## License

MIT

## Documentation

- [CI Recipes](docs/ci-recipes.md)
