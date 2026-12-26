# CI Recipes

Copy-pasteable configurations for `agent-preflight` in GitHub Actions.

## 1. Fail loud on link rot and unfinished markers

```yaml
- name: Preflight docs
  uses: kestrelq6nb/agent-preflight@v0.7.22
  with:
    paths: "README.md CONTRIBUTING.md docs/*.md"
    extra-args: "--check-links --check-markers"
```

## 2. Gate only staged files in a commit hook

```bash
python preflight.py --staged --check-markers --check-links
```

Exit code `2` means a finding; `0` means clean. Hook output is short by design so it never hits the agent harness 10,000-character hook limit.

## 3. Limit output for agent harness hooks

```bash
python preflight.py --staged --json report.json --max-bytes 10000
```

If the report would exceed the byte budget, the process exits `2` instead of silently truncating.

## 4. Check a whole directory while excluding fixtures

```bash
python preflight.py --dir . --exclude 'examples/bad.*' --exclude 'CHANGELOG.md' --check-markers
```

## 5. Validate streamed content (stdin)

```bash
cat HANDOFF.md | python preflight.py --stdin --check-markers
```

## 6. Pin a version in CI

```bash
python preflight.py --version   # preflight 0.7.9
```

`--version` is asserted against the `VERSION` constant in the test suite so release tags cannot drift.
