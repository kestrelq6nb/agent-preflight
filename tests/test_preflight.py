import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import contextlib
import io

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from preflight import (VERSION, HOOK_TEMPLATE, check_file, check_html_links, check_imports,
                       check_links, check_markers, collect_files, is_excluded, main)


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, data):
        path = os.path.join(self.dir, name)
        with open(path, "wb") as handle:
            handle.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        return path

    def test_missing_file_fails_loudly(self):
        path = os.path.join(self.dir, "absent.py")
        errors = check_file(path)
        self.assertEqual(len(errors), 1)
        self.assertIn("cannot read", errors[0])
        self.assertEqual(main([path]), 2)

    def test_valid_python_and_json_pass(self):
        py = self.write("good.py", "def f():\n    return 1\n")
        js = self.write("good.json", '{"ok": true}\n')
        self.assertEqual(check_file(py), [])
        self.assertEqual(check_file(js), [])
        self.assertEqual(main([py, js]), 0)

    def test_broken_python_syntax_fails(self):
        path = self.write("bad.py", "def f(:\n")
        errors = check_file(path)
        self.assertEqual(len(errors), 1)
        self.assertIn("syntax error", errors[0])

    def test_broken_json_fails(self):
        path = self.write("bad.json", "{oops")
        errors = check_file(path)
        self.assertEqual(len(errors), 1)
        self.assertIn("invalid JSON", errors[0])

    def test_invalid_utf8_fails(self):
        path = self.write("bad.txt", b"ok\xff\xfe")
        errors = check_file(path)
        self.assertEqual(len(errors), 1)
        self.assertIn("invalid UTF-8", errors[0])

    def test_utf16_bom_reports_actionable_message(self):
        path = self.write("rules.md", "hello".encode("utf-16"))
        errors = check_file(path)
        self.assertEqual(len(errors), 1)
        self.assertIn("UTF-16 (BOM detected)", errors[0])
        self.assertIn("convert to UTF-8", errors[0])

    def test_utf32_bom_reported_before_utf16(self):
        path = self.write("rules.md", "hello".encode("utf-32"))
        errors = check_file(path)
        self.assertEqual(len(errors), 1)
        self.assertIn("UTF-32 (BOM detected)", errors[0])

    def test_utf16_without_bom_reports_nul_bytes(self):
        path = self.write("rules-nobom.md", "hello".encode("utf-16-le"))
        errors = check_file(path)
        self.assertEqual(len(errors), 1)
        self.assertIn("NUL bytes", errors[0])
        self.assertIn("UTF-16", errors[0])

    def test_max_bytes_rejects_large_file(self):
        path = self.write("big.txt", "a" * 50)
        self.assertEqual(check_file(path, max_bytes=100), [])
        errors = check_file(path, max_bytes=10)
        self.assertEqual(len(errors), 1)
        self.assertIn("exceeds limit", errors[0])

    def test_cli_returns_zero_on_success(self):
        path = self.write("ok.txt", "hello")
        result = subprocess.run([sys.executable, "preflight.py", path],
                                cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn("passed preflight", result.stdout)

    def test_json_mode_reports_errors(self):
        path = self.write("bad.json", "{oops")
        result = subprocess.run([sys.executable, "preflight.py", "--json", path],
                                cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["checked"], 1)
        self.assertIn("invalid JSON", payload["errors"][0])

    def test_jsonl_all_lines_parse(self):
        p = self.write("good.jsonl", '{"a": 1}\n\n{"b": [2, 3]}\n')
        self.assertEqual(check_file(p), [])

    def test_truncated_jsonl_reports_line_number(self):
        p = self.write("bad.jsonl", '{"a": 1}\n{"b": [2, 3}\n{"c": 4}\n')
        errors = check_file(p)
        self.assertEqual(len(errors), 1)
        self.assertIn("invalid JSONL at line 2", errors[0])

    def test_broken_toml_fails(self):
        p = self.write("bad.toml", 'name = "demo"\n[section\nkey = 1\n')
        errors = check_file(p)
        self.assertEqual(len(errors), 1)
        self.assertIn("invalid TOML", errors[0])

    def test_valid_toml_passes(self):
        p = self.write("good.toml", 'name = "demo"\n[section]\nkey = 1\n')
        self.assertEqual(check_file(p), [])

    def test_hook_template_resolves_git_root_and_python_fallback(self):
        self.assertIn("git rev-parse --show-toplevel", HOOK_TEMPLATE)
        self.assertIn("command -v python3", HOOK_TEMPLATE)
        self.assertIn("PY=python", HOOK_TEMPLATE)
        self.assertIn('cd "$ROOT"', HOOK_TEMPLATE)

    def test_dir_mode_checks_supported_files_and_skips_cache_dirs(self):
        root = os.path.join(self.dir, "project")
        os.makedirs(os.path.join(root, "__pycache__"))
        os.makedirs(os.path.join(root, ".git"))
        with open(os.path.join(root, "good.py"), "w", encoding="utf-8") as h:
            h.write("x = 1\n")
        with open(os.path.join(root, "bad.json"), "w", encoding="utf-8") as h:
            h.write("{oops")
        with open(os.path.join(root, "__pycache__", "broken.py"), "w", encoding="utf-8") as h:
            h.write("def (:\n")
        with open(os.path.join(root, ".git", "broken.json"), "w", encoding="utf-8") as h:
            h.write("{oops")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["--dir", root])
        self.assertEqual(code, 2)
        self.assertIn("bad.json", err.getvalue())
        self.assertNotIn("broken.py", err.getvalue())
        self.assertNotIn(".git", err.getvalue())

    def test_dir_mode_json_reports_checked_count(self):
        root = os.path.join(self.dir, "project2")
        os.makedirs(root)
        with open(os.path.join(root, "a.py"), "w", encoding="utf-8") as h:
            h.write("x = 1\n")
        with open(os.path.join(root, "b.toml"), "w", encoding="utf-8") as h:
            h.write('k = "v"\n')
        with open(os.path.join(root, "notes.md"), "w", encoding="utf-8") as h:
            h.write("[ok](a.py)\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["--dir", root, "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["checked"], 3)
        with open(os.path.join(root, "notes.md"), "w", encoding="utf-8") as h:
            h.write("[broken](missing.md)\n")
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = main(["--dir", root, "--check-links"])
        self.assertEqual(code, 2)
        self.assertIn("broken local link", err.getvalue())

    def test_install_hook_writes_executable_script(self):
        git_dir = os.path.join(self.dir, ".git")
        os.makedirs(git_dir)
        old = os.environ.get("GIT_DIR")
        os.environ["GIT_DIR"] = git_dir
        try:
            self.assertEqual(main(["--install-hook"]), 0)
        finally:
            if old is None:
                os.environ.pop("GIT_DIR", None)
            else:
                os.environ["GIT_DIR"] = old
        hook = os.path.join(git_dir, "hooks", "pre-commit")
        self.assertTrue(os.path.isfile(hook))
        self.assertTrue(os.access(hook, os.X_OK))
        with open(hook, encoding="utf-8") as handle:
            self.assertIn("preflight.py", handle.read())



    def test_staged_checks_only_staged_supported_files(self):
        import subprocess
        repo = os.path.join(self.dir, "repo")
        os.makedirs(repo)
        def git(*args):
            return subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True, check=True)
        git("init")
        git("config", "user.email", "t@example.com")
        git("config", "user.name", "T")
        with open(os.path.join(repo, "keep.py"), "w", encoding="utf-8") as h:
            h.write("x = 1\n")
        git("add", "keep.py")
        with open(os.path.join(repo, "broken.py"), "w", encoding="utf-8") as h:
            h.write("def (\n")
        with open(os.path.join(repo, "note.md"), "w", encoding="utf-8") as h:
            h.write("not checked\n")
        git("add", "broken.py", "note.md")
        oldcwd = os.getcwd()
        try:
            os.chdir(repo)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["--staged"])
        finally:
            os.chdir(oldcwd)
        self.assertEqual(code, 2)
        self.assertIn("broken.py", err.getvalue())
        self.assertNotIn("note.md", err.getvalue())
        self.assertNotIn("keep.py", err.getvalue())

    def test_staged_clean_repo_returns_zero_and_json_count(self):
        import subprocess
        repo = os.path.join(self.dir, "repo2")
        os.makedirs(repo)
        subprocess.run(["git", "-C", repo, "init"], capture_output=True, check=True)
        oldcwd = os.getcwd()
        try:
            os.chdir(repo)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["--staged", "--json"])
        finally:
            os.chdir(oldcwd)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue()), {"ok": True, "checked": 0, "errors": []})

    def test_staged_outside_git_fails_loud(self):
        oldcwd = os.getcwd()
        try:
            os.chdir(self.dir)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["--staged"])
        finally:
            os.chdir(oldcwd)
        self.assertEqual(code, 2)
        self.assertIn("git", err.getvalue().lower())



    def test_examples_github_actions_uses_explicit_paths(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, "examples", "github-actions.yml")
        self.assertTrue(os.path.isfile(path))
        with open(path, encoding="utf-8") as h:
            text = h.read()
        self.assertIn("preflight.py --dir", text)
        self.assertNotIn("--staged", text)



    def test_staged_handles_non_ascii_repo_path_and_filename(self):
        import subprocess
        repo = os.path.join(self.dir, "\u4ed3\u5e93")
        os.makedirs(repo)
        def git(*args):
            return subprocess.run(["git", "-C", repo] + list(args), capture_output=True, check=True)
        git("init")
        git("config", "user.email", "t@example.com")
        git("config", "user.name", "T")
        git("config", "core.quotepath", "false")
        fname = "\u6d4b\u8bd5.py"
        with open(os.path.join(repo, fname), "w", encoding="utf-8") as h:
            h.write("x = 1\n")
        git("add", fname)
        oldcwd = os.getcwd()
        try:
            os.chdir(repo)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["--staged", "--json"])
        finally:
            os.chdir(oldcwd)
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["checked"], 1)

    def test_stdin_paths_newline_and_null(self):
        good = os.path.join(self.dir, "good.py")
        bad = os.path.join(self.dir, "bad.json")
        with open(good, "w", encoding="utf-8") as h:
            h.write("x = 1\n")
        with open(bad, "w", encoding="utf-8") as h:
            h.write("{bad}\n")
        class FakeStdin:
            def __init__(self, data):
                self.buffer = io.BytesIO(data.encode("utf-8"))
        old = sys.stdin
        try:
            sys.stdin = FakeStdin(good + "\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["--stdin", "--json"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.getvalue())["checked"], 1)
            sys.stdin = FakeStdin(good + "\0" + bad + "\0")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["-z", "--json"])
            self.assertEqual(code, 2)
            payload = json.loads(out.getvalue())
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["checked"], 2)
        finally:
            sys.stdin = old

    def test_stdin_empty_is_ok(self):
        class FakeStdin:
            buffer = io.BytesIO(b"")
        old = sys.stdin
        try:
            sys.stdin = FakeStdin()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["--stdin", "-z", "--json"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.getvalue()), {"ok": True, "checked": 0, "errors": []})
        finally:
            sys.stdin = old


    @unittest.skipUnless(importlib.util.find_spec("yaml"), "PyYAML not installed")
    def test_yaml_valid_and_invalid(self):
        good = os.path.join(self.dir, "good.yml")
        bad = os.path.join(self.dir, "bad.yaml")
        with open(good, "w", encoding="utf-8") as h:
            h.write("name: demo\nsteps:\n  - run: true\n")
        with open(bad, "w", encoding="utf-8") as h:
            h.write("a: [1, 2\n")
        self.assertEqual(check_file(good), [])
        errs = check_file(bad)
        self.assertEqual(len(errs), 1)
        self.assertIn("invalid YAML", errs[0])

    @unittest.skipUnless(importlib.util.find_spec("yaml"), "PyYAML not installed")
    def test_composite_action_valid(self):
        import yaml
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        action = os.path.join(root, "action.yml")
        self.assertEqual(check_file(action), [])
        with open(action, encoding="utf-8") as h:
            data = yaml.safe_load(h)
        self.assertEqual(data["runs"]["using"], "composite")
        self.assertIn("paths", data["inputs"])
        self.assertTrue(any("preflight.py" in s.get("run", "") for s in data["runs"]["steps"]))

    @unittest.skipUnless(importlib.util.find_spec("yaml"), "PyYAML not installed")
    def test_yaml_custom_tag_is_valid(self):
        mkdocs = os.path.join(self.dir, "mkdocs.yml")
        with open(mkdocs, "w", encoding="utf-8") as h:
            h.write("markdown_extensions:\n  - pymdownx.superfences:\n      format: !!python/name:pymdownx.superfences.fence_code_format\n")
        self.assertEqual(check_file(mkdocs), [])
        bad = os.path.join(self.dir, "bad_tag.yaml")
        with open(bad, "w", encoding="utf-8") as h:
            h.write("x: !!python/name:foo.Bar [1, 2\n")
        errs = check_file(bad)
        self.assertEqual(len(errs), 1)
        self.assertIn("invalid YAML", errs[0])

    def test_check_links_detects_broken_local_target(self):
        good = os.path.join(self.dir, "links.md")
        with open(good, "w", encoding="utf-8") as h:
            h.write("[ok](present.md) [ext](https://example.com/x) [anchor](#top)\n")
        with open(os.path.join(self.dir, "present.md"), "w", encoding="utf-8") as h:
            h.write("ok\n")
        self.assertEqual(check_file(good, check_md_links=True), [])
        with open(good, "w", encoding="utf-8") as h:
            h.write("[bad](missing.md)\n")
        errs = check_file(good, check_md_links=True)
        self.assertEqual(len(errs), 1)
        self.assertIn("broken local link", errs[0])
        self.assertEqual(check_file(good), [])

    def test_mcp_server_handshake_list_and_preflight_call(self):
        import subprocess
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
                "name": "preflight_files", "arguments": {"files": [os.path.join(self.dir, "absent.py")]}}},
        ]
        payload = "\n".join(json.dumps(m) for m in msgs) + "\n"
        proc = subprocess.run(
            [sys.executable, os.path.join(root, "mcp_server.py")],
            input=payload, capture_output=True, encoding="utf-8", errors="replace", check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        replies = [json.loads(l) for l in proc.stdout.splitlines() if l.strip()]
        self.assertEqual(len(replies), 3)
        self.assertEqual(replies[0]["result"]["serverInfo"]["name"], "agent-preflight")
        self.assertEqual(replies[1]["result"]["tools"][0]["name"], "preflight_files")
        self.assertTrue(replies[2]["result"]["isError"])
        report = json.loads(replies[2]["result"]["content"][0]["text"])
        self.assertFalse(report["ok"])
        self.assertIn("file does not exist", report["errors"][0])

    def test_sarif_output_on_failure(self):
        bad = self.write("broken.json", "{oops")
        sarif = os.path.join(self.dir, "preflight.sarif")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = main(["--sarif", sarif, bad])
        self.assertEqual(code, 2)
        with open(sarif, encoding="utf-8") as h:
            report = json.load(h)
        self.assertEqual(report["version"], "2.1.0")
        self.assertEqual(len(report["runs"][0]["results"]), 1)
        self.assertEqual(report["runs"][0]["results"][0]["ruleId"], "fail-loud/preflight")
        self.assertEqual(report["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"], bad)

    def test_sarif_output_on_pass(self):
        good = self.write("ok.json", '{"ok": true}\n')
        sarif = os.path.join(self.dir, "preflight.sarif")
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(["--sarif", sarif, good])
        self.assertEqual(code, 0)
        with open(sarif, encoding="utf-8") as h:
            report = json.load(h)
        self.assertEqual(report["runs"][0]["results"], [])

    def test_markdown_summary_on_failure(self):
        bad = self.write("broken.json", "{oops")
        summary = os.path.join(self.dir, "summary.md")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = main(["--markdown", summary, bad])
        self.assertEqual(code, 2)
        with open(summary, encoding="utf-8") as h:
            text = h.read()
        self.assertIn("- Status: FAIL", text)
        self.assertIn("- Files checked: 1", text)
        self.assertIn("- Errors: 1", text)
        self.assertIn("invalid JSON", text)

    def test_markdown_summary_on_pass(self):
        good = self.write("ok.json", '{"ok": true}\n')
        summary = os.path.join(self.dir, "summary.md")
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(["--markdown", summary, good])
        self.assertEqual(code, 0)
        with open(summary, encoding="utf-8") as h:
            text = h.read()
        self.assertIn("- Status: PASS", text)
        self.assertIn("- Files checked: 1", text)
        self.assertIn("- Errors: 0", text)

    def test_check_links_validates_same_file_anchor(self):
        good = self.write("README.md", "# Quick Start\n\n## Usage Notes\n\n[yes](#usage-notes) [top](#top)\n")
        self.assertEqual(check_links(good, open(good, encoding="utf-8").read()), [])
        bad = self.write("BAD.md", "# Quick Start\n\n[missing](#no-such-section)\n")
        errors = check_links(bad, open(bad, encoding="utf-8").read())
        self.assertEqual(len(errors), 1)
        self.assertIn("broken anchor", errors[0])

    def test_check_links_validates_cross_file_anchor(self):
        os.makedirs(os.path.join(self.dir, "docs"), exist_ok=True)
        target = self.write("docs/Guide.md", "# Install Guide\n\n## Step One\n")
        good = self.write("README.md", "[ok](docs/Guide.md#step-one)\n")
        self.assertEqual(check_links(good, open(good, encoding="utf-8").read()), [])
        bad = self.write("BAD.md", "[nope](docs/Guide.md#step-two)\n")
        errors = check_links(bad, open(bad, encoding="utf-8").read())
        self.assertEqual(len(errors), 1)
        self.assertIn("broken anchor", errors[0])

    def test_exclude_skips_bad_examples_in_dir(self):
        bad_toml = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples", "bad.toml")
        self.assertTrue(os.path.isfile(bad_toml))
        errors = check_file(bad_toml, False)
        self.assertTrue(any("invalid TOML" in e for e in errors), errors)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(SystemExit) as cm:
                main(["--version"])
        self.assertEqual(cm.exception.code, 0)
        self.assertIn("preflight " + VERSION, out.getvalue())
        os.makedirs(os.path.join(self.dir, "examples"), exist_ok=True)
        self.write("examples/good.json", '{"ok": true}\n')
        self.write("examples/bad.json", "{broken\n")
        self.write("README.md", "# Example\n")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = main(["--dir", self.dir, "--exclude", "examples/bad.*"])
        self.assertEqual(code, 0)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = main(["--dir", self.dir])
        self.assertEqual(code, 2)
    def test_check_markers_flags_unfinished_tokens(self):
        good = self.write("good.py", "value = 1  # all done\n")
        self.assertEqual(check_markers(good, open(good, encoding="utf-8").read()), [])
        bad = self.write("BAD.py", "# TODO: wire callback\nvalue = 2\n# FIXME: handle None\n")
        errors = check_markers(bad, open(bad, encoding="utf-8").read())
        self.assertEqual(len(errors), 2)
        self.assertIn("unfinished marker TODO at line 1", errors[0])
        self.assertIn("unfinished marker FIXME at line 3", errors[1])
        self.assertEqual(check_file(bad), [])
        self.assertEqual(len(check_file(bad, None, False, True)), 2)

    def test_check_markers_ignores_code_spans_and_fences(self):
        doc = self.write("GUIDE.md", "# Guide\n\nUse `TODO` as a marker.\n\n```\nFIXME in example\n```\n")
        self.assertEqual(check_markers(doc, open(doc, encoding="utf-8").read()), [])

    def test_ci_dogfoods_check_markers(self):
        ci = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".github", "workflows", "ci.yml")
        with open(ci, encoding="utf-8") as handle:
            self.assertIn("--check-markers", handle.read())

    def test_check_markers_cli_exit_code(self):
        bad = self.write("BAD.json", '{"note": "XXX"}\n')
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = main(["--check-markers", bad])
        self.assertEqual(code, 2)
        good = self.write("good.json", '{"note": "done"}\n')
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = main(["--check-markers", good])
        self.assertEqual(code, 0)




class ContextImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def write(self, rel, content=""):
        full = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        return full

    def test_valid_imports_and_non_import_mentions_pass(self):
        self.write("rules.md", "rule body")
        self.write("docs/style.md", "style")
        md = self.write("CLAUDE.md", "\n".join([
            "Read @./rules.md and @docs/style.md.",
            "Ignore @babel/core @anthropic-ai/sdk and @someone plus `see @missing-inline.md`.",
            "```md",
            "@missing-fenced.md",
            "```",
        ]))
        self.assertEqual(check_imports(md, open(md, encoding="utf-8").read()), [])

    def test_missing_imports_report_exact_lines(self):
        os.makedirs(os.path.join(self.root, "docs"), exist_ok=True)
        md = self.write("CLAUDE.md", "\n".join([
            "ok @README.md is missing so line 1 fails",
            "mentions @alice and @babel/core and contact user@example.com pass",
            "@missing/extra.txt also fails because of txt extension",
        ]))
        errs = check_imports(md, open(md, encoding="utf-8").read())
        self.assertEqual(len(errs), 2, errs)
        self.assertIn("at line 1: @README.md", errs[0])
        self.assertIn("at line 3: @missing/extra.txt", errs[1])

    def test_directory_target_and_root_slash_import(self):
        os.makedirs(os.path.join(self.root, ".git"), exist_ok=True)
        os.makedirs(os.path.join(self.root, "adir"), exist_ok=True)
        self.write("top.md", "root doc")
        md = self.write("sub/CLAUDE.md", "@../adir\n@/top.md\n")
        errs = check_imports(md, open(md, encoding="utf-8").read())
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("context import is not a file at line 1: @../adir", errs[0])

    def test_mdc_and_cli_json_exit_codes(self):
        mdc = self.write("rule.mdc", "---\nalwaysApply: true\n---\nUse @./missing.md\n")
        proc = subprocess.run(
            [sys.executable, "preflight.py", "--check-imports", "--json", mdc],
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, 2)
        data = json.loads(proc.stdout)
        self.assertFalse(data["ok"])
        self.assertTrue(any("missing context import" in e for e in data["errors"]))
        good = self.write("good.md", "No imports here.\n")
        proc2 = subprocess.run(
            [sys.executable, "preflight.py", "--check-imports", good],
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc2.returncode, 0, proc2.stderr)

    def test_import_flag_ignored_for_non_markdown(self):
        j = self.write("conf.json", '{"ref": "@missing.md"}\n')
        self.assertEqual(check_file(j, flag_imports=True), [])


