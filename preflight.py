#!/usr/bin/env python3
"""Fail-loud preflight checks for coding-agent file tasks.

Usage:
    python preflight.py FILE [FILE ...]
    python preflight.py --max-bytes 200000 FILE [FILE ...]
    python preflight.py --dir src/ --json
    python preflight.py --install-hook
     python preflight.py --staged --json
     python preflight.py --dir . --sarif preflight.sarif
    python preflight.py --check-links --markdown summary.md README.md
    python preflight.py --dir . --exclude 'examples/bad.*'
     git diff --cached --name-only -z | python preflight.py --stdin -z

Checks: file exists and is readable, valid UTF-8, and (by extension)
.py syntax, .json parse, .jsonl per-line parse, .toml parse, .yaml/.yml parse.

Exit codes:
    0  all files exist, decode as UTF-8, and parse according to extension
    2  one or more checks failed (each failure printed to stderr)
"""
import argparse
import ast
import fnmatch
import json
import os
import re
import stat
import subprocess
import sys
from urllib.parse import unquote

CHECK_EXTS = (".py", ".json", ".jsonl", ".toml", ".yaml", ".yml", ".md", ".mdc", ".html", ".htm")
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".mypy_cache", ".pytest_cache"}
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
HTML_ATTR_RE = re.compile(r"""(?:href|src)\s*=\s*["']([^"']+)["']""", re.I)
HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
IMPLICIT_ANCHORS = {"top"}


def _yaml_permissive_loader(yaml):
    """Return a cached SafeLoader subclass that tolerates unknown YAML tags.

    YAML lets documents use application-specific tags such as MkDocs'
    ``!!python/name:...``; PyYAML's ``safe_load`` rejects those as unknown
    constructors. Unknown tags are parsed structurally instead so valid YAML
    with custom tags does not fail preflight.
    """
    cls = getattr(_yaml_permissive_loader, "_cached", None)
    if cls is not None:
        return cls

    class _Loader(yaml.SafeLoader):
        pass

    def _construct_unknown(loader, suffix, node):
        if isinstance(node, yaml.ScalarNode):
            return loader.construct_scalar(node)
        if isinstance(node, yaml.SequenceNode):
            return loader.construct_sequence(node, deep=True)
        if isinstance(node, yaml.MappingNode):
            return loader.construct_mapping(node, deep=True)
        return None

    _Loader.add_multi_constructor("", _construct_unknown)
    _yaml_permissive_loader._cached = _Loader
    return _Loader


def heading_slug(text):
    """Return a GitHub-style anchor slug for a Markdown heading."""
    slug = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE).strip().lower()
    slug = re.sub(r"\s+", "-", slug)
    return re.sub(r"-{2,}", "-", slug)


def heading_slugs(text):
    """Return all anchor slugs defined by ATX headings in a Markdown document."""
    return {heading_slug(m.group(1)) for m in (HEADING_RE.match(line) for line in text.splitlines()) if m}


def check_links(path, text):
    """Return errors for broken local markdown links in a Markdown document."""
    errors = []
    base = os.path.dirname(os.path.abspath(path))
    own_slugs = heading_slugs(text) if path.lower().endswith(".md") else set()
    slug_cache = {}
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        # Inline code spans show example syntax, not real document links.
        code_free = re.sub(r"`[^`]*`", "", line)
        for match in MD_LINK_RE.finditer(code_free):
            target = match.group(1).strip().strip("<>")
            if not target or target.startswith(("http://", "https://", "mailto:", "tel:")) or "://" in target:
                continue
            file_part, _, fragment = target.partition("#")
            file_part = unquote(file_part.strip())
            fragment = unquote(fragment.strip().lower())
            if not file_part and not fragment:
                continue
            if file_part:
                resolved = (
                    os.path.join(os.getcwd(), file_part.lstrip("/"))
                    if file_part.startswith("/") else os.path.join(base, file_part)
                )
                if not os.path.exists(resolved):
                    errors.append("error: %s: broken local link at line %d: %s" % (path, lineno, file_part))
                    continue
                if not fragment or not resolved.lower().endswith(".md"):
                    continue
                with open(resolved, "r", encoding="utf-8", errors="replace") as handle:
                    slugs = slug_cache.setdefault(resolved, heading_slugs(handle.read()))
            else:
                slugs = own_slugs
            if fragment and fragment not in IMPLICIT_ANCHORS and not re.match(r"^l\d+$", fragment):
                if fragment not in slugs:
                    errors.append("error: %s: broken anchor at line %d: #%s" % (path, lineno, fragment))
    return errors



