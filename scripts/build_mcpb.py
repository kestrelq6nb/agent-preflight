#!/usr/bin/env python3
"""Build the MCPB bundle (zip with manifest.json + server sources) and print its sha256."""
import hashlib
import json
import pathlib
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
BUNDLE_FILES = ["manifest.json", "mcp_server.py", "preflight.py", "README.md", "LICENSE"]


def build(out_path):
    manifest_path = ROOT / "mcpb" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    out_path = pathlib.Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(manifest_path, "manifest.json")
        for name in BUNDLE_FILES[1:]:
            archive.write(ROOT / name, name)
    digest = hashlib.sha256(out_path.read_bytes()).hexdigest()
    return out_path, digest


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "agent-preflight.mcpb")
    path, digest = build(out)
    print(f"{path} sha256={digest}")


if __name__ == "__main__":
    main()