class HtmlCollectionAndHookTests(unittest.TestCase):
    def test_html_and_mdc_included_in_dir_collection_and_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "page.html"), "w", encoding="utf-8") as fh:
                fh.write('<img src="./missing.png">\n')
            with open(os.path.join(tmp, "rule.mdc"), "w", encoding="utf-8") as fh:
                fh.write("rule\n")
            found = {os.path.basename(p) for p in collect_files(tmp)}
            self.assertEqual(found, {"page.html", "rule.mdc"}, found)
            proc = subprocess.run(
                [sys.executable, "preflight.py", "--dir", tmp, "--check-links"],
                cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertIn("broken local asset", proc.stderr)

    def test_hook_regex_covers_html_and_mdc(self):
        m = re.search(r"grep -E '([^']+)'", HOOK_TEMPLATE)
        self.assertIsNotNone(m)
        pattern = m.group(1)
        for name in ("a.py", "b.md", "c.mdc", "d.html", "e.htm", "f.yml"):
            self.assertIsNotNone(re.search(pattern, name), (name, pattern))
        self.assertIsNone(re.search(pattern, "image.png"))


class VersionAndMcpConsistencyTests(unittest.TestCase):
    def test_pyproject_and_mcp_server_versions_match(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "pyproject.toml"), encoding="utf-8") as fh:
            txt = fh.read()
        m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', txt)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), VERSION)
        self.assertIn("## " + VERSION, open(os.path.join(root, "CHANGELOG.md"), encoding="utf-8").read())
        import mcp_server
        init = mcp_server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(init["result"]["serverInfo"]["version"], VERSION)
        props = mcp_server.TOOLS[0]["inputSchema"]["properties"]
        self.assertIn("check_imports", props)
        self.assertIn("check_markers", props)

    def test_mcp_tools_call_check_imports_and_markers(self):
        with tempfile.TemporaryDirectory() as tmp:
            p1 = os.path.join(tmp, "CLAUDE.md")
            with open(p1, "w", encoding="utf-8") as fh:
                fh.write("Import @./does-not-exist.md\nTODO wire this up\n")
            import mcp_server
            resp = mcp_server.handle_message({
                "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "preflight_files",
                           "arguments": {"files": [p1], "check_imports": True, "check_markers": True}},
            })
            result = resp["result"]
            self.assertTrue(result["isError"])
            report = json.loads(result["content"][0]["text"])
            self.assertFalse(report["ok"])
            joined = "\n".join(report["errors"])
            self.assertIn("missing context import", joined)
            self.assertIn("unfinished marker TODO", joined)


