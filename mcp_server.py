#!/usr/bin/env python3
"""Minimal zero-dependency MCP stdio server exposing fail-loud preflight checks.

Run with:
    python mcp_server.py

It speaks JSON-RPC 2.0 over newline-delimited JSON on stdio (MCP 2024-11-05)
and exposes one tool, `preflight_files`, so a coding agent can verify files
before reading them and fail loud on broken or truncated context.
"""
import json
import sys

from preflight import VERSION, check_file

PROTOCOL_VERSION = "2024-11-05"
TOOLS = [{
    "name": "preflight_files",
    "description": "Check that files exist, decode as UTF-8, and parse by extension; optionally verify local links, context imports, and unfinished markers. Returns a JSON report with exit-style ok flag and errors.",
    "inputSchema": {
        "type": "object",
        "properties": {
            "files": {
                "type": "array",
                "items": {"type": "string"},
                "description": "File paths to verify",
            },
            "max_bytes": {
                "type": "integer",
                "description": "Reject files larger than N bytes",
            },
            "check_links": {
                "type": "boolean",
                "description": "Verify local Markdown links in .md files and asset links in .html files",
                "default": False,
            },
            "check_markers": {
                "type": "boolean",
                "description": "Fail on unfinished work markers (the four marker tokens)",
                "default": False,
            },
            "check_imports": {
                "type": "boolean",
                "description": "Verify local @path context imports in .md/.mdc rule files",
                "default": False,
            },
        },
        "required": ["files"],
    },
}]


def handle_message(message):
    """Return a JSON-RPC response dict, or None for notifications."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    method = message.get("method")
    req_id = message.get("id")
    if method == "notifications/initialized" or method == "notifications/cancelled":
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0", "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "agent-preflight", "version": VERSION},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = message.get("params") or {}
        if params.get("name") != "preflight_files":
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Unknown tool"}}
        args = params.get("arguments") or {}
        files = args.get("files")
        if not isinstance(files, list) or not all(isinstance(f, str) for f in files):
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "files must be a string array"}}
        errors = []
        for path in files:
            errors.extend(check_file(path, args.get("max_bytes"), bool(args.get("check_links")), bool(args.get("check_markers")), bool(args.get("check_imports"))))
        report = {"ok": not errors, "checked": len(files), "errors": errors}
        return {
            "jsonrpc": "2.0", "id": req_id,
            "result": {"content": [{"type": "text", "text": json.dumps(report, ensure_ascii=False)}], "isError": bool(errors)},
        }
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found"}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error: %s" % exc}}
        else:
            reply = handle_message(message)
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
