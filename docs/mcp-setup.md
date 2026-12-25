# MCP server (stdio)

`mcp_server.py` is a zero-dependency MCP server (JSON-RPC 2.0 over newline-delimited JSON on stdio, protocol `2024-11-05`). It exposes `preflight_files` so an agent can fail loud on broken or truncated context files before reading them.

## Tool schema

```json
{
  "name": "preflight_files",
  "arguments": {
    "files": ["AGENTS.md", "CLAUDE.md"],
    "max_bytes": 200000,
    "check_links": true,
    "check_imports": true,
    "check_markers": true
  }
}
```

Returns `{"ok": bool, "checked": int, "errors": [...]}` in a text content block; `isError` is true when any check failed.

## Client configuration

Claude Code / Codex CLI / Cursor (`mcp.json` or `settings.json`):

```json
{
  "mcpServers": {
    "agent-preflight": {
      "command": "python",
      "args": ["/absolute/path/to/agent-preflight/mcp_server.py"]
    }
  }
}
```

Then ask the agent to call `preflight_files` on `AGENTS.md` and `docs/*.md` before starting a file task.

## Smoke test

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  | python mcp_server.py
```