def check_html_links(path, text):
    """Return errors for broken local href/src paths in an HTML document."""
    errors = []
    base = os.path.dirname(os.path.abspath(path))
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        # Inline script/style examples are not real asset references.
        code_free = re.sub(r"`[^`]*`|<code[^>]*>.*?</code>", "", line)
        for match in HTML_ATTR_RE.finditer(code_free):
            target = match.group(1).strip().strip("<>")
            if (not target or target.startswith(("http://", "https://", "mailto:", "tel:", "data:", "#"))
                    or "://" in target):
                continue
            file_part = unquote(target.partition("#")[0].strip())
            if not file_part:
                continue
            resolved = (
                os.path.join(os.getcwd(), file_part.lstrip("/"))
                if file_part.startswith("/") else os.path.join(base, file_part)
            )
            if not os.path.exists(resolved):
                errors.append("error: %s: broken local asset at line %d: %s" % (path, lineno, file_part))
    return errors



DEFAULT_MARKERS = ("TODO", "FIXME", "XXX", "HACK")
MARKER_RE = re.compile(r"\b(?:TODO|FIXME|XXX|HACK)\b")


def check_markers(path, text):
    """Return errors for unfinished work markers in a file."""
    errors = []
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        # Inline code spans document markers rather than leaving them in the work.
        code_free = re.sub(r"`[^`]*`", "", line)
        match = MARKER_RE.search(code_free)
        if match:
            errors.append("error: %s: unfinished marker %s at line %d" % (path, match.group(0), lineno))
    return errors


IMPORT_EXTS = (".md", ".mdc", ".txt", ".rst")
IMPORT_TOKEN_RE = re.compile(r"(?<![\w.])@([^\s<>\"'`()\[\]]+)")


