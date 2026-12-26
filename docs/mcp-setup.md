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

## Install from the official MCP Registry / MCPB bundle

This server is published to the official MCP Registry as `io.github.kestrelq6nb/agent-preflight`:

```bash
# registry metadata (name, version, package download URL and fileSha256)
curl -s "https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.kestrelq6nb/agent-preflight"
```

Every release starting at `v0.7.23` attaches `agent-preflight.mcpb` (a zip containing `manifest.json`,
`mcp_server.py`, `preflight.py`, `README.md` and `LICENSE`):

- Claude Desktop (MCPB-aware): Settings → Extensions → Advanced settings → **Install Extension…** and pick `agent-preflight.mcpb`.
- Manual install: unzip it anywhere and point your client config at the extracted `mcp_server.py`:

```json
{
  "mcpServers": {
    "agent-preflight": {
      "command": "python",
      "args": ["/absolute/path/to/unpacked/mcp_server.py"]
    }
  }
}
```

Rebuild the bundle reproducibly with `python scripts/build_mcpb.py out/agent-preflight.mcpb`; publishing to the
official registry is automated by `.github/workflows/publish-mcp.yml` (GitHub OIDC login via `mcp-publisher`).
