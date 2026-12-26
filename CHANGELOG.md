# Changelog

## 0.7.23

- Reject files that decode as UTF-8 but contain NUL bytes: a BOM-less UTF-16/UTF-32 instruction file looks exactly like that and previously passed preflight silently. New message `error: <path>: file contains NUL bytes (likely UTF-16 or UTF-32 without BOM); convert to UTF-8`, exit `2`; regression test added.
- Pin every documentation action ref (`README.md`, `docs/ci-recipes.md`, `docs/reusable-action.md`) to the current release and add `test_docs_pin_current_action_version` so docs cannot drift behind `VERSION`.

## 0.7.22

- Accept YAML files that use custom tags (e.g. MkDocs' `!!python/name:...`) instead of failing with `invalid YAML`: unknown tags are parsed structurally after `safe_load` rejects them; genuinely malformed YAML still fails.
- Add a regression test for custom YAML tags and one for malformed tagged YAML.

## 0.7.21

- Report UTF-16 and UTF-32 files by BOM with an actionable message (`file is UTF-16 (BOM detected); convert to UTF-8`) instead of a generic `invalid UTF-8 at byte 0`.
- Add tests for UTF-16 and UTF-32 BOM detection; adjust the plain invalid-UTF-8 test fixture so it no longer looks like a UTF-16 BOM.

## 0.7.20

- Update `examples/github-actions.yml` to pass `--check-links` in both the direct CLI job and the composite action (`extra-args`), and pin the composite action example to `v0.7.20` instead of the stale `v0.6.0`.
- Add a regression test that keeps the example workflow's pinned tag in sync with `VERSION` and verifies `--check-links` appears in both jobs.

## 0.7.19

- Fix broken relative links on the GitHub Pages landing page (`docs/index.html`): `../` links resolved to 404 under the `docs/` Pages root and now point to absolute GitHub repository URLs; update the stale `v0.5.4` version badge and `v0.7.15` "latest release" link, and document HTML/Markdown hook coverage.

## 0.7.18

- Fix stale `--check-links` CLI help text: it now states that both local Markdown links and HTML `href`/`src` assets in `.md`/`.html` files are verified (documented since 0.7.15 but `--help` still said Markdown-only).

## 0.7.17

- `--check-links` now ignores fenced code blocks (` ``` ` and `~~~`) in `.html` documents, matching Markdown/Marker/Import checks; HTML usage examples embedded in documentation no longer trigger false broken-asset errors.

## 0.7.16

- Add `--check-imports` to verify local `@path` context imports in `.md` and `.mdc` rule files (`CLAUDE.md`, `AGENTS.md`, Cursor rules); skips fenced code blocks, inline code spans, email addresses, and npm package scopes.
- Include `.html`, `.htm`, and `.mdc` in `CHECK_EXTS` and the pre-commit hook file filter so `--dir`, `--staged`, and the hook reach HTML files for `--check-links` and Cursor `.mdc` rules (`.html` previously worked only for explicitly listed file arguments).
- Sync `pyproject.toml` and MCP `serverInfo.version` with `preflight.VERSION` (previously `0.5.4` and `0.7.0`), expose `check_markers` and `check_imports` in the MCP `preflight_files` tool, and add regression tests for version consistency.

## 0.7.15

- `--check-links` validates local `href`/`src` asset paths in `.html` documents and fixed a stale release link in `docs/index.html`.

## 0.7.14

- `--exclude` matching is case-insensitive across platforms (`fnmatchcase` on lowercased paths).

## 0.7.13

- `--check-links` ignores example links inside inline code spans; READMEs document all CLI flags.

## 0.7.12

- `--exclude` now applies uniformly to all file sources, including explicit `FILE` arguments.

## 0.7.11

- Verify NUL-separated UTF-8 `--stdin -z` path lists with `--exclude` on non-ASCII Windows paths.

## 0.7.10

- `--exclude` now also applies to `--stdin`/`-z` path lists so hook pipelines can skip fixtures cleanly.

## 0.7.9

- Add `docs/ci-recipes.md` with six copy-pasteable CI/hook/stdin/exclude/byte-budget recipes and link it from `README.md`.

## 0.7.8

- Release consistency test: `--version` output is asserted against the `VERSION` constant so tag bumps cannot drift.

## 0.7.7

- Composite action gains `extra-args` so workflows can opt into `--check-links`, `--check-markers`, `--exclude`, and other flags through the action without editing scripts.

## 0.7.6

- Add `--check-markers` to fail loud on unfinished work markers (`TODO`, `FIXME`, `XXX`, `HACK`) across `--dir`, `--staged`, `--stdin` and explicit file modes, so incomplete handoff files are caught before context is passed to a coding agent; ignores inline code spans and fenced code blocks so documentation can describe the gate without self-triggering; adds Pattern 4 to `docs/fail-loud-patterns.md`; 37 Python tests + 5 Node tests total.

## 0.7.4

- Add repeatable `--exclude GLOB` to skip matching paths or basenames under `--dir` and `--staged`, so intentional negative fixtures no longer break full-tree checks, and `--version` reporting `preflight 0.7.4`; 34 Python tests + 5 Node tests total.

## 0.7.3

- `--check-links` now validates GitHub-style heading anchors for same-file and cross-file Markdown links (`#top` and `#L123` remain valid); 33 Python tests + 5 Node tests total.

## 0.7.2

- Add `--markdown PATH` to emit a PASS/FAIL summary with file and error counts for CI job summaries; wire it into CI next to SARIF; 31 Python tests + 5 Node tests total.

## 0.6.0

- Validate `.yaml` and `.yml` files with `yaml.safe_load` when PyYAML is installed (skip gracefully otherwise); update pre-commit hook regex and docs.
- Add 1 unit test (24 Python tests + 5 Node tests total).
- CI matrix tests Python 3.10–3.13; fall back to `tomli` on Python 3.10 so broken TOML fails loud on every supported version.
- Add issue templates (bug report, feature request) and a pull request template.
- Add a composite GitHub Action (`action.yml`) with `paths` input, reusable workflow docs, and an example job; 25 Python tests + 5 Node tests total.
- Add `--check-links` to fail loud on broken local Markdown links in `.md` context files; 26 Python tests + 5 Node tests total.
- Add zero-dependency MCP stdio server (`mcp_server.py`) exposing `preflight_files`, client setup docs, and handshake/tool-call tests; 27 Python tests + 5 Node tests total.
- Include `.md` in supported extensions and run `--check-links` from the installed pre-commit hook; 27 Python tests + 5 Node tests total.
- Add `--sarif PATH` to emit a SARIF 2.1.0 report for GitHub code scanning, wired into CI with `upload-sarif@v3`; 29 Python tests + 5 Node tests total.

## 0.5.6

- Add `--stdin` (and `-z` for NUL-separated paths) so any file-list pipeline can be gated without shell word splitting; empty input exits 0 with `checked=0`.
- Add 2 unit tests (23 Python tests + 5 Node tests total).

## 0.5.5

- Add `docs/fail-loud-patterns.md` with three silent-failure patterns and pre-tool hook recipes for Claude Code, Codex CLI and Cursor.
- Link the new guide from both READMEs.

## 0.5.4

- Fix `--staged` crashing on Windows non-ASCII repository paths or filenames (git subprocess now decoded with UTF-8 instead of locale GBK, and empty `rev-parse` stdout handled as exit 2).
- Add regression test for non-ASCII repo directory and filename.

## 0.5.3

- Add `--staged` to check only git staged `.py`/`.json`/`.jsonl`/`.toml` files (`git diff --cached --diff-filter=ACMR`), exiting 0 when nothing is staged and 2 outside a git work tree.
- Document `--staged` vs CI `--dir` usage in both READMEs.


## 0.5.2

- Installed pre-commit hook now resolves the git root via `git rev-parse --show-toplevel` and falls back from `python3` to `python`, so it works from subdirectories and on Windows/git-bash.
- Added 1 unit test for the hook template (17 Python tests + 5 Node tests total).

## 0.5.1

- Added `pyproject.toml` so the package installs with `pip install .` / `pipx install .` and exposes the `agent-preflight` console script; wheel build verified.
- Docs landing page now shows the `pip install .` / `pipx install .` install line and `agent-preflight` CLI example.
- README: added CI and Pages badges plus links to the live demo and docs site.
- README: added "Use in a coding-agent pipeline" section with exit-code handling.
- Repository topics and homepage URL configured for discoverability.

## 0.5.0

- Added `--dir DIR --json` to recursively check every supported file
  (`.py`, `.json`, `.jsonl`, `.toml`) under a directory, skipping `.git`,
  `__pycache__`, `node_modules`, and hidden directories.
- Added 2 unit tests for directory mode (15 Python tests + 5 Node tests total).

## 0.4.0

- Added `.jsonl` per-line JSON validation (reports the first broken line number).
- Added `.toml` validation via stdlib `tomllib` (skipped cleanly on Python < 3.11).
- Pre-commit hook now also covers staged `.jsonl` and `.toml` files.
- Added 4 unit tests for JSONL/TOML (13 Python tests total).

## 0.3.1

- Upgraded `docs/demo.html` to a real in-browser checker driven by `docs/preflight_web.js`
  (JSON parse, Python bracket/string balance, `--max-bytes` UTF-8 byte length).
- Added 5 Node built-in tests (`tests/test_preflight_web.js`) and wired them into CI.
- Added `README.zh-CN.md` and linked it from the English README and Pages landing page.

## 0.3.0

- Added `--install-hook` to install a git pre-commit hook checking staged `.py`/`.json` files.
- Added unit test for hook installation (9 tests total).

## 0.2.0

- Added `--json` machine-readable output (`{"ok": bool, "checked": int, "errors": [...]}`).
- Added `docs/index.html` landing page and a GitHub Pages deployment workflow.
- Added unit test for JSON error reporting (8 tests total).

## 0.1.0

- Initial `preflight.py` with fail-loud checks for missing files, unreadable files,
  invalid UTF-8, Python syntax errors, JSON syntax errors, and `--max-bytes`.
- 7 unit tests, CI workflow, MIT license.