def _project_root(path):
    cur = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.isdir(os.path.join(cur, ".git")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return os.getcwd()
        cur = parent


def _resolve_import(path, target):
    if target.startswith("~"):
        resolved = os.path.expanduser(target)
    elif target.startswith("/") or target.startswith("\\"):
        if os.path.isfile(target):
            return os.path.normpath(target)
        resolved = os.path.join(_project_root(path), target.lstrip("/\\"))
    else:
        base = os.path.dirname(os.path.abspath(path))
        resolved = os.path.join(base, target)
    return os.path.normpath(resolved)


def _is_import_candidate(path, tok):
    if not tok or "@" in tok:
        return False
    norm = tok.lower().replace("\\", "/")
    if norm.startswith(("./", "../", "~/", "/")):
        return True
    if os.path.splitext(norm)[1] in IMPORT_EXTS:
        return True
    if "/" in norm:
        first_seg = norm.split("/", 1)[0]
        if first_seg in (".", "..", "~"):
            return True
        base = os.path.dirname(os.path.abspath(path))
        return os.path.isdir(os.path.join(base, first_seg))
    return False


def check_imports(path, text):
    """Return errors for missing local @path context imports in Markdown rule files."""
    errors = []
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        code_free = re.sub(r"`[^`]*`", "", line)
        for match in IMPORT_TOKEN_RE.finditer(code_free):
            tok = match.group(1).rstrip(",;:!?")
            if tok.endswith("."):
                tok = tok[:-1]
            if not _is_import_candidate(path, tok):
                continue
            resolved = _resolve_import(path, tok)
            if os.path.exists(resolved) and not os.path.isfile(resolved):
                errors.append("error: %s: context import is not a file at line %d: @%s" % (path, lineno, tok))
            elif not os.path.isfile(resolved):
                errors.append("error: %s: missing context import at line %d: @%s" % (path, lineno, tok))
    return errors


def check_file(path, max_bytes=None, check_md_links=False, flag_markers=False, flag_imports=False):
    """Return a list of error strings for a single file (empty means pass)."""
    errors = []
    if not os.path.isfile(path):
        return ["error: cannot read %s: file does not exist" % path]
    if max_bytes is not None:
        size = os.path.getsize(path)
        if size > max_bytes:
            errors.append("error: %s: %d bytes exceeds limit %d" % (path, size, max_bytes))
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError as exc:
        return ["error: cannot read %s: %s" % (path, exc)]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
            return ["error: %s: file is UTF-32 (BOM detected); convert to UTF-8" % path]
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            return ["error: %s: file is UTF-16 (BOM detected); convert to UTF-8" % path]
        return ["error: %s: invalid UTF-8 at byte %d" % (path, exc.start)]
    if "\x00" in text:
        return ["error: %s: file contains NUL bytes (likely UTF-16 or UTF-32 without BOM); convert to UTF-8" % path]
    ext = os.path.splitext(path)[1].lower()
    if ext == ".py":
        try:
            ast.parse(text, filename=path)
        except SyntaxError as exc:
            errors.append("error: %s: syntax error at line %d: %s" % (path, exc.lineno, exc.msg))
    elif ext == ".json":
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            errors.append("error: %s: invalid JSON at line %d: %s" % (path, exc.lineno, exc.msg))
    elif ext == ".jsonl":
        for lineno, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append("error: %s: invalid JSONL at line %d: %s" % (path, lineno, exc.msg))
                break
    elif ext == ".toml":
        try:
            import tomllib
        except ImportError:
            try:
                import tomli as tomllib
            except ImportError:
                tomllib = None
        if tomllib is not None:
            try:
                tomllib.loads(text)
            except tomllib.TOMLDecodeError as exc:
                errors.append("error: %s: invalid TOML: %s" % (path, exc))
    elif ext in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError:
            yaml = None
        if yaml is not None:
            try:
                yaml.safe_load(text)
            except yaml.YAMLError:
                # Tags such as MkDocs' !!python/name:... are valid YAML but
                # unknown to safe_load; fall back to structural parsing.
                try:
                    yaml.load(text, Loader=_yaml_permissive_loader(yaml))
                except yaml.YAMLError as exc:
                    errors.append("error: %s: invalid YAML: %s" % (path, exc))
    if check_md_links and ext in (".md", ".mdc"):
        errors.extend(check_links(path, text))
    if check_md_links and ext in (".html", ".htm"):
        errors.extend(check_html_links(path, text))
    if flag_markers:
        errors.extend(check_markers(path, text))
    if flag_imports and ext in (".md", ".mdc"):
        errors.extend(check_imports(path, text))
    return errors


HOOK_TEMPLATE = """#!/usr/bin/env sh
# Installed by preflight.py --install-hook
set -e
ROOT=$(git rev-parse --show-toplevel)
FILES=$(git diff --cached --name-only --diff-filter=ACMR | grep -E '\\.(py|json|jsonl|toml|yaml|yml|md|mdc|html|htm)$' || true)
if [ -n "$FILES" ]; then
    if command -v python3 >/dev/null 2>&1; then
        PY=python3
    else
        PY=python
    fi
    (cd "$ROOT" && "$PY" preflight.py --check-links $FILES)
fi
"""


def install_hook():
    """Install a pre-commit hook that runs preflight on staged supported files."""
    git_dir = os.environ.get("GIT_DIR")
    if git_dir is None and os.path.isdir(".git"):
        git_dir = ".git"
    if git_dir is None:
        print("error: not inside a git work tree", file=sys.stderr)
        return 2
    hook_path = os.path.join(git_dir, "hooks", "pre-commit")
    os.makedirs(os.path.dirname(hook_path), exist_ok=True)
    with open(hook_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(HOOK_TEMPLATE)
    os.chmod(hook_path, os.stat(hook_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print("ok: installed %s" % hook_path)
    return 0


def collect_files(root):
    """Return sorted supported files under root, skipping generated/cache dirs."""
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(filenames):
            if name.lower().endswith(CHECK_EXTS):
                found.append(os.path.join(dirpath, name))
    return found


def is_excluded(path, patterns, root=None):
    """Return True when path matches any --exclude glob (relative path or basename)."""
    if not patterns:
        return False
    abs_path = os.path.abspath(path)
    rels = []
    for base_dir in ([os.path.abspath(root)] if root else []) + [os.getcwd()]:
        try:
            rels.append(os.path.relpath(abs_path, base_dir).replace("\\", "/"))
        except ValueError:
            continue
    if not rels:
        rels = [abs_path.replace("\\", "/")]
    base = os.path.basename(path)
    for pattern in patterns:
        pat = pattern.replace("\\", "/")
        for rel in rels:
            # Case-insensitive on every platform: fnmatch.fnmatch delegates case folding
            # to os.path.normcase, so Windows and Linux CI would otherwise disagree.
            rel_l, base_l, pat_l = rel.lower(), base.lower(), pat.lower()
            if (fnmatch.fnmatchcase(rel_l, pat_l) or fnmatch.fnmatchcase(base_l, pat_l)
                    or fnmatch.fnmatchcase(rel_l, pat_l.rstrip("/") + "/*")):
                return True
    return False


def write_sarif(path, errors):
    """Write a SARIF 2.1.0 report for GitHub code scanning integration."""
    results = []
    for line in errors:
        msg = line[7:] if line.startswith("error: ") else line
        uri, sep, detail = msg.partition(": ")
        results.append({
            "ruleId": "fail-loud/preflight",
            "level": "error",
            "message": {"text": detail.strip() if sep else msg},
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": uri if sep else ""}}}],
        })
    report = {
        "$schema": "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/main/sarif-2.1/schema/sarif-schema-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {
                "driver": {
                    "name": "agent-preflight",
                    "informationUri": "https://github.com/kestrelq6nb/agent-preflight",
                    "rules": [{
                        "id": "fail-loud/preflight",
                        "shortDescription": {"text": "Context file failed preflight"},
                        "help": {"text": "Repair readability, UTF-8, syntax, size, or local links before reading this file."},
                    }],
                }
            },
            "results": results,
        }],
    }
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def write_markdown(path, errors, checked):
    """Write a Markdown report suitable for GitHub Actions job summaries."""
    ok = not errors
    lines = [
        "## agent-preflight summary",
        "",
        "- Status: %s" % ("PASS" if ok else "FAIL"),
        "- Files checked: %d" % checked,
        "- Errors: %d" % len(errors),
    ]
    if errors:
        lines.append("")
        lines.extend("- `%s`" % line for line in errors)
    lines.append("")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines))


