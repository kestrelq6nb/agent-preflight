# Reusable GitHub Action

Run `agent-preflight` in any workflow to stop broken or truncated context files from reaching a coding agent.

```yaml
name: Agent context check
on: [pull_request]

jobs:
  preflight:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: kestrelq6nb/agent-preflight@v0.7.23
        with:
          paths: "AGENTS.md docs/ .github/workflows/ci.yml"
```

The action exits with code `2` and prints `error: cannot read ...` on unreadable files, or an explicit parse error on broken TOML/YAML/JSON, so the job fails loudly instead of letting the agent continue with empty context.

If you only need a local gate, install the pre-commit hook:

```bash
python preflight.py --install-hook
```
