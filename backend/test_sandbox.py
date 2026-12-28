import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sandbox


class SandboxTests(unittest.TestCase):
    def test_apply_suggested_code_preserves_newline(self):
        result = sandbox.apply_suggested_code(
            "def add(a, b):\r\n    return a - b\r\n",
            2,
            "    return a + b",
        )
        self.assertEqual(
            result,
            "def add(a, b):\r\n    return a + b\r\n",
        )

    @patch.object(sandbox, "_run_command")
    def test_python_workspace_passes_compile_tests_and_lint(self, run_command):
        run_command.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="",
            stderr="",
        )

        result = sandbox._verify_python_workspace(
            Path("/tmp"),
            "app.py",
            Path("/tmp/python"),
        )

        self.assertEqual(result["verification_status"], "passed")
        self.assertEqual(run_command.call_count, 3)

    @patch.object(sandbox, "_run_command")
    def test_pytest_exit_5_is_treated_as_no_tests(self, run_command):
        run_command.side_effect = [
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.CompletedProcess([], 5, "", "no tests collected"),
            subprocess.CompletedProcess([], 0, "", ""),
        ]

        result = sandbox._verify_python_workspace(
            Path("/tmp"),
            "app.py",
            Path("/tmp/python"),
        )

        self.assertEqual(result["verification_status"], "passed")

    def test_noop_suggestion_is_rejected(self):
        content = "def add(a, b):\n    return a + b\n"
        result = sandbox.verify_suggested_code(
            filename="app.py",
            original_content=content,
            line_number=2,
            suggested_code="    return a + b",
            changed_files=[{"filename": "app.py", "content": content}],
            repo_files=[],
        )
        self.assertEqual(result["verification_status"], "failed")
        self.assertIn("no-op", result["verification_error"])

    def test_missing_original_content_is_unavailable_not_retried(self):
        result = sandbox.verify_suggested_comments(
            [
                {
                    "filename": "app.py",
                    "line": 2,
                    "category": "logic",
                    "suggested_code": "return 1",
                }
            ],
            [{"filename": "app.py", "content": ""}],
            [],
        )
        self.assertEqual(result[0]["verification_status"], "unavailable")

    @patch("code_indexer.has_syntax_errors", return_value=None)
    def test_non_python_without_parser_is_unavailable(self, _syntax):
        result = sandbox._verify_non_python_syntax("app.rb", "def f; end")
        self.assertEqual(result["verification_status"], "unavailable")

    @patch("shutil.which", return_value="/usr/bin/node")
    @patch("subprocess.run")
    @patch("code_indexer.has_syntax_errors", return_value=None)
    def test_js_falls_back_to_node_syntax_check(self, _syntax, run, _which):
        run.return_value = subprocess.CompletedProcess([], 0, "", "")
        result = sandbox._verify_non_python_syntax("app.js", "function f() {}")
        self.assertEqual(result["verification_status"], "passed")
        self.assertTrue(run.call_args.args[0][0] == "node")

    @patch("code_indexer.has_syntax_errors", return_value=False)
    def test_non_python_valid_syntax_passes(self, _syntax):
        result = sandbox._verify_non_python_syntax("app.js", "function f() {}")
        self.assertEqual(result["verification_status"], "passed")

    @patch("code_indexer.has_syntax_errors", return_value=True)
    def test_non_python_invalid_syntax_fails(self, _syntax):
        result = sandbox._verify_non_python_syntax("app.js", "function f(")
        self.assertEqual(result["verification_status"], "failed")

    @patch.object(sandbox, "_run_command")
    def test_ruff_ignores_preexisting_issues_and_flags_new_ones(self, run_command):
        existing = json.dumps(
            [
                {
                    "code": "F401",
                    "message": "`os` imported but unused",
                    "location": {"row": 2, "column": 1},
                }
            ]
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            (workspace / "app.py").write_text("x = 1\nimport os\n", encoding="utf-8")
            run_command.side_effect = [
                subprocess.CompletedProcess([], 0, "", ""),
                subprocess.CompletedProcess([], 5, "no tests collected", ""),
                subprocess.CompletedProcess([], 1, existing, ""),
                subprocess.CompletedProcess([], 1, existing, ""),
            ]
            result = sandbox._verify_python_workspace(
                workspace,
                "app.py",
                Path("python"),
                original_content="x = 1\nimport os\n",
            )
            self.assertEqual(result["verification_status"], "passed")

            new_issue = json.dumps(
                json.loads(existing)
                + [
                    {
                        "code": "S105",
                        "message": "Possible hardcoded password",
                        "location": {"row": 3, "column": 1},
                    }
                ]
            )
            run_command.side_effect = [
                subprocess.CompletedProcess([], 0, "", ""),
                subprocess.CompletedProcess([], 5, "no tests collected", ""),
                subprocess.CompletedProcess([], 1, existing, ""),
                subprocess.CompletedProcess([], 1, new_issue, ""),
            ]
            result = sandbox._verify_python_workspace(
                workspace,
                "app.py",
                Path("python"),
                original_content="x = 1\nimport os\n",
            )
            self.assertEqual(result["verification_status"], "failed")
            self.assertIn("S105", result["verification_error"])

    def test_verify_python_workspace_can_skip_pytest(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            (workspace / "app.py").write_text("x = 1\n", encoding="utf-8")
            with patch.object(sandbox, "_run_command") as run_command:
                run_command.return_value = subprocess.CompletedProcess([], 0, "", "")
                result = sandbox._verify_python_workspace(
                    workspace,
                    "app.py",
                    Path("python"),
                    original_content="x = 1\n",
                    run_tests=False,
                )
        self.assertEqual(result["verification_status"], "passed")
        commands = [call.args[0] for call in run_command.call_args_list]
        self.assertFalse(any("pytest" in command for command in commands))
        self.assertTrue(any("py_compile" in command for command in commands))

    @patch.object(sandbox, "_get_shared_python_executable")
    @patch.object(sandbox, "_run_command")
    def test_hosted_mode_verification_never_creates_venv_or_runs_pytest(
        self,
        run_command,
        get_shared_python,
    ):
        run_command.return_value = subprocess.CompletedProcess([], 0, "", "")
        content = "def add(a, b):\n    return a - b\n"
        with patch.dict(os.environ, {"CODERA_HOSTED_MODE": "true"}):
            result = sandbox.verify_suggested_code(
                filename="app.py",
                original_content=content,
                line_number=2,
                suggested_code="    return a + b",
                changed_files=[{"filename": "app.py", "content": content}],
                repo_files=[],
            )
        self.assertEqual(result["verification_status"], "passed")
        self.assertEqual(result["verification_mode"], "static")
        get_shared_python.assert_not_called()
        commands = [call.args[0] for call in run_command.call_args_list]
        self.assertTrue(any("py_compile" in command for command in commands))
        self.assertTrue(any("ruff" in command for command in commands))
        self.assertFalse(any("pytest" in command for command in commands))
        self.assertFalse(any("venv" in command for command in commands))

    def test_non_hosted_mode_still_runs_pytest(self):
        content = "def add(a, b):\n    return a - b\n"
        with (
            patch.dict(os.environ, {"CODERA_HOSTED_MODE": "false"}),
            patch.object(sandbox, "_get_shared_python_executable", return_value=Path("python")),
            patch.object(sandbox, "_run_command") as run_command,
        ):
            run_command.return_value = subprocess.CompletedProcess([], 0, "", "")
            result = sandbox.verify_suggested_code(
                filename="app.py",
                original_content=content,
                line_number=2,
                suggested_code="    return a + b",
                changed_files=[{"filename": "app.py", "content": content}],
                repo_files=[],
            )
        self.assertEqual(result["verification_status"], "passed")
        self.assertEqual(result["verification_mode"], "sandbox")
        commands = [call.args[0] for call in run_command.call_args_list]
        self.assertTrue(any("pytest" in command for command in commands))


if __name__ == "__main__":
    unittest.main()