VERSION = "0.7.23"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Fail-loud preflight for coding-agent file tasks")
    parser.add_argument("--version", action="version", version="preflight " + VERSION)
    parser.add_argument("--max-bytes", type=int, default=None, help="reject files larger than N bytes")
    parser.add_argument("--check-links", action="store_true",
                        help="verify local Markdown links and HTML href/src assets in .md/.html files")
    parser.add_argument("--check-markers", action="store_true",
                        help="fail on unfinished work markers (TODO/FIXME/XXX/HACK) in checked files")
    parser.add_argument("--check-imports", action="store_true",
                        help="verify local @path context imports in .md/.mdc rule files")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON results")
    parser.add_argument("--sarif", metavar="PATH", default=None, help="write a SARIF 2.1.0 report to PATH")
    parser.add_argument("--markdown", metavar="PATH", default=None, help="write a Markdown summary report to PATH")
    parser.add_argument("--exclude", metavar="GLOB", action="append", default=[],
                        help="skip matching paths or basenames (repeatable; applies to all file sources)")
    parser.add_argument("--dir", metavar="DIR", default=None, help="check all supported files under DIR recursively")
    parser.add_argument("--install-hook", action="store_true", help="install a git pre-commit hook")
    parser.add_argument("--staged", action="store_true", help="check staged git files (respects --diff-filter=ACMR)")
    parser.add_argument("--stdin", action="store_true", help="read file paths from stdin (newline-separated, or NUL with -z)")
    parser.add_argument("-z", "--null", action="store_true", help="NUL-separated paths for --stdin")
    parser.add_argument("files", nargs="*", help="files to verify")
    args = parser.parse_args(argv)
    if args.install_hook:
        return install_hook()
    if args.sarif and not (args.stdin or args.null or args.staged or args.dir or args.files):
        write_sarif(args.sarif, [])
        if args.markdown:
            write_markdown(args.markdown, [], 0)
        if args.json:
            print(json.dumps({"ok": True, "checked": 0, "errors": []}, ensure_ascii=False))
        else:
            print("ok: 0 file(s) passed preflight")
        return 0
    if args.stdin or args.null:
        raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")
        sep = "\0" if args.null else "\n"
        args.files = [p.rstrip("\r") for p in raw.split(sep) if p and p.strip() and not is_excluded(p, args.exclude)]
        if not args.files:
            if args.sarif:
                write_sarif(args.sarif, [])
            if args.markdown:
                write_markdown(args.markdown, [], 0)
            if args.json:
                print(json.dumps({"ok": True, "checked": 0, "errors": []}, ensure_ascii=False))
            else:
                print("ok: 0 file(s) passed preflight")
            return 0
    if args.staged:
        try:
            top = subprocess.run(
                ["git", "rev-parse", "--show-toplevel"],
                capture_output=True, encoding="utf-8", errors="replace", check=False,
            )
        except OSError as exc:
            print("error: git not available: %s" % exc, file=sys.stderr)
            return 2
        if top.returncode != 0 or not (top.stdout or "").strip():
            print("error: not inside a git work tree", file=sys.stderr)
            return 2
        root_dir = top.stdout.strip()
        diff = subprocess.run(
            ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"],
            cwd=root_dir, capture_output=True, encoding="utf-8", errors="replace", check=False,
        )
        if diff.returncode != 0:
            print("error: git diff --cached failed", file=sys.stderr)
            return 2
        staged = []
        for rel in diff.stdout.split("\0"):
            if rel and rel.lower().endswith(CHECK_EXTS):
                full = os.path.join(root_dir, rel)
                if not is_excluded(full, args.exclude):
                    staged.append(full)
        args.files = staged
        errors = []
        for path in args.files:
            errors.extend(check_file(path, args.max_bytes, args.check_links, args.check_markers, args.check_imports))
        if args.sarif:
            write_sarif(args.sarif, errors)
        if args.markdown:
            write_markdown(args.markdown, errors, len(args.files))
        if args.json:
            print(json.dumps({"ok": not errors, "checked": len(args.files), "errors": errors}, ensure_ascii=False))
        else:
            for line in errors:
                print(line, file=sys.stderr)
            if not errors:
                print("ok: %d staged file(s) passed preflight" % len(args.files))
        return 2 if errors else 0
    if args.dir is not None:
        if not os.path.isdir(args.dir):
            print("error: cannot read directory %s: not a directory" % args.dir, file=sys.stderr)
            return 2
        args.files = [p for p in collect_files(args.dir) if not is_excluded(p, args.exclude, args.dir)]
        if not args.files:
            print("error: no supported files under %s" % args.dir, file=sys.stderr)
            return 2
    if args.exclude:
        args.files = [p for p in args.files if not is_excluded(p, args.exclude)]
    if not args.files:
        parser.error("provide at least one FILE, --dir DIR, or --install-hook")
    errors = []
    for path in args.files:
        errors.extend(check_file(path, args.max_bytes, args.check_links, args.check_markers, args.check_imports))
    if args.sarif:
        write_sarif(args.sarif, errors)
    if args.markdown:
        write_markdown(args.markdown, errors, len(args.files))
    if args.json:
        print(json.dumps({"ok": not errors, "checked": len(args.files), "errors": errors}, ensure_ascii=False))
    else:
        for line in errors:
            print(line, file=sys.stderr)
        if not errors:
            print("ok: %d file(s) passed preflight" % len(args.files))
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