if __name__ == "__main__":
    unittest.main()

class ActionExtraArgsTests(unittest.TestCase):
    def test_action_exposes_extra_args(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "action.yml"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("extra-args:", text)
        self.assertIn("${{ inputs.extra-args }}", text)


class VersionConstantTests(unittest.TestCase):
    def test_version_matches_cli_flag(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "preflight.py"), encoding="utf-8") as handle:
            text = handle.read()
        m = re.search(r'^VERSION = "([^"]+)"', text, re.M)
        self.assertIsNotNone(m)
        proc = subprocess.run([sys.executable, os.path.join(root, "preflight.py"), "--version"],
                              capture_output=True, text=True)
        self.assertEqual(proc.stdout.strip(), "preflight " + m.group(1))


class StdinExcludeTests(unittest.TestCase):
    def test_stdin_respects_exclude(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        good = os.path.join(root, "README.md")
        bad = os.path.join(root, "examples", "bad.toml")
        proc = subprocess.run(
            [sys.executable, os.path.join(root, "preflight.py"), "--stdin", "--exclude", "bad.toml"],
            input=(good + "\n" + bad + "\n").encode("utf-8"), capture_output=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("1 file(s) passed", proc.stdout.decode("utf-8", errors="replace"))


class StdinNulExcludeTests(unittest.TestCase):
    def test_stdin_nul_with_exclude_and_unicode_path(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        good = os.path.join(root, "README.md")
        bad = os.path.join(root, "examples", "bad.toml")
        proc = subprocess.run(
            [sys.executable, os.path.join(root, "preflight.py"), "--stdin", "-z", "--exclude", "bad.toml"],
            input=("\0".join([good, bad]) + "\0").encode("utf-8"), capture_output=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        self.assertIn("1 file(s) passed", proc.stdout.decode("utf-8", "replace"))


class ExplicitExcludeTests(unittest.TestCase):
    def test_exclude_applies_to_explicit_files(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        good = os.path.join(root, "README.md")
        bad = os.path.join(root, "examples", "bad.toml")
        proc = subprocess.run(
            [sys.executable, os.path.join(root, "preflight.py"), "--exclude", "bad.toml", good, bad],
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        self.assertIn("1 file(s) passed", proc.stdout.decode("utf-8", "replace"))


class MarkdownLinkInlineCodeTests(unittest.TestCase):
    def test_inline_code_links_are_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            doc = os.path.join(d, "guide.md")
            with open(doc, "w", encoding="utf-8") as fh:
                fh.write("Use `[example](missing.md)` as syntax; see [real](guide.md#top).\n")
            self.assertEqual(check_links(doc, open(doc, encoding="utf-8").read()), [])
            with open(doc, "w", encoding="utf-8") as fh:
                fh.write("Real broken link: [oops](missing.md).\n")
            self.assertTrue(any("broken local link" in e for e in check_links(doc, open(doc, encoding="utf-8").read())))


class ChineseReadmeDocumentsCliFlags(unittest.TestCase):
    def test_all_cli_flags_documented(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        src = open(os.path.join(root, "preflight.py"), encoding="utf-8").read()
        doc = open(os.path.join(root, "README.zh-CN.md"), encoding="utf-8").read()
        flags = sorted(set(re.findall(r'add_argument\(\s*["\'](--[a-z-]+)["\']', src)))
        self.assertTrue(flags)
        missing = [f for f in flags if f not in doc]
        self.assertEqual(missing, [], "undocumented flags in README.zh-CN.md: %s" % ", ".join(missing))


class EnglishReadmeDocumentsCliFlags(unittest.TestCase):
    def test_all_cli_flags_documented(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        src = open(os.path.join(root, "preflight.py"), encoding="utf-8").read()
        doc = open(os.path.join(root, "README.md"), encoding="utf-8").read()
        flags = sorted(set(re.findall(r'add_argument\(\s*["\'](--[a-z-]+)["\']', src)))
        self.assertTrue(flags)
        missing = [f for f in flags if f not in doc]
        self.assertEqual(missing, [], "undocumented flags in README.md: %s" % ", ".join(missing))


class ExcludeCaseTests(unittest.TestCase):
    def test_exclude_is_case_insensitive_on_all_platforms(self):
        self.assertTrue(is_excluded("Examples/Bad.json", ["examples/bad.*"]))
        self.assertTrue(is_excluded("docs/README.MD", ["Docs/*.md"]))
        self.assertFalse(is_excluded("examples/good.json", ["examples/bad.*"]))


class HtmlAssetLinkTests(unittest.TestCase):
    def test_detects_missing_local_asset_and_ignores_external(self):
        with tempfile.TemporaryDirectory() as d:
            doc = os.path.join(d, "page.html")
            with open(os.path.join(d, "style.css"), "w", encoding="utf-8") as fh:
                fh.write("body {}\n")
            with open(doc, "w", encoding="utf-8") as fh:
                fh.write('<link href="style.css"><script src="missing.js"></script><a href="https://example.com/x">ext</a>\n')
            errs = check_html_links(doc, open(doc, encoding="utf-8").read())
            self.assertEqual(len(errs), 1)
            self.assertIn("missing.js", errs[0])
            with open(doc, "w", encoding="utf-8") as fh:
                fh.write('<link href="style.css"><a href="https://example.com/x">ext</a>\n')
            self.assertEqual(check_html_links(doc, open(doc, encoding="utf-8").read()), [])

    def test_repo_docs_html_links_resolve(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for name in ("index.html", "demo.html"):
            doc = os.path.join(root, "docs", name)
            self.assertEqual(check_html_links(doc, open(doc, encoding="utf-8").read()), [])

    def test_fenced_html_examples_are_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            doc = os.path.join(d, "page.html")
            with open(doc, "w", encoding="utf-8") as fh:
                fh.write('<p>Paste <code>&lt;script src="missing.js"&gt;</code> in a fence:</p>\n')
                fh.write('```html\n<script src="missing.js"></script>\n```\n')
            self.assertEqual(check_html_links(doc, open(doc, encoding="utf-8").read()), [])
            with open(doc, "w", encoding="utf-8") as fh:
                fh.write('```html\n<script src="missing.js"></script>\n```\n')
                fh.write('<script src="real-missing.js"></script>\n')
            errs = check_html_links(doc, open(doc, encoding="utf-8").read())
            self.assertEqual(len(errs), 1)
            self.assertIn("real-missing.js", errs[0])


class CliHelpAccuracyTests(unittest.TestCase):
    def test_check_links_help_documents_html_assets(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), self.assertRaises(SystemExit) as ctx:
            main(["--help"])
        self.assertEqual(ctx.exception.code, 0)
        text = buf.getvalue()
        self.assertIn("HTML href/src", text)
        self.assertIn(".md/.html", text)

    def test_pages_index_has_no_parent_relative_links_or_stale_version(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        doc = os.path.join(root, "docs", "index.html")
        text = open(doc, encoding="utf-8").read()
        hrefs = re.findall(r'href="([^"]+)"', text)
        self.assertTrue(hrefs)
        self.assertFalse([h for h in hrefs if h.startswith("../")],
                         "Pages root is docs/; ../ links resolve to 404")
        self.assertIn("v" + VERSION, text)
        self.assertIn("releases/tag/v" + VERSION, text)

    def test_example_workflow_pins_current_version_and_enables_link_checks(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        wf = os.path.join(root, "examples", "github-actions.yml")
        text = open(wf, encoding="utf-8").read()
        self.assertIn("kestrelq6nb/agent-preflight@v" + VERSION, text)
        self.assertEqual(text.count("--check-links"), 2,
                         "both the CLI job and composite action must enable link checks")
        self.assertEqual(text.count("--check-links"), 2,
                         "both the CLI job and composite action must enable link checks")

    def test_docs_pin_current_action_version(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        files = [os.path.join(root, "README.md"), os.path.join(root, "CONTRIBUTING.md"),
                 os.path.join(root, "examples", "github-actions.yml")]
        docs = os.path.join(root, "docs")
        files += [os.path.join(docs, n) for n in os.listdir(docs) if n.endswith(".md")]
        found = 0
        for path in files:
            text = open(path, encoding="utf-8").read()
            for m in re.finditer(r"kestrelq6nb/agent-preflight@v([0-9][0-9A-Za-z.\-]*)", text):
                found += 1
                self.assertEqual(m.group(1), VERSION,
                                 "%s pins stale action ref v%s" % (path, m.group(1)))
        self.assertGreaterEqual(found, 4)
