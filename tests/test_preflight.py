import json
import os
import subprocess
import sys
import tempfile
import unittest
import contextlib
import io

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from preflight import HOOK_TEMPLATE, check_file, main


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
        path = self.write("bad.txt", b"\xff\xfe")
        errors = check_file(path)
        self.assertEqual(len(errors), 1)
        self.assertIn("invalid UTF-8", errors[0])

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
            h.write("ignore me\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["--dir", root, "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["checked"], 2)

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


if __name__ == "__main__":
    unittest.main()
