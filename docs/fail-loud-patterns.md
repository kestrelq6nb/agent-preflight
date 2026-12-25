# Fail-loud patterns for coding agents

Most coding-agent incidents are not model failures. They are input failures that
look like success: a missing file becomes an empty string, a truncated UTF-8
stream becomes replacement characters, a stale staged copy becomes "the current
file". The agent then confidently reasons over nothing.

`agent-preflight` is a 2-line gate that turns those silent failures into an exit
code `2` with a concrete path and line.

## Pattern 1: missing file becomes empty context

```bash
# Bad: agent reads an empty variable and improvises
CONTEXT=$(cat "$AGENTS_FILE" 2>/dev/null)

# Good: stop before the agent starts
python preflight.py "$AGENTS_FILE" || exit 2
CONTEXT=$(cat "$AGENTS_FILE")
```

## Pattern 2: truncated UTF-8 or broken JSONL

A half-written JSONL line is valid "text" but invalid structured data. Running
the checker on staged files before commit catches it at the source:

```bash
python preflight.py --staged
```

`--staged` uses `git diff --cached --name-only --diff-filter=ACMR -z` and decodes
git output as UTF-8, so non-ASCII paths on Windows work without a GBK crash.

## Pattern 3: duplicated instruction files drift

When two tools each read their own `AGENTS.md`, no file says which version wins.
Keep one contract in the repo and let a pre-commit hook enforce it:

```bash
python preflight.py --install-hook
```

## Pattern 4: unfinished markers become "done" handoffs

A file with `TODO`, `FIXME`, `XXX`, or `HACK` can still parse cleanly and be
handed to the next agent as if the work were finished. The opt-in marker gate
fails loud with the exact token and line before that handoff:

```bash
python preflight.py --check-markers --staged
```

Combine it with `--dir` or `--stdin -z` in CI when a repo wants to forbid
unfinished markers in context documents, and use `--exclude` to allow known
negative fixtures.

## Wiring into agent CLIs

Any agent runner that supports a pre-tool hook can call the checker with the
target file list:

```bash
# Generic pre-read gate (Claude Code, Codex CLI, Cursor, custom harnesses)
agent-preflight "$@" || exit 2
```

For JSON-consuming wrappers, `--json` returns a single parseable object:

```json
{"ok": false, "checked": 1, "errors": ["error: examples/bad.json: invalid JSON at line 3: ..."]}
```

## What it deliberately does not do

- It does not rewrite or repair files; failing loudly is the point.
- It does not run linters or security scanners; it validates that inputs are
  readable, decodable, and syntactically well-formed before the agent reads them.
- It does not silently pass outside a git work tree with `--staged`; it exits `2`.

See [README.md](../README.md) for the full CLI and [docs/demo.html](demo.html)
for the browser version of the same rules.
